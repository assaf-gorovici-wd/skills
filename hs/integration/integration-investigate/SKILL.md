---
name: integration-investigate
description: Guides investigation of integration issues by issue type, starting with a mandatory issue-type pick. Supports Entity Sync Delay, Unhealthy Application (locate degraded pods/workloads in a namespace via Groundcover and route to the right follow-up), and Out of Memory / Resources (delegates to validate-account-resources). Use when investigating entity sync delays, a degraded / unhealthy application or pod in an integration namespace, or suspected OOM / resource pressure on integration workloads.
---

# Integration Investigate

Structured investigations for integration incidents.


## Preconditions (run before everything else)

Three gates **before** issue-type selection: MCP availability, Groundcover backend selection, and Jira ticket context. Treat all three as hard gates.

### 1. Check MCP availability

Inspect the active MCP servers / tools list (e.g. `user-groundcover`, `user-jira`, `user-grafana`, `user-sentry`). A server is "available" only if its tools are actually callable in this session.

| MCP | Status | If missing |
|------|--------|------------|
| **Groundcover MCP** (`user-groundcover`) | **Required** | **Stop**. Tell the user the skill needs Groundcover MCP for log/metric pulls and exit. |
| **Jira MCP** (`user-jira`) | **Required only if** the user provides a ticket key in step 3 below. | If a ticket key is provided and Jira MCP is missing → **stop** and ask them to enable it (or proceed only if they explicitly choose to skip ticket linkage). |
| **Grafana MCP** (`user-grafana`) | **Optional** (recommended) | Continue, but warn the user that PromQL/dashboard checks fall back to manual links from [`references/entity-sync-delay.md`](references/entity-sync-delay.md). |
| **Sentry MCP** (`user-sentry`) | **Optional** (recommended for exception triage) | Continue, but warn the user that exception/stack-trace lookups will need to be done manually in the Sentry UI. |

**Exit message template (mandatory MCP missing):**

> "I can't run **integration-investigate** because **<MCP name>** is not available in this session. Please enable it and re-invoke the skill."

### 2. Select Groundcover backend

Integration runs across multiple Groundcover backends (US / EU, prod / preprod), and querying the wrong one returns empty data or numbers from a different region. **Before any Groundcover MCP query**, explicitly pick the backend for this run by following the **`hs-switch-groundcover-backend`** default skill — read [`../../default/hs-switch-groundcover-backend/SKILL.md`](../../default/hs-switch-groundcover-backend/SKILL.md) and run its operational flow.

What that flow does for you (do **not** hand-edit `~/.cursor/mcp.json`):

1. Checks the workspace state lock (`check_state.py`). If a parent session already locked a backend, reuse it; subagents must not switch.
2. If no active lock, uses **AskQuestion** to pick a backend from: `prod-us-east-1` · `preprod-us-east-1` · `prod-eu-central-1` · `preprod-eu-central-1` · `None of these / I will provide manually`.
3. Verifies the active backend with `verify_backend.py <target>`; switches via `switch-groundcover-backend.sh <target>` only after explicit user approval.
4. Runs lightweight health checks before any analysis query, and re-verifies at every checkpoint — never assume the backend is still correct.
5. Releases the state lock at the end of the run via `release-groundcover-backend.sh` (best-effort, even on errors).

If the user has already given account/environment context (e.g. *"production EU"*, *"preprod US"*), pre-select the matching backend in the **AskQuestion** prompt but still confirm. If you can't infer the backend, present all four options.

**Hard stop** if `verify_backend.py` returns `MISMATCH` or `FAIL`, or if the user declines the switch and the required region's data is unreachable — do not run any Groundcover queries against the wrong backend. Surface that to the user and stop.

Cache the chosen backend ID — every section below (entity sync delay queries, OOM follow-ups, hand-off to `validate-account-resources`) must use the same backend, and any sub-skill the user is redirected to inherits this lock.

### 3. Capture Jira ticket context

Ask the user: *"Is there a Jira ticket for this investigation? Paste the key (e.g. `HSDEV-12345`) or say no."*

- **If a ticket key is provided** → confirm Jira MCP is available (per the table above; stop if not), then fetch the ticket via Jira MCP and pull:
  - **Account / customer name**
  - **Entity type** mentioned (req / application / candidate / …)
  - **Integration type / source system** (Workday, Successfactors, Avature, …)
  - **Symptom wording** (sync delay vs OOM / crash / restart / memory / CPU pressure — drives the **issue type** pick below)
  - **New vs update** wording (drives `delay_kind` for Entity Sync Delay)
  - **Started-at / first-noticed time** (drives the time window for queries)
  - Any specific entity IDs, error messages, or links the reporter provided

  Surface a short summary back to the user before proceeding so they can correct any misreading. Cache these values — the **Issue type** picker below will pre-select based on the symptom wording, §1 *Focus the search* will pre-fill its four fields from this, and §6 *Output* will post the final summary back to this ticket.
- **If no ticket** → record this and continue. The Issue type picker will fall back to plain **AskQuestion**, §1 will fall back to AskQuestion for all four fields, and §6 will skip the post-to-ticket step.

Only after all three gates pass, continue to **Issue type** below.

---

## Issue type

Use **AskQuestion** (single-select) to pick **one** investigation type before continuing. If the Jira ticket from preconditions clearly points to one type (e.g. mentions OOMKilled / restart loops / memory limit, or a degraded pod / CrashLoopBackOff / ImagePullBackOff / readiness failures), pre-highlight that option but still ask for confirmation.

| Option | When to pick it | Where to go |
|--------|-----------------|-------------|
| **Entity Sync Delay** | Entities arrive **later than expected** through the export → adapt → integration pipeline (lag, not permanent loss). | Continue to [Entity Sync Delay](#entity-sync-delay) below. |
| **Unhealthy Application** | A pod / workload in an integration **namespace** is degraded — CrashLoopBackOff, ImagePullBackOff, Pending/Unschedulable, readiness failures, repeated restarts, or sustained error logs — without (yet) a clear OOM signal. | Continue to [Unhealthy Application](#unhealthy-application) below. |
| **Out of Memory / Resources** | Workload is **OOMKilled**, restarting, throttled, or showing CPU/memory pressure (or the Jira ticket calls out resource limits / pod crashes). | Hand off to [Out of Memory / Resources](#out-of-memory--resources) below. |

If AskQuestion is unavailable, ask the same question conversationally with the three options and confirm before continuing.

### Future types

When new issue types ship, **add a row** to the picker above and a matching section below. Keep the picker mandatory so the user always makes an explicit choice.

---

## Out of Memory / Resources

This branch does **not** implement its own analysis — it delegates to the **`validate-account-resources`** skill, which is the canonical Groundcover-driven flow for OOM crashes, CPU/memory usage vs limits, queue health, and GitOps `requests`/`limits` recommendations.

### How to hand off

1. Read [`../../ps-dev/validate-account-resources/SKILL.md`](../../ps-dev/validate-account-resources/SKILL.md) and run it for this incident.
2. **Reuse the context already gathered** in preconditions when invoking it — do **not** re-prompt the user for things you already have:
   - Groundcover backend (from preconditions §2 above; the state lock is sticky, so the sub-skill inherits it)
   - Jira ticket key, account name, integration type, started-at time (from preconditions §3 above)
   - Workload name and namespace if the user / ticket already provided them
3. The sub-skill will still ask for missing inputs (e.g. workload name, environment, cluster) and run the full OOM / CPU / memory / queue-health analysis, then either apply or output GitOps `resources` edits per its own rules (`gitops_master` branch check, account file under `account_values/<env>/<account>.yaml`, etc.).
4. When the sub-skill finishes, return to the **Output** step of the branch that brought you here (Entity Sync Delay §6, Unhealthy Application §5) — its decision (`increase` / `decrease` / `hold`, plus CPU and queue sub-decisions) becomes the *Findings* / *Root Cause* / *Suggested Solution* you post back to the Jira ticket from preconditions.

### Don't reinvent the analysis

Do **not** try to compute OOM counts, CPU/memory bands, or queue ETAs inside this skill — that work lives in `validate-account-resources` (Steps 3, 4, 4a, 4b) and is kept consistent there. This skill's job for the OOM/Resources branch is **routing + ticket context + final summary**, not the metrics work.

---

## Unhealthy Application

Investigate **a pod or workload in an integration namespace that is in a degraded state** — CrashLoopBackOff, ImagePullBackOff / ErrImagePull, Pending / Unschedulable, readiness probe failures, repeated restarts, or sustained error logs — when the **failure mode is not yet known**. Goal: **find the degraded workload(s) in the namespace, classify the failure mode, and route to the correct follow-up** (resource bump, image/registry fix, app-level fix, platform escalation).

> If the failure mode is already known to be **OOMKilled / memory or CPU pressure**, skip this branch and use **Out of Memory / Resources** directly. If you discover OOM signals mid-investigation, jump to the escape hatch in §4.

**See [`references/unhealthy-application.md`](references/unhealthy-application.md)** for the gcQL / PromQL catalog used by the steps below (pod discovery, events, logs, restart/readiness/crash metrics).

### 1. Focus the search

We need values for these fields before going to observability:

| # | Field | Notes |
|---|-------|-------|
| 1 | `namespace` | **Required.** Examples: `integration-hiredscore-production`, `integration-hiredscore-preprod`, account-specific namespaces. Pull from Jira ticket if present; otherwise **AskQuestion** (free text). |
| 2 | `workload` | Optional. If the user / ticket already named a specific workload, skip pod discovery in §2 and jump straight to §3 for that workload. |
| 3 | `cluster` / `env` | Inherit from preconditions §2 (backend lock implies cluster/env). Ask via **AskQuestion** only if still ambiguous. |
| 4 | `time window` | Default `1h` for the live state and `24h` for trend. Widen if the Jira "first noticed" time is older. |

Stop and ask before running queries if `namespace` is missing — searching all namespaces is wasteful and noisy.

### 2. Discover degraded pods in the namespace

Use **Groundcover MCP** `query_entities` and `query_events` to enumerate unhealthy pods in `namespace`. Run these in parallel; do not loop pod-by-pod.

1. **List pods in the namespace** (live state) with `query_entities`, scoped to `kind:Pod` and `namespace:<namespace>`. Surface `name`, `workload`, `status_phase`, `containers_ready`, `restart_count`, `waiting_reason`, `last_terminated_reason`. See [`references/unhealthy-application.md`](references/unhealthy-application.md) §"Pod discovery".
2. **List warning events** in the namespace with `query_events` (`type:Warning k8s.namespace.name:<namespace>`). Group by `reason` to see the dominant failure mode (e.g. `BackOff`, `FailedScheduling`, `Unhealthy`, `FailedMount`).
3. **Cross-check workloads** with `query_entities` on `kind:Deployment` (and `StatefulSet` / `DaemonSet` when relevant) to find ones where `ready_replicas < replicas`.

Output of this step: a short table of `(workload, pod, status_phase, containers_ready, restart_count, dominant_event_reason)`. **Stop and ask the user to confirm which workload(s) to focus on** if more than one shows as degraded — do not aggregate across workloads.

### 3. Classify the failure mode

For each selected workload, decide the failure mode from the pod state and events:

| Symptom | Pod signal | Event reason(s) | Branch |
|---------|------------|-----------------|--------|
| **OOMKilled crash loop** | `last_terminated_reason=OOMKilled`; rising `groundcover_container_crash_count{crash_reason="OOMKilled"}` | `OOMKilling`, `BackOff` | **Switch to [Out of Memory / Resources](#out-of-memory--resources)** (escape hatch §4) — do not duplicate the analysis. |
| **CrashLoopBackOff (non-OOM)** | `waiting_reason=CrashLoopBackOff`; `last_terminated_reason` ≠ `OOMKilled` | `BackOff` | App-level crash. Pull recent **logs** and **Sentry** exceptions for the workload (see §3a). |
| **ImagePullBackOff / ErrImagePull** | `waiting_reason=ImagePullBackOff` or `ErrImagePull` | `Failed`, `BackOff` | Image / registry / `imagePullSecrets`. Not an app issue — escalate to platform / deployment owners. |
| **Pending / Unschedulable** | `status_phase=Pending` for sustained time | `FailedScheduling` | Quota / node capacity / affinity / taints. Check namespace `ResourceQuota` and cluster headroom; escalate to platform if cluster is full. |
| **Readiness failing while Running** | `status_phase=Running`, `containers_ready=false` | `Unhealthy` (`Readiness probe failed`) | Readiness probe / app startup / external dependency. Pull logs around probe failures. |
| **Repeated restarts, no crash reason in metrics** | `restart_count > 0` but no `crash_reason` increase | Often empty | App exception / panic / dependency timeout. Pull logs + Sentry. |
| **Volume / mount failures** | `status_phase=Pending` or stuck `ContainerCreating` | `FailedMount`, `FailedAttachVolume` | Storage / CSI — escalate to platform. |

If multiple symptoms apply, the **dominant** failure mode is the one with the highest event count or the one tied to the most recent state transition.

### 3a. Workload deep dive

For the selected workload(s) and failure mode, pull these in parallel (see [`references/unhealthy-application.md`](references/unhealthy-application.md) for exact queries):

1. **Recent logs** via `query_logs` — filter `workload:<workload>` and `level:error` (and `level:warning` when error is empty) over the incident window. If the dominant signal is a panic / exception, capture the **`exception_type`** / stack frame for §3b.
2. **Restart timeline** via `query_metrics` — `increase(kube_pod_container_status_restarts_total{namespace="<ns>", pod=~"<workload>.*"}[<window>])`.
3. **Crash counters** via `query_metrics` — `increase(groundcover_container_crash_count{namespace="<ns>", workload="<workload>"}[<window>])` grouped by `crash_reason` to distinguish OOM vs non-OOM crashes.
4. **Readiness over time** via `query_metrics` — `min_over_time(kube_pod_container_status_ready{namespace="<ns>", pod=~"<workload>.*"}[<window>])` to spot intermittent vs persistent readiness loss.
5. **Recent events for that workload** via `query_events` — filter `involved_object.name:<workload>*` and `type:Warning`.

### 3b. Exception triage (when crashes / restarts come from app errors)

If §3a points at a Python exception / panic and **Sentry MCP** is available, look up the `exception_type` and recent occurrences scoped to the workload's service and account. Capture the stack frame, first-seen, last-seen, and occurrence count — those go into the findings in §5.

If Sentry MCP is unavailable, fall back to the Sentry UI manually and quote the exception type / message from the logs you pulled in §3a.

### 4. Escape hatch — re-route to OOM / Resources

While running §2–§3, if you see **any** of the following for the selected workload, **stop the unhealthy-application flow and switch to [Out of Memory / Resources](#out-of-memory--resources)**:

- Non-trivial `OOMKilled` count — `increase(groundcover_container_crash_count{crash_reason="OOMKilled", namespace="<ns>", workload="<workload>"}[<window>])` clearly > 0 in the incident window.
- Sustained memory at/near limit (`groundcover_container_memory_used_percent` ≥ ~95%) or working set ≥ limit on the workload.
- Sustained CPU saturation paired with throttling (`groundcover_container_cpu_throttled_rate_millis` elevated alongside high `groundcover_container_cpu_usage_percent`).
- Exception types consistent with resource exhaustion (`MemoryError`, `WorkerLostError` from OOM, `SoftTimeLimitExceeded` paired with restarts).

Carry context forward when handing off: backend lock from preconditions §2, Jira ticket / account / entity context from preconditions §3, the resolved `namespace` and `workload`, and the time window. After `validate-account-resources` finishes, return here for §5 *Output* and post **one** combined Jira summary — do not double-post.

### 5. Output

Summarize **degraded workload(s)**, **failure mode**, **evidence** (event reasons, exception types, log excerpts, restart / crash / readiness metrics), and **next owner** (Connect vs ATS vs platform vs deployment owners).

**Post the summary to the Jira ticket (approval-gated).** Same rules as the Entity Sync Delay §6 *Output* — if a Jira ticket was identified in preconditions and Jira MCP is available, ask via **AskQuestion** whether to post, and on approval post via Jira MCP using exactly:

```
h1. {color:#0747a6}*Findings* {color}
<bullet list: degraded workload(s), pod state, dominant event reason, exception types from logs / Sentry, restart and crash counts — keep links short>

h1. *{color:#0747a6}Root Cause{color}*
<one paragraph: which failure mode and why, grounded in the findings above>

h1. *{color:#0747a6}Suggested Solution{color}*
<concrete next actions and owner; include any tickets to file, runbooks to follow, image/version bumps, configmap fixes, or hand-off to validate-account-resources if OOM was confirmed>
```

Skip this step if no ticket was identified, if Jira MCP is unavailable, or if the user declines.

---

## Entity Sync Delay

Investigate **lag from source-system change to entity availability downstream** (export → adapt → persisted integration payload). Symptom: entities arrive **later than expected**, not missing permanently.

**Read [`references/pipeline.md`](references/pipeline.md) first** — it covers the three-stage Celery chain (`hs_export → squid → hs_workflows`), Mongo collections, queue naming, adaptation config resolution, and Workday SOAP quirks. Use its §3 *"Where each stage shows up in symptoms"* table to decide which sub-step to focus on; the branches below decide **what kind of root cause** to look for.

> Hint: the `hs_export` Celery `AsyncResult` only tracks **stage 1**; downstream stages need worker logs / Mongo / metrics.

### 1. Focus the search

We need values for four fields before going to observability:

| # | Field | Options |
|---|-------|---------|
| 1 | `integration_type` | `ats` · `hcm` · `vms` · `crm` · `lms` · `cap` · `rss` · `other` |
| 2 | `entity_type` | `req` · `application` · `candidate` · `user` · `employee` · `other` |
| 3 | `account_name` | Free text |
| 4 | `delay_kind` | `new-entity` · `existing-entity` |

**Order of operations:**

1. **Try the Jira ticket first.** If a ticket was captured in preconditions, fetch it via **Jira MCP** and infer as many of the four fields as you can from its title, description, and comments (e.g. account name, entity type, "new vs update" wording).
2. **Confirm and fill gaps.** Show the user the inferred values and use **AskQuestion** to confirm or correct each one (single-select per field, batched). For fields you couldn't infer, fall back to the picker options in the table above.
3. **No ticket / Jira MCP unavailable.** Use **AskQuestion** with all four questions in **one batch** (single-select each) using the options in the table above.
4. If AskQuestion is unavailable, ask the same four questions conversationally and confirm answers before continuing.

Only proceed to observability after all four are answered.

#### `delay_kind` semantics

| Value | Meaning | Pipeline focus |
|-------|---------|----------------|
| `new-entity` | Entity was **created** in the source system and hasn't shown up downstream within expected SLA. | **Stage 1 first** (hs_export / source pull). If raw exists, move to stages 2–3. |
| `existing-entity` | Entity already exists; an **update** isn't propagating in time. | Same as new but anchored on **change detection / trigger field**; if raw is fresh but processed isn't, look at squid readapt and hs_workflows. |

### 2. Observability first

Use Grafana MCP, Groundcover, or Prometheus **before** deep log dives. **Filter every query by the answers from §1** (`integration_type`, `entity_type`, `account_name`, `delay_kind`).

1. **Sync latency** — `time_to_integration_saved_ms_summary` for `req` / `application` (median vs spike).
2. **Failures** — `hs_celery_task_counter` for `hs_export`, then `squid` (and related workers); read **`exception_type`** / **`short_task_name`**. Once you have an `exception_type`, use **Sentry MCP** (if available) to pull the full stack trace and recent occurrences for that exception scoped to the affected account / service.
3. **Duration** — `hs_celery_task_ms_summary`: higher avg duration + high latency metric → backlog or slow tasks; failures + retries → delay.

**PromQL catalog:** [references/entity-sync-delay.md](references/entity-sync-delay.md).

Filter by **`account_id`** when labels exist. If metrics are empty, widen time range or confirm namespace/cell.

### 3. Interpretation (compact)

| Signal | Lean toward |
|--------|-------------|
| Rising **`FAILURE`** on **hs_export** / **squid** for this account | Task errors, DLQ, bad payload — trace **`exception_type`**, fix or escalate |
| High **`hs_celery_task_ms_summary`** / slow **top tasks** for account | Backpressure, slow downstream, or oversized batches |
| High **`time_to_integration_saved_ms`** **without** matching failures | Scheduling/export gaps, rate limits, or ATS polling lag — correlate timelines |
| **OOMKilled** crashes / pod restarts / sustained memory or CPU saturation on the worker(s) handling this account | **Resource pressure** — the delay is a symptom, not the root cause. **Switch to** the [Out of Memory / Resources](#out-of-memory--resources) branch and hand off to `validate-account-resources`. |

#### Escape hatch — re-route to OOM / Resources mid-investigation

While running steps **§2–§4** for an Entity Sync Delay, if you observe **any** of the following, **stop the sync-delay flow and switch to the [Out of Memory / Resources](#out-of-memory--resources) branch**:

- **Non-trivial OOMKilled count** for the relevant worker — query `increase(groundcover_container_crash_count{crash_reason="OOMKilled", container="integration", workload=~"hs_export|squid|hs_workflows.*"}[<incident window>])` (substitute the incident window from preconditions / §1 — e.g. `1h`, `6h`, `1d`). Never read the raw counter without `increase()`; the bare value is cumulative since pod start and is not a usable threshold.
- **Pod restarts** clustering around the delay window (Groundcover crash events / restart counters), especially for workers tied to the affected account.
- Memory at/near limit (`groundcover_container_memory_used_percent` peaks ≥ ~95%) or working set ≥ limit on the worker, sustained — not a one-off blip.
- Sustained CPU saturation **with** throttling (`groundcover_container_cpu_throttled_rate_millis` consistently elevated alongside high `groundcover_container_cpu_usage_percent`) on the worker handling this account's tasks.
- Celery task failures whose `exception_type` is consistent with resource exhaustion (e.g. `MemoryError`, `WorkerLostError` from OOM, `SoftTimeLimitExceeded` paired with restarts).

When you hand off, **carry the context forward**: backend lock from preconditions §2, Jira ticket / account / entity from preconditions §3, the worker workload name you've already identified, and the time window. After `validate-account-resources` finishes, come back here for §6 *Output* and post a single combined Jira summary — do not double-post.

### 4. Branch by `delay_kind`

#### 4a. `new-entity` branch

Run these checks **in order**; stop at the first one that explains the delay.

1. **Compare creation timestamps — HiredScore vs source system.**
   Mostly applies when the integration is **Workday**. Pull the entity's **created-at in HiredScore** and **created-at in Workday**; the gap defines the delay window to explain.
2. **Queue waiting time.**
   Check the time the application/req was **created** vs when it was **picked up** by the worker. Use the **`task_time_in_queue_ms_summary`** (per-task, consumer-side) and **`time_in_queue_ms_summary`** (broker-side) metrics from [`references/entity-sync-delay.md`](references/entity-sync-delay.md) §"Queue waiting time" — comparing the two isolates broker lag vs consumer pickup lag. If queues were heavily loaded and the entity sat waiting, **that is the root cause** — record queue depth / age and stop here.
3. **Date-range export task missed it (Workday RaaS indexing lag).**
   Check the Workday **SOAP/RaaS** export task's **date range** for that account/integration. If we never received the entity from Workday in that window, the entity was created **before** that task ran but did **not** appear in the RaaS report — this is **delayed indexing on Workday's side**, not our pipeline.
4. **WQL fallback for missing applications.**
   For **new application** sync delays where **WQL is enabled** for the account, follow [Export Missing Application IDs via Distribute Application Status Events](https://confluence.workday.com/display/HSCG/Export+Missing+Application+IDs+via+Distribute+Application+Status+Events).
   **Caveat:** only useful when **the queue is not heavily loaded** — otherwise the WQL-driven re-export will sit in the same queue and won't help.
5. **Fallback — Groundcover logs / traces.**
   If none of the above explains the gap, dig into **Groundcover** logs and traces for the worker / account / entity to reconstruct what happened.

Tools to use along the way: **Groundcover MCP** (logs/traces), **Sentry MCP** (exception details / stack traces), **Jira MCP** (link findings to ticket if one exists), **Grafana MCP** + queries from [`references/entity-sync-delay.md`](references/entity-sync-delay.md).

#### 4b. `existing-entity` branch

Similar to `new-entity`, but the first thing to nail down is **which field changed** — the trigger that should have caused the re-sync.

1. **Identify the changed field.**
   Ask the user (or pull from the source system) what field on the entity was updated and approximately when. The expected re-sync mechanism depends on **integration_type** and the field.
2. **`integration_type = ats`** — the **ongoing integration** should catch the change the same way it catches a new entity: via **date-range pulls from Workday** (RaaS / SOAP). Re-run the `new-entity` checks **§4a (1)–(3)** focused on the **change timestamp** instead of the create timestamp.
3. **`integration_type = hcm`** — re-syncs are driven by a **defined trigger-field list**. Confirm the changed field is on that list before assuming HCM should have re-synced.
   Reference: [Integrated systems — trigger fields](https://confluence.workday.com/display/HSCG/Integrated+systems+-+trigger+fields).
   - **Field on the list** → expect a re-sync; investigate why it didn't fire (queues, failed task, missed window) using Groundcover + the metrics in [`references/entity-sync-delay.md`](references/entity-sync-delay.md).
   - **Field not on the list** → not a delay, **not supported as a trigger**. Communicate that to the user.
4. **Fallback — Groundcover logs / traces** for the worker / account / entity around the change time, same as §4a (5).

### 5. Single-entity reproduction (optional)

- **Re-export (stage 1)** — `integration-send-task` → hs_export client (export by ID).
- **Readapt (stage 2)** — `integration-send-task` → squid client (`send_dispatch_adapt_raw_entities` / `send_adapt_entities_by_external_id`); useful when raw is fine but processed entity is stale or wrong.
- **Local end-to-end** — `integration-activate-workers` (three terminals: hs_export, squid, hs_workflows).
- Verify each stage in Mongo: `*_raw_entity` (stage 1), `application` / `req` / etc. (stage 3), `*_processing_log` (audit).

### 6. Output

Summarize **root cause hypothesis**, **evidence** (metric panels / task names / exceptions), and **next owner** (Connect vs ATS vs platform).

**Post the summary to the Jira ticket (approval-gated).** If a Jira ticket was identified during preconditions and Jira MCP is available, ask the user via **AskQuestion** whether to post the summary as a Jira comment. On approval, post via Jira MCP using **exactly** the headings and order below (Jira wiki markup):

```
h1. {color:#0747a6}*Findings* {color}
<bullet list of evidence: metric panels / task names / exception types / log excerpts — keep links short>

h1. *{color:#0747a6}Root Cause{color}*
<one-paragraph root cause hypothesis grounded in the findings above>

h1. *{color:#0747a6}Suggested Solution{color}*
<concrete next actions and owner (Connect vs ATS vs platform); include any tickets to file / runbooks to follow / re-export commands to run>
```

Skip this step if no ticket was identified, if Jira MCP is unavailable, or if the user declines.

---

## Related skills

| Skill | Use |
|-------|-----|
| [`hs-switch-groundcover-backend`](../../default/hs-switch-groundcover-backend/SKILL.md) | Pick / lock / verify the Groundcover `X-Backend-Id` for this run (preconditions §2) |
| [`validate-account-resources`](../../ps-dev/validate-account-resources/SKILL.md) | OOM / CPU / memory / queue-health analysis and GitOps `resources` recommendations — used by the **Out of Memory / Resources** branch, the unhealthy-application escape hatch (§4), and the sync-delay escape hatch |
| `integration-send-task` | Export by ID/type/range; squid readapt |
| `integration-activate-workers` | Local Celery for hs_export / squid / hs_workflows |
