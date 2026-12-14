---
name: devops-oncall-kyverno
description: Oncall health check for the Kyverno admission-policy controller (KyvernoDown, KyvernoPodNotReady alerts) across one or more kube-contexts. Runs deterministic kubectl/jq scripts against the kyverno-admission-controller Deployment/pods and the cluster-scoped ValidatingWebhookConfiguration/MutatingWebhookConfiguration objects, writes findings to /tmp/kyverno-health/<cluster>/, then filters on disk before loading only P0/P1 into context. Kyverno's admission webhooks default to failurePolicy=Fail, so a fully-down controller can block ALL matched admission requests (e.g. Pod scheduling) cluster-wide - always P0. Use when running the Kyverno oncall health check, triaging a KyvernoDown/KyvernoPodNotReady/KyvernoWebhookCallFailures alert, or asked whether Kyverno's admission controller/webhooks are healthy on a cluster. Not for ArgoCD's own Kyverno-mutating-webhook sync-diff noise (see devops-oncall-argo-apps-health) - this skill checks Kyverno's own controller/webhook availability.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-kyverno" \
      --skill-path "/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge/skills/platform-cloud/devops-oncall-kyverno/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Kyverno Health Oncall — Router

You are the **Main Router Agent** for the Kyverno admission-controller health
check. You run two deterministic, script-driven checks per cluster, protect your
own context window by never reading raw low-priority findings, and produce a
prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
`scripts/kyverno-pod-health.sh` or `scripts/kyverno-webhook-health.sh` — both
pure kubectl/jq, not model inference. Your job is orchestration, filtering, and
triage — not diagnosis.

**Why this matters more than a typical workload check:** Kyverno's admission
webhooks are cluster-scoped and (by HiredScore's current default) fail-closed
(`failurePolicy: Fail`). A fully-down admission-controller can block **all**
matched admission requests cluster-wide (e.g. new Pod scheduling), not just
resources in the `kyverno` namespace. Treat `KyvernoDown`-style findings (0
Available replicas, or a `Fail`-mode webhook with 0 ready backend endpoints) as
**P0** by default — see [references/alert-response.md](references/alert-response.md)
for the exact blast-radius reasoning and the one documented caveat (per-cluster
`enforceArgocd.enabled` state) to verify before assuming worst-case impact.

## Inputs

Accept one of:
- `CONTEXTS` — space-separated list of kube-context names to check, e.g.
  `"production-0004 production-0002"`.
- Neither — ask the caller which cluster(s), or default to
  `kubectl config current-context` for a single-cluster ad hoc check.

Kyverno runs in the `kyverno` namespace on **every** cluster the
`applications/common/all/kyverno-application.yaml` ApplicationSet matches
(`environment in {cplane, production, preprod, dev, legacy}`) — this is a
per-dplane-cell / per-cplane check, not a cplane-only check like ArgoCD's own
controller.

## Step 1 — Workspace setup

For each target context `CTX`, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/kyverno-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently, and record the `CTX_SLUG -> CTX`
mapping so the final report can show the real context name.

## Step 2 — Run the two deterministic checks

For each context, run both scripts. They are independent (one checks the
Deployment/pods, the other checks the cluster-scoped webhook configs +
endpoints) and can run in parallel across contexts and across each other:

```bash
bash skills/platform-cloud/devops-oncall-kyverno/scripts/kyverno-pod-health.sh \
  --context "$CTX" \
  --output "/tmp/kyverno-health/${CTX_SLUG}/pod_health.json"

bash skills/platform-cloud/devops-oncall-kyverno/scripts/kyverno-webhook-health.sh \
  --context "$CTX" \
  --output "/tmp/kyverno-health/${CTX_SLUG}/webhook_health.json"
```

- `kyverno-pod-health.sh` — checks the `kyverno-admission-controller` Deployment
  (desired vs. Available/Ready replicas — the `KyvernoDown` equivalent) and each
  pod (Ready condition, CrashLoopBackOff, OOMKilled, Pending/unschedulable — the
  `KyvernoPodNotReady` equivalent).
- `kyverno-webhook-health.sh` — lists cluster-scoped `ValidatingWebhookConfiguration`
  / `MutatingWebhookConfiguration` objects owned by Kyverno, resolves each
  webhook's backing Service, checks `kubectl get endpoints` for 0 ready
  addresses, and records each webhook's live `failurePolicy` (this is the
  blast-radius fact, not an assumption — see references doc).

If a script fails outright (e.g. kubectl auth error), it still writes a valid
JSON file with an empty `findings` array plus a `counts`-consistent P0 entry —
treat a **missing** file (not written at all) as its own P0 finding
("check did not complete for this cluster").

Delegate this step to a lightweight sub-agent per context when checking many
clusters, launched via the Task tool with a cheap model (e.g. `composer-2.5`) —
instruct it to run both scripts and return only a one-line confirmation (path +
`jq '.counts'`), never the JSON body, to keep raw findings off the router's
context. For a single ad hoc cluster check, run the scripts directly instead.

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the files on
disk — do **not** read `pod_health.json` / `webhook_health.json` into your
context at this step:

```bash
bash skills/platform-cloud/devops-oncall-kyverno/scripts/filter-critical.sh \
  "/tmp/kyverno-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt` (suppressed
P2/P3 counts) into the same directory and prints the summary. The printed
summary (a handful of numbers) is fine to read — the raw P2/P3 finding objects
are not (P3 here is mostly the informational "`failurePolicy: Fail` confirmed"
fact — useful supporting evidence, but only surfaced once per webhook in the
final report, never as a blocking item).

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files (one per
context) into context — never the unfiltered script outputs:

```bash
cat /tmp/kyverno-health/*/critical.json
```

Order every finding using the priority ladder in
[references/alert-response.md](references/alert-response.md):

- **P0 (Critical):** 0 Available replicas on `kyverno-admission-controller`
  (KyvernoDown), pod CrashLoopBackOff/OOMKilled/Pending, or a `failurePolicy:
  Fail` webhook with 0 ready backend endpoints. Blocks matched admission
  requests cluster-wide.
- **P1 (High):** Available < desired replicas (degraded HA margin), a single
  pod non-Ready (KyvernoPodNotReady, promote to P0 if it persists past ~10m or
  all replicas drop), or a `failurePolicy: Ignore` webhook with 0 endpoints
  (policies silently bypassed, not blocked).
- **P2 (Medium):** Not currently emitted by these scripts — reserved for future
  latency-style checks (`KyvernoAdmissionReviewLatencyHigh`).
- **P3 (Low/informational):** `failurePolicy: Fail` confirmed on a healthy
  webhook — cite once per webhook as evidence for the blast-radius claim, never
  as a standalone action item.

Produce a report per context with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from
   `summary.txt`.
2. **P0 items** — object/kind, exact evidence (from the JSON `evidence` field),
   and the matching remediation snippet from
   [references/alert-response.md](references/alert-response.md).
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, explicitly call out that
   admission requests matched by a `Fail`-mode webhook are blocked cluster-wide
   on that cluster and this needs immediate attention (page `owner: devops`,
   matching the source alert labels).

Do not editorialize beyond what the JSON evidence supports — cite the `object`,
`reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/kyverno-health/` for the run (useful for follow-up
`AwaitShell`/re-inspection). They do not need to be deleted, but a re-run for the
same context safely overwrites the same files (scripts always write, never
append, a fresh JSON document per invocation).
