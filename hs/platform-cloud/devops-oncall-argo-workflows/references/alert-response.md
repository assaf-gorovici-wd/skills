# ArgoWorkflowsControllerError — Alert Response Reference

Synthesized from 10 mined `raw_attachment` alert JSONs for
`ArgoWorkflowsControllerError` and the
upstream [Argo Workflows metrics docs](https://argo-workflows.readthedocs.io/en/stable/metrics/).
Cross-check against `k8s_resources/infra-references/argo/argoworkflows/helm/`
if this drifts from what you observe live.

## 1. What the alert actually detects

| Field | Value |
|---|---|
| Alert name | `ArgoWorkflowsControllerError` |
| PromQL | `sum by (cluster, job, cause) (increase(argo_workflows_error_count{cause="OperationPanic"}[5m])) > 0` `or` `sum by (cluster, service_name, cause) (increase(error_count{cause="OperationPanic"}[5m])) > 0` |
| For | `5m` |
| Severity / Owner | `critical` / `devops` |
| Job label | `argo-workflows-workflow-controller` |
| Source | `k8s_resources/infra-references/argo/argoworkflows/helm/values.yaml` (`prometheusRule.rules.ArgoWorkflowsControllerError`) |

This is a **controller-internal error counter**, not a workflow-outcome
alert. It fires when the `workflow-controller` process itself calls Go's
`panic()` while reconciling *some* object (Workflow, CronWorkflow, or pod
cleanup) — i.e. it hit a code path its authors did not expect, not a normal
"my workflow failed" scenario. It is emitted per the
[Argo Workflows `error_count` metric](https://argo-workflows.readthedocs.io/en/stable/metrics/),
whose only currently-defined `cause` values are `OperationPanic`,
`CronWorkflowSubmissionError`, and `CronWorkflowSpecError` — this alert only
watches `OperationPanic`.

**Do not confuse with:** `devops-oncall-argo-apps-health` /
`argo-health-controller`, which audits the **ArgoCD**
`argocd-application-controller` (GitOps sync engine) in the `argocd`
namespace on **cplane** clusters. This skill audits the **Argo Workflows**
`workflow-controller` (runs `Workflow`/`CronWorkflow` CRs, used by the
`ops-workflows` repo) in the **`argo`** namespace on legacy **`services-*`**
clusters + `production-cicd`. Same word "controller", completely different
component, different failure modes, different owning repo.

## 2. Observed firing pattern (10-alert sample)

- 100% `environment=production` (legacy `services-qa` is tagged
  `environment=production` even though it also carries `cell=0000` /
  `hiredscore_environment=production_qa`).
- 90% on `services-qa`, 10% on `production-cicd`. No numbered dplane cell
  (`0001`, `0002`, ...) observed — Argo Workflows is not deployed per-cell
  the way most services are; it runs on a small fixed set of legacy
  clusters (see `scripts/resolve-contexts.sh`).
- `{N}` (error count in the 5m window) is always 1-2 per alert; one burst of
  4 alerts fired within ~3.5 hours, otherwise sporadic (every 1-6 days).
- Every sample has `fingerprint: null` and `cause=OperationPanic` — no other
  `cause` value has been observed firing this alert in this sample.

**Reading:** this is a low-volume, low-blast-radius alert in the observed
history (1-2 panics per firing, not a sustained crash loop) — but "critical"
severity is warranted because a controller-level panic is, by definition, an
unhandled programming-bug path with unknown blast radius until you've read
the actual stack trace.

## 3. Triage order and what each signal means

Follow this order — do not stop at step 1 just because pods look "Running":
a panic can fire and be silently recovered per-reconcile-loop without the
container crashing.

### Step 1 — Is the controller itself down? (P0, blocks *all* workflows)

Checked by `scripts/controller-audit.sh` blocks 1a-1c (mirrors
`argo-health-controller`'s pattern): `CrashLoopBackOff`/high restart count,
`OOMKilled`, or `Pending`/unschedulable. `controller.replicas` is `2` on
most clusters (`controller.pdb.minAvailable: 1`) — if you see 0 Ready
replicas, this is a full outage: no `Workflow` object anywhere on that
cluster is being reconciled, submitted, or garbage-collected.

**Remediation:** restore capacity/scheduling; for `OOMKilled`, raise
`controller.resources.limits.memory` (default `2Gi`) in
`k8s_resources/infra-references/argo/argoworkflows/helm/values.yaml` or the
per-cluster override, or reduce `controller.workflowWorkers` /
`controller.workflowTTLWorkers` / `controller.podCleanupWorkers` (default
32/4/4) to shrink the controller's in-memory working set.

### Step 2 — Read the actual panic stack trace (P0, the alert's direct cause)

`OperationPanic` alone does not tell you *what* panicked. Grep controller
logs (`scripts/controller-audit.sh` block 2) for `panic` and read the full
stack trace — it names the exact function and, transitively, usually the
offending `Workflow`/`CronWorkflow` name in nearby log lines (the
controller logs the object key immediately before/after most panics).

Common real-world causes of `OperationPanic` in argo-workflows (from
upstream issue history, not from our own incident log — verify against the
actual trace before acting):

| Likely trigger | Why it panics | Typical fix |
|---|---|---|
| Malformed/edge-case Workflow spec (e.g. empty `steps`, unresolved `withParam`, nil template reference) | Controller assumes a non-nil pointer that a malformed spec leaves nil | Fix or delete the offending Workflow/CronWorkflow; add template/param validation upstream in the workflow author's chart |
| Race during workflow GC / archive at the same instant as a reconcile | Concurrent map/slice mutation across goroutines | Usually self-heals per-recover; if it recurs on the *same* workflow, manually delete it |
| Upstream argo-workflows bug hit by an edge-case CronWorkflow schedule or `Retry`/`hooks` combination | Known open-source bugs vary by controller image version | Check the pinned `argo-workflows` image tag in `k8s_resources` values against upstream release notes/issues for that version |

**Remediation is object-specific, not controller-wide** — a single Workflow
repeatedly triggering the same panic can be suspended or deleted without
touching the controller Deployment at all. Only escalate to a controller
restart/rollback if the panic recurs across many distinct workflows or
correlates with a recent controller image bump.

### Step 3 — Leader election churn (P1, HA degradation — not automatically an outage)

The controller runs 2 replicas with client-go leader election
(`is_leader` metric: `1` if leader/standalone, `0` if standby — see
[metrics docs](https://argo-workflows.readthedocs.io/en/stable/metrics/#is_leader)).
Only the leader processes workflows; the standby is idle. Log lines like
`leaderelection lost`, `failed to renew lease`, or repeated
`became leader`/`stopped leading` cycles indicate:

- API server latency/throttling (leases require timely renewal), or
- Controller CPU starvation preventing timely lease renewal, or
- A genuine network partition between the controller pod and the API server.

**Remediation:** check `kubectl get lease -n argo` for the workflow-controller
lock's `holderIdentity` and `renewTime` staleness. A single stable leader
with occasional flips is a warning, not an outage — **if `is_leader` is `0`
on every replica simultaneously**, no workflows are being processed at all
and this becomes P0.

### Step 4 — Workqueue backlog (P1, controller not keeping up)

`queue_depth_gauge` tracks `cron_wf_queue`, `pod_cleanup_queue`,
`workflow_queue`, `workflow_ttl_queue`, `workflow_archive_queue`
([docs](https://github.com/argoproj/argo-workflows/blob/main/docs/metrics.md)).
A sustained high depth on any of these means the controller is falling
behind the rate of change in the cluster — new workflows submit but sit
unprocessed, or completed workflows/pods pile up waiting for GC.

**Remediation:** check `kubectl top pod` against `controller.resources`
(default `100m`/`250m` CPU request/limit — tight for a busy cluster); raise
CPU limits or worker counts (`controller.workflowWorkers` etc.) before
assuming this is a code bug.

### Step 5 — Workflow archive (Postgres) errors (P1, degrades history/UI only)

`controller.persistence.archive: true` with a Postgres backend
(`argo-workflows-archive.omcomcom.com`, secret `argo-postgres-config`).
Connectivity errors here affect the Argo UI's historical workflow list and
audit trail, **not** currently-running or newly-submitted workflows — do
not treat this with the same urgency as Steps 1-2.

## 4. Silencing / dashboard links (from mined alerts, for reference only)

- **Silence URL pattern:** `https://vmalertmanager-<cluster>.omcomcom.com/#/silences/new?filter=%7BawsRegion%3D"us-east-1"%2C%20cluster%3D"<cluster>"%2C%20alertname%3D"ArgoWorkflowsControllerError"%7D`
- **Groundcover logs link pattern:** `https://app.groundcover.com/logs?backendId=prod-us-east-1&src_cluster=<cluster>&search=ArgoWorkflowsControllerError`
- Datasource: `groundcover-us-production-vm` (`groundcover_ds: gc-us-production-vm` label).

Do not silence this alert as a first response — `OperationPanic` firing
repeatedly on the *same* underlying workflow is a real signal that the
offending object needs manual intervention (Step 2), even though the
observed historical volume is low.
