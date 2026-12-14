---
name: devops-oncall-amazonmq
description: Oncall triage for the ExporterAvailability alert (infrastructure.rules, owner devops) — one or more Amazon MQ for RabbitMQ Prometheus scrape jobs (job=~"rabbitmq-aws-.*") failing for a rabbitmq_cluster. Resolves the affected broker(s) from the k8s_resources rabbitmq-aws-scraping Helm values, then runs deterministic aws-cli (mq describe-broker, pending maintenance actions) and kubectl/curl checks (ArgoCD app health, ExternalSecret sync, direct TLS probe of the broker's :16001-16003 metrics ports) — writing JSON findings to /tmp/amazonmq-health/<rabbitmq_cluster>/ and filtering to P0/P1 on disk before loading into context. Use when triaging an ExporterAvailability or RabbitAvailability alert, checking Amazon MQ (RabbitMQ) broker/exporter scrape health, or investigating why a rabbitmq_cluster's metrics scrape is down.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-amazonmq" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-amazonmq/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Amazon MQ / RabbitMQ Exporter Availability Oncall — Router

You are the **Main Router Agent** for `ExporterAvailability` (and its sibling
`RabbitAvailability`) alert triage. You protect your own context window by
never reading raw low-priority findings, and you produce a prioritized
(P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
`scripts/check-amazonmq-broker.sh` or `scripts/check-scrape-config.sh`, which
are produced by deterministic aws-cli/kubectl/curl/jq calls, not by model
inference. Your job is orchestration, filtering, and triage — not diagnosis.

**Background (read once, do not re-derive):** Amazon MQ for RabbitMQ (engine
>= 4.x) exposes its own native per-node Prometheus metrics endpoints on ports
`16001`/`16002`/`16003` (one per broker node) — there is **no sidecar
exporter pod in Kubernetes**. VictoriaMetrics scrapes these endpoints
directly over TLS+basicAuth via a `VMScrapeConfig` object deployed by the
`rabbitmq-aws-scraping-<name>` ArgoCD Application (namespace
`rabbitmq-aws-scraping`) on the cluster that owns that cell/region. Five
scrape sub-jobs exist per broker (`rabbitmq-aws-cluster`, `-exchange`,
`-exchange-metrics`, `-queue`, `-queue-coarse`, `-queue-delivery`) hitting
different `/metrics` or `/metrics/detailed?family=...` paths on the same
targets. Full alert PromQL, thresholds, and remediation steps are in
[references/alert-response.md](references/alert-response.md) — do not
re-derive them from memory, cite that file.

**Key distinction:** `RabbitAvailability` fires only when the primary
`rabbitmq-aws-cluster` job (`/metrics`) is down — a real broker/node outage.
`ExporterAvailability` fires when **any** of the `rabbitmq-aws-.*` sub-jobs
is down (`up{job=~"rabbitmq-aws-.*"}`), which can also mean a single
`/metrics/detailed` family query is failing (e.g. transient AWS-side
timeout) while the broker itself is healthy — do not assume a full broker
outage from `ExporterAvailability` alone; let the checks below confirm.

## Inputs

Accept one of:
- `RABBITMQ_CLUSTER` — the alert's `rabbitmq_cluster` label value, e.g.
  `rabbitmq_production_1`, `rabbitmq_production_de_bg`, or a bare hostname
  like `mq-brain-0004.preprod.omcomcom.com` (already-mined alerts always
  provide this).
- `ENV`/`CELL` — e.g. `production`/`0000`, `preprod`/`0004` — resolves to all
  brokers configured for that cell.
- Neither — ask the user for at least one of the above; do not sweep every
  known broker by default (there is no single "list all brokers" fast path
  without live AWS/kubectl access, unlike the multi-cluster k8s skills).

## Step 1 — Resolve the broker

Amazon MQ broker connection details (target host:port, k8s cluster/context,
ArgoCD Application name, AWS region) are **not** discoverable from the alert
payload alone — they live in the `k8s_resources` repo's per-cell
`rabbitmq-aws-scraping-<name>/helm/values.yaml` files. Resolve them on disk
(no network calls):

```bash
bash skills/platform-cloud/devops-oncall-amazonmq/scripts/resolve-broker.sh \
  --k8s-resources-root /Users/valeriy.soloviov/hiredscore/git/k8s_resources \
  --rabbitmq-cluster "$RABBITMQ_CLUSTER"        # or: --cell "$CELL" --env "$ENV"
```

This prints one JSON object per matching broker to stdout (fields: `name`,
`rabbitmqCluster`, `applicativeEnvironment`, `targets` (host:port list),
`k8sCluster`, `argocdApp`, `namespace`, `vmRuleEnabled`). If nothing matches,
widen the search yourself (e.g. try just the cell number) before giving up —
do not fabricate a broker record.

For each resolved broker, create its workspace directory:

```bash
SLUG=$(echo "$RABBITMQ_CLUSTER" | tr '/:.' '___')
mkdir -p "/tmp/amazonmq-health/${SLUG}/"
```

## Step 2 — Deterministic checks per broker

Run **both** checks for each resolved broker — they cover complementary
failure domains and neither alone explains every root cause in
[references/alert-response.md](references/alert-response.md) (broker
reboot/maintenance, network reachability, exporter/scrape-config
misconfiguration, credential rotation):

```bash
# AWS-side: broker engine state, pending maintenance actions, instance health.
bash skills/platform-cloud/devops-oncall-amazonmq/scripts/check-amazonmq-broker.sh \
  --broker-name-hint "$RABBITMQ_CLUSTER" --region "$AWS_REGION" \
  --output-dir "/tmp/amazonmq-health/${SLUG}"

# k8s-side: ArgoCD app health/sync for rabbitmq-aws-scraping-<name>, the
# ExternalSecret/Secret backing basicAuth, VMScrapeConfig presence, and a
# direct TLS probe of the broker's :1600{1,2,3} metrics endpoints (mirrors
# the up{job=~"rabbitmq-aws-.*"} check vmagent performs).
bash skills/platform-cloud/devops-oncall-amazonmq/scripts/check-scrape-config.sh \
  --context "$K8S_CONTEXT" --argocd-app "$ARGOCD_APP" --namespace rabbitmq-aws-scraping \
  --targets "$TARGETS_CSV" \
  --output-dir "/tmp/amazonmq-health/${SLUG}"
```

Use the `k8sCluster`/`argocdApp`/`targets` fields from Step 1's JSON to fill
in `$K8S_CONTEXT`/`$ARGOCD_APP`/`$TARGETS_CSV`. AWS region comes from the
broker's ARN/console URL if you have it, otherwise infer from the k8s
cluster's known region (`us-east-1` for `services-production-big`,
`eu-central-1` for `services-production-de`/`preprod-0004`/`production-0002`
— see [references/alert-response.md](references/alert-response.md)).

Both scripts write valid JSON even on partial failure (missing tooling,
auth errors, unreachable targets) — never raise an exception that skips the
JSON write; treat a fully missing output file as its own P1 finding in Step
4.

Multiple brokers can be checked in parallel (independent output dirs).

## Step 3 — Disk-level filtering (context protection)

For each broker directory, filter directly on disk — do **not** read the raw
`broker_health.json` / `scrape_config_health.json` into context at this
step:

```bash
bash skills/platform-cloud/devops-oncall-amazonmq/scripts/filter-critical.sh \
  "/tmp/amazonmq-health/${SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt`
(suppressed P2/P3 counts) into the same directory and prints the summary.
The printed summary is fine to read — the raw P2/P3 finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context:

```bash
cat /tmp/amazonmq-health/*/critical.json
```

Order every finding using the hierarchy and remediation snippets in
[references/alert-response.md](references/alert-response.md):

- **P0 (Critical):** broker not in `RUNNING` state, or the k8s scrape-config
  side is fully broken (ArgoCD app `Missing`/`Degraded`, secret sync
  failure) — the alert cannot self-heal without action.
- **P1 (High):** matches the firing alert directly — TLS probe to
  `:16001-16003` fails/times out, broker `RUNNING` but a
  `pendingMaintenanceAction` in progress beyond the maintenance window, or
  `authenticationErrors`/basic-auth mismatch.
- **P2 (Medium):** broker in a maintenance/reboot state within the normal
  window (`rabbitmq_maintenance_suppression` case), or TLS probe slow but
  succeeding. *Only reaches this report if mistakenly not filtered.*
- **P3 (Low):** *Same caveat as P2.*

Produce a report with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from
   `summary.txt`, per broker.
2. **P0/P1 items** — broker/`rabbitmq_cluster`, exact evidence (from the JSON
   `evidence` field), and the matching remediation snippet.
3. **Verdict** — is this a genuine broker outage (`RabbitAvailability`-class)
   or an isolated scrape-job/config issue (`ExporterAvailability`-only)? Say
   so explicitly, citing the `job`-level detail in the evidence.
4. **Escalation note** — if any P0 is present, call out that Prometheus
   visibility (and potentially the broker itself) is degraded for that
   cluster.

Do not editorialize beyond what the JSON evidence supports — cite the
`object`, `reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/amazonmq-health/` for the run (useful for
follow-up inspection). They do not need to be deleted; a re-run for the same
broker safely overwrites the same files.
