# ArgoCD Application Degraded

## Alert format

> Application {ArgoCD application name} has degraded.
> Application details: {URL to the ArgoCD application in the UI}

Treat the **URL as human-only context** (namespace hints in the path sometimes). **Do not** plan on opening the ArgoCD UI — agents cannot browse it. Use **Groundcover MCP** + **git** + **Slack search** instead.

## What

An ArgoCD application entering a degraded state means Kubernetes resources managed by that application are unhealthy — pods may be crash-looping, failing health checks, stuck in pending, or a sync produced broken manifests.

## Impact

The service is likely not running as expected.

## Prerequisites

Before gathering, lock **time range**, **Groundcover backend** (`X-Backend-Id`), **cluster**, **namespace**, and **workload(s)** from the Slack alert / thread. Map the Argo **application name** to the namespace and workloads (gitops repo layout, alert text, or `AskQuestion` if ambiguous).

Add **`gitops`** to the workspace when investigating manifest changes, and **`ops-workflows`** when an ArgoCD Workflow is involved. Also add the repo where the actual service code lives — it usually has a similar name to the application. Follow the repo-add procedure in `repos-researcher.md`.

Special exceptions:
- Elastic Sync workflows code lives in data_sync_worker repo.

## Investigation

### 1. Gather

- **Check if this is a new environment/cell**: This alert fires for every ArgoCD application, so new cells being brought up will often trigger it for many services at once. Check if the environment was recently created via recent **gitops** commits and by **searching Slack** (MCP) in `#ask-platform-cloud` / `#hiredscore-platform` for threads about new cell or environment bring-up for this cluster or region. If the cell is new and still being set up, this is expected — treat it as part of the cell bring-up in the report. It is not production-impacting.

- **Pod / workload state (replaces the ArgoCD resource tree)**: Use **Groundcover `query_entities`**. Query pods and deployments in the target namespace, for example:
  - `kind:Pod` with filters for the namespace (and workload name if known) — inspect `status_phase`, restarts, and readiness fields available in `field_names`.
  - `kind:Deployment` — ready replicas vs desired replicas.
  - Run `kind:Pod | field_names` (or equivalent) first if you need to discover exact field names for filters.

- **Kubernetes events (replaces the pod Events tab in the UI)**: Use **`query_events`** with a bounded gcQL query and **start/end/period** matching the incident window. Filter by namespace and involved object name when possible. Look for reasons such as `FailedScheduling`, `Failed`, pull/image errors, `OOMKilled`, probe failures, and Warning types. Examples of gcQL patterns (adjust fields after `field_names`): filter by `k8s.namespace.name`, `involved_object.name`, `reason`.

- **Logs**: Use **`query_logs`** with namespace + workload + cluster; narrow time to the degradation; prefer error/critical lines and startup failures. If `envs: [production]` returns nothing, retry without it. Try `containers: [main container name]` when sidecars dominate.

- **Connected alerts**: Search Slack MCP for other alerts or messages that started at the same time (same channel as the alert, fingerprint, or application name). Is it only this application, or are multiple applications degraded in the same cluster? Multiple degraded apps may point to a cluster-level issue (node pressure, image pull secrets, control-plane problems).

- **Recent changes or maintenance**: Search Slack MCP in `#hiredscore-platform`, `#dev`, `#ask-platform-cloud`, `#ask-platform-data` over the past day for announced changes, maintenance windows, or incidents. If a message looks related, cite the **permalink and author** in the report for human follow-up.

- **Sync revision and “what changed”**: Agents cannot read Argo sync history from the UI. Instead:
  - In the **gitops** repo, run **`git log`** on the paths that define this application / environment for the alert window.
  - Correlate manifest or values changes with the time degradation appeared.
  - If you need an exact Argo revision and cannot infer it from git, ask the user **once** for the revision or a deploy message from Slack.

- **Corrupted commits**: Cross-check commits in both the **service** repo and **gitops** around degradation start (commit review + dependency changes in `repos-researcher.md`). **If the timeline lines up with an image tag change in gitops in the service's folder and environment** (values bumped `image.tag` or digest): identify which **service repository** that image belongs to, add it to the workspace if needed, then find the **commit in that repo** that produced the deployed tag. That commit is often the behavioral change behind the failure — diff it and correlate with logs. Note that account_settings images change a lot, it is probably not really the issue, since the changes are mostly configurations. If you indeed think the image tag of account settings is correlated, make sure nothing else changed with it that the image might obscure.


### 2. Diagnose & recommend


- **If it's a new environment/cell being brought up**: Still investigate the root cause using the steps above — a new cell doesn't automatically mean the cloud team needs to be involved. **Search** `#ask-platform-cloud` (and related channels) for threads matching this cluster/issue. If the root cause is clearly infrastructure (e.g., missing nodes, insufficient capacity, missing labels, VictoriaMetrics issues), **recommend** that operators involve platform/cloud via `#ask-platform-cloud`.

- **If pods are in CrashLoopBackOff**: Use **`query_logs`** and **`query_events`** for the crash reason (application error, missing env var, bad config). Correlate with **`git log`** / diffs in gitops or the service repo; if a commit matches, **recommend** that operators revert or fix the found issue.

- **If pods are in ImagePullBackOff**: **`query_events`** often shows pull/auth errors. **Search Slack** for recent registry or image-pull incidents. **Recommend** that operators confirm the image tag exists and registry credentials still work, suggest to try rolling back to a last-known-good image via gitops if appropriate, and engage `#ask-platform-cloud` if the issue is platform-side — **note** in the report what you recommend and why.

- **If pods are OOMKilled**: **`query_events`** with `OOMKilled`-style reasons; **`query_metrics`** / memory signals if available. **Recommend** that operators raise memory limits in gitops for the affected environment if justified, and/or investigate a memory leak if this looks like a new regression.

- **If pods are Pending / FailedScheduling**: **`query_events`** for scheduling failures. Check node capacity and competing workloads via entity queries. **Recommend** escalation to `#ask-platform-cloud` in the report when capacity or scheduling policy is likely the fix.

- **If manifests look wrong after a change**: Infer from **git** — compare current revision to the last known healthy one in gitops. **Recommend** that operators revert the offending gitops change if it correlates with the incident window.

- **If multiple applications are degraded in the same cluster**: Likely cluster-level — node failures, control-plane problems, or shared dependencies (e.g. image pull secrets expired). **recommend** that operators engage `#ask-platform-cloud` if no existing thread covers it.

- **If root cause is unclear**: Continue with **`query_logs`**, **`query_events`**, **`query_entities`**, and git history as the primary artifacts. **Search Slack** for similar failures; **recommend** escalation to `#ask-platform-cloud` in the report when warranted.

