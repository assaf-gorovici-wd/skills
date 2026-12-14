---
name: devops-oncall-argo-workflows
description: Oncall triage for the Argo Workflows workflow-controller (namespace "argo" on the legacy services-qa/services-preprod/services-production-big/services-production-de/production-cicd clusters) - responds to the ArgoWorkflowsControllerError alert (argo_workflows_error_count{cause="OperationPanic"}). Runs a deterministic kubectl/jq script per cluster that checks controller pod health (CrashLoopBackOff, OOMKilled, Pending), greps logs for the OperationPanic stack trace, leader-election churn, and Postgres archive errors, and samples workqueue_depth_gauge - writing severity-classified JSON findings to /tmp/argo-workflows-health/<cluster>/findings.json, then filters on disk before loading only P0/P1 into context. Use when triaging an ArgoWorkflowsControllerError alert or checking Argo Workflows controller health - distinct from devops-oncall-argo-apps-health, which covers ArgoCD's argocd-application-controller (a different component entirely).
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-argo-workflows" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-argo-workflows/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Argo Workflows Controller Oncall — Router

You are the triage agent for **`ArgoWorkflowsControllerError`**. You do not
guess at root cause yourself — every finding in your final report must trace
back to a JSON object written by `scripts/controller-audit.sh`, a
deterministic kubectl/jq script. Your job is orchestration, disk-level
filtering, and citing evidence — not model-inferred diagnosis.

**Do not confuse this with ArgoCD.** `devops-oncall-argo-apps-health` (and
its sub-skill `argo-health-controller`) audits the **ArgoCD**
`argocd-application-controller` (GitOps sync engine) in the `argocd`
namespace on **cplane** clusters. This skill audits the completely different
**Argo Workflows** `workflow-controller` (runs `Workflow`/`CronWorkflow`
objects for the `ops-workflows` repo) in the **`argo`** namespace. Same word
"controller", unrelated components — do not merge or route between them.

## Inputs

Accept one of:
- `CLUSTERS` — space-separated list of the known cluster names (below), e.g.
  `"services-qa production-cicd"`.
- Neither — defaults to **all** known Argo Workflows clusters.

Argo Workflows is **not** deployed per numbered dplane cell like most
services. It runs on a small, fixed set of legacy clusters (source:
`k8s_resources/clusters/*/argo/argo{-,}workflows/*-argo-application.yaml`):

| Cluster | Notes |
|---|---|
| `services-qa` | `environment=production`, `cell=0000`, `hiredscore_environment=production_qa` — ~90% of historical `ArgoWorkflowsControllerError` firings |
| `production-cicd` | `hiredscore_environment=cicd`, `cell=none` |
| `services-preprod` | preprod |
| `services-production-big` | production |
| `services-production-de` | production (DE region data) |

All run the controller in namespace **`argo`** (verify with
`kubectl --context <ctx> get ns argo` if a new cluster is added).

## Step 1 — Resolve clusters and set up workspace

```bash
bash skills/platform-cloud/devops-oncall-argo-workflows/scripts/resolve-contexts.sh \
  --clusters "$CLUSTERS"   # omit --clusters entirely for "all known clusters"
```

This prints one cluster-name-substring per line (not full kube-context ARNs
— match against `kubectl config get-contexts -o name` for the actual
context string in your kubeconfig, since ARNs vary by account/region).

For each resolved cluster `CLUSTER`, create its workspace directory (safe to
re-run):

```bash
mkdir -p "/tmp/argo-workflows-health/${CLUSTER}/"
```

## Step 2 — Run the deterministic audit per cluster

For each cluster, run the audit script directly (no sub-agent fan-out needed
— this is a single-component check, unlike the 3-sub-skill ArgoCD router):

```bash
bash skills/platform-cloud/devops-oncall-argo-workflows/scripts/controller-audit.sh \
  --context "$CTX" \
  --output "/tmp/argo-workflows-health/${CLUSTER}/findings.json"
```

This checks (all details and severity rationale in the script's header
comments and in [references/alert-response.md](references/alert-response.md)):

| # | Check | Severity |
|---|---|---|
| 1 | Pod restarts/CrashLoopBackOff, OOMKilled, Pending/unschedulable | P0 |
| 2 | `OperationPanic` in controller logs (the exact signal behind this alert) | P0 |
| 3 | Leader-election churn in logs | P1 (P0 only if **no** replica is leader) |
| 4 | `workqueue_depth_gauge` above threshold via a short port-forward to `:9090/metrics` | P1 |
| 5 | Postgres workflow-archive connectivity errors in logs | P1 |

If more than a few clusters are requested, you may fan these out via the
Task tool with a lightweight model — each invocation only needs `CTX` and
`OUTPUT` and must not report the JSON body back, only a one-line
confirmation (path + `jq '.counts'`), to keep raw findings out of context.

If a cluster's run fails outright (e.g. no such namespace, or this cluster
doesn't run Argo Workflows), `controller-audit.sh` still writes a valid
`findings.json` with a single P0 finding explaining the failure — never
leave a missing file, since downstream filtering assumes the file exists.

## Step 3 — Disk-level filtering (context protection)

For each cluster directory, filter without reading the raw findings into
context:

```bash
bash skills/platform-cloud/devops-oncall-argo-workflows/scripts/filter-critical.sh \
  "/tmp/argo-workflows-health/${CLUSTER}"
```

This writes `critical.json` (P0/P1 only) and `summary.txt` (with suppressed
P2/P3 counts — none are currently emitted by this script, but the schema
supports them for future checks) into the same directory. The printed
summary is fine to read; do not `cat` the unfiltered `findings.json`.

## Step 4 — Triage and report

Now read the **filtered** files:

```bash
cat /tmp/argo-workflows-health/*/critical.json
```

Order findings using [references/alert-response.md](references/alert-response.md)'s
triage steps (controller-down → panic stack trace → leader election →
workqueue backlog → archive connectivity). Produce a report with:

1. **Summary line** per cluster — P0/P1 counts, plus the alert's own context
   (this is a low-volume alert historically: 1-2 errors per 5m window,
   90% on `services-qa` — a first-time firing on a different cluster is
   itself worth flagging).
2. **P0 items** — cite `object`, `reason`, and `evidence` verbatim from
   `critical.json`; for `OperationPanic` findings, include the actual log
   excerpt (it usually names the offending Workflow/CronWorkflow).
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present in check #1 or #2, state
   explicitly that no workflow is being reconciled on that cluster.

Do not editorialize beyond what the JSON evidence supports.

## Cleanup

Findings persist under `/tmp/argo-workflows-health/` for the run (useful for
follow-up inspection). A re-run for the same cluster safely overwrites the
same files.
