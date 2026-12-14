---
name: devops-oncall-external-dns
description: Oncall health check for the ExternalDNS controllers (external-dns writing to Route53, external-dns-cf writing to Cloudflare) across one or more cluster contexts. Runs a deterministic kubectl/curl/jq script per cluster that checks controller pod health, scrapes external_dns_controller_last_sync_timestamp_seconds and external_dns_registry_errors_total/external_dns_source_errors_total from /metrics, and greps logs for throttling/auth/TXT-ownership errors, writing findings to /tmp/external-dns-health/<cluster>/ with P0-P3 severity before filtering on disk. Use when triaging ExternalDNSCloudflareNoRecentSync or ExternalDNSRegistryErrors alerts, running an ExternalDNS oncall sweep across clusters, or investigating stale/failed DNS record sync to Cloudflare or Route53.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-external-dns" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-external-dns/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# ExternalDNS Oncall — Router

You are the **Main Router Agent** for ExternalDNS oncall triage. You protect
your own context window by never reading raw low-priority findings, and you
produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
`scripts/check-external-dns.sh`, which is produced by deterministic
kubectl/curl/jq calls, not by model inference. Your job is orchestration,
filtering, and triage — not diagnosis.

**Background (read once, do not re-derive):** two controllers run per
cluster — `external-dns` (namespace `external-dns`, writes to **Route53**)
and `external-dns-cf` (namespace `external-dns-cf`, writes to
**Cloudflare**, single replica, evicted routinely by Karpenter
consolidation). Full alert PromQL, thresholds, and remediation steps are in
[references/triage-hierarchy.md](references/triage-hierarchy.md) — do not
re-derive thresholds from memory, cite that file.

## Inputs

Accept one of:
- `REGION` — e.g. `us-east-1`, `eu-central-1`, `us-west-2`.
- `ENV` — e.g. `production`, `preprod`, `dev`.
- `CLUSTERS` — space-separated list of context substrings, e.g.
  `"production-0001 preprod-0003 services-qa"` (legacy `services-*` clusters
  also run standalone external-dns Applications).
- Any combination of the above (filters AND together).
- Neither — defaults to **all** contexts in the local kubeconfig. Warn the
  user this may be slow/noisy before proceeding unattended across dozens of
  clusters; prefer a `REGION` or `ENV` scope when the user didn't specify one
  and this is a broad "run the oncall check" request — default to `ENV
  production` in that ambiguous case since production alerts are highest
  value, and say so in the final report.

ExternalDNS runs on **every** cluster role (cplane, dplane cells, stateless,
shared, legacy `services-*`) per the ApplicationSet generators in
`k8s_resources/applications/common/all/external-dns*-application.yaml` — do
not assume it's cplane-only like the ArgoCD health skill.

## Step 1 — Workspace and scoping setup

Resolve target contexts:

```bash
bash skills/platform-cloud/devops-oncall-external-dns/scripts/resolve-contexts.sh \
  --region "$REGION" --env "$ENV" --clusters "$CLUSTERS"   # omit any you don't have
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/external-dns-health/${CTX_SLUG}/"
```

Record the `CTX_SLUG -> CTX` mapping so the final report can show the real
context/cluster name.

## Step 2 — Deterministic check per cluster

For **each** resolved context, run the check script directly (no model
inference needed for this step — it is pure kubectl/curl/jq):

```bash
bash skills/platform-cloud/devops-oncall-external-dns/scripts/check-external-dns.sh \
  "$CTX" "/tmp/external-dns-health/${CTX_SLUG}"
```

This checks **both** `external-dns` and `external-dns-cf` namespaces in one
pass and writes `/tmp/external-dns-health/${CTX_SLUG}/external_dns_health.json`
(always, even on partial failure — e.g. a missing-tooling or unreachable-metrics
finding is still valid JSON, not an exception).

Contexts are independent — you may run this across multiple contexts in
parallel (e.g. via background shells or parallel Task subagents with a
lightweight/cheap model) since each only reads its own cluster and writes to
its own directory.

If a check fails to produce any output file at all (not even the
tooling-missing fallback), treat that as its own P1 finding ("check script
did not complete for this cluster") when you get to Step 4.

## Step 3 — Disk-level filtering (context protection)

For each context directory, filter directly on disk — do **not** read
`external_dns_health.json` into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-external-dns/scripts/filter-critical.sh \
  "/tmp/external-dns-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt`
(suppressed P2/P3 counts) into the same directory and prints the summary. The
printed summary (a handful of numbers) is fine to read — the raw P2/P3
finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context
— never the unfiltered `external_dns_health.json`:

```bash
cat /tmp/external-dns-health/*/critical.json
```

Order every finding using the hierarchy and remediation snippets in
[references/triage-hierarchy.md](references/triage-hierarchy.md):

- **P0 (Critical):** controller pod down, crash-looping, OOMKilled, or 0
  matching pods. Blocks all DNS reconciliation for that provider on that
  cluster.
- **P1 (High):** matches a real firing alert — sync stale >15m, metric
  absent, registry-write errors, or throttling/auth errors in logs.
- **P2 (Medium):** *Only reaches this report if mistakenly not filtered —
  verify the filter ran correctly if you see one.*
- **P3 (Low):** *Same caveat as P2.*

Produce a report per context with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from `summary.txt`.
2. **P0 items** — controller/namespace, exact evidence (from the JSON `evidence` field), and the matching remediation snippet.
3. **P1 items** — same structure; explicitly note whether it's the Cloudflare side, Route53 side, or both.
4. **Escalation note** — if any P0 is present, call out that DNS reconciliation for that provider is fully blocked on that cluster.

Do not editorialize beyond what the JSON evidence supports — cite the
`controller`, `object`, `reason`, and `evidence` fields verbatim from
`critical.json`.

## Cleanup

Findings persist under `/tmp/external-dns-health/` for the run (useful for
follow-up inspection). They do not need to be deleted; a re-run for the same
context safely overwrites the same files.
