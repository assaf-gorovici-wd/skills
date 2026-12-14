---
name: validate-account-resources
description: >-
  Groundcover MCP: analyze workload CPU/memory and OOMs, recommend GitOps resource changes
  (raise, lower, or hold). Requires workload and environment; if cluster cannot be inferred from
  Groundcover, ask for cluster (cell, environment, region). Default 5-day window. Apply YAML only
  when the integration GitOps repo is on gitops_master (clone folder name may vary); else guide
  the user and put suggestions in output. Use for OOM investigation, rightsizing, or validating
  account resources vs usage.
---

# Validate Account Resources

Use the **Groundcover MCP** to quantify **OOM crashes**, **memory/CPU usage vs limits**, and **assigned resources** for a named workload, then decide whether **GitOps** `requests`/`limits` should go **up**, **down**, or **stay**. Prefer evidence over guesswork; do not inflate resources for a handful of sporadic crashes without corroborating metrics.

When you need to read or edit account/service values, **resolve** the relevant **GitOps** repo from the **current workspace** first; if it is not there, also search **`~/hiredscore/git/`** (see **Step 6a**) before treating the clone as missing.

### Integration GitOps repo (terminology)

| Concept | Meaning |
|--------|---------|
| **Integration GitOps repository** | The **integration** Git repository whose GitOps configuration is maintained on branch **`gitops_master`**. This is what the skill refers to when validating Git before applying resource YAML edits. |
| **Local folder name** | The clone directory **may be named differently** (e.g. `integration_gitops`, `integration`, or another path). **Do not assume** the folder is literally `integration_gitops`—resolve the correct repo by **remote URL**, **content** (e.g. `integration_chart/`, `account_values/`), **`~/hiredscore/git/`** when absent from the workspace (see **Step 6a**), or **ask the user** which path is the integration GitOps repo. |

**Branch rule:** edits applied to **files in that integration repo** should be made only when the checkout is on **`gitops_master`**. See **Step 6a** before changing any file there.

---

## Prerequisites

| Requirement | Purpose |
|-------------|---------|
| **Groundcover MCP** enabled in Cursor | `query_metrics`, `get_workloads`, `query_events` / `gcql_query` as available |
| **Groundcover RabbitMQ metrics** available in selected backend | Queue health (`rabbitmq_queue_consumers`, `rabbitmq_queue_messages`, `rabbitmq_queue_messages_ready`) |
| **Integration GitOps repo on `gitops_master`** | Required **before applying** resource edits in that repo (folder name on disk may vary); read-only analysis can use another branch if needed |
| **GitOps repo** (optional but recommended) | Resolve current `resources` and **git history** for recent bumps |

If the Groundcover MCP is **not** available (tools missing, reconnect failed, or health checks fail): **stop immediately** and return only this type of message:

- `No Groundcover data available: MCP is not up or not reachable.`
- `Install/configure MCP here: https://confluence.workday.com/display/HSSUPPORT/Install+MCP+-+HiredScore`

Do **not** output analysis summary, trend tables, recommendations, or YAML suggestions when MCP is unavailable.

---

## Step 0 — Collect inputs

Ask only for what is missing.

When user input/approval is required, use the Question/Answer widget (`AskQuestion`) instead of free-text prompts.

| Input                                                               | Required | Default / notes |
|---------------------------------------------------------------------|----------|-----------------|
| **Environment** (e.g. `production`, `preprod`)                      | Yes | Ask if omitted |
| **Workload name** (e.g. `hiredscore-hs-export-ats-workday-default`) | Yes | Ask if omitted |
| **Cluster** (e.g. `preprod-0001`)                                   | Conditional | Discover first; if ambiguous or not inferable, ask user explicitly |
| **Cell / region**                                                   | Conditional | Ask when cluster cannot be resolved from workload + environment |
| **Namespace**                                                       | Optional | Narrow filters; if unknown, derive from workload list or labels |
| **Time range**                                                      | Optional | **Default: 5 days** (`[5d]` or equivalent start/end) |

Record the chosen window explicitly in the final report.

---

## Step 1 — Resolve cluster and environment mapping first

1. Discover available infrastructure context from Groundcover before workload lookup:
   - Use **`get_k8s_infrastructure_list`** (`type: "namespaces"`) to sample available `env` + `cluster` combinations.
   - Use workload-level labels (`cluster`, `env`, `clusterId`, `region`) from metrics where needed.
   - Verify the active Groundcover dataset/backend context includes the target cluster/instance. If expected cluster namespaces are absent, treat it as a context mismatch (not immediate workload absence).
2. Attempt mapping using user input:
   - Prefer exact cluster if provided.
   - Otherwise map from environment and workload results.
   - If still ambiguous or no match, ask user to provide **cluster, cell, environment, and region**.
3. Backend context note:
   - Groundcover tools may not expose `backendId` directly.
   - Backend selection/switching is handled outside this skill by the default backend rule/skill flow.
   - If cluster mapping appears inconsistent, confirm backend context with that flow before continuing.
4. If mapping still fails:
   - Ask the user to confirm **cell, environment, and region**.
   - First, enumerate discovered options from Groundcover/known mappings (clusters, environments).
   - Use `AskQuestion` to present selectable options instead of free text.
   - Include at least:
     - discovered cluster options,
     - `None of these / I will provide manually`.
   - Example prompt text: "I cannot infer a unique cluster for this workload. Please choose from available options."

## Step 2 — Confirm workload identity after mapping

1. Call **`get_workloads`** with `workloadNameFilter` and, when known, filtered `namespaces`/`cluster`.
2. Align **env**, **cluster**, **namespace**, and **pod count** with what the user cares about. The same workload name can exist in more than one namespace (e.g. `*-production` vs `*-production-bg`); **do not mix series** unless the user asked for both.
3. If workload is not found in one environment, retry in other likely environments/clusters from Step 1 before concluding it is missing.
4. Only conclude "workload not found" after confirming the Groundcover backend context includes the expected cluster/instance.

---

## Step 3 — OOM crashes (canonical metric)

Use the counter **`groundcover_container_crash_count`** with **`crash_reason="OOMKilled"`**.

**Correct pattern** (total OOM events in the window):

```promql
sum(
  increase(
    groundcover_container_crash_count{
      crash_reason="OOMKilled",
      workload="<workload>",
      namespace="<namespace>",
      env="<environment>",
      container="integration"
    }[<RANGE>]
  )
)
```

**Do not** use `count(rate(...))`, raw counter values without `increase`, or `count_over_time` of unrelated series as a proxy for “number of OOMs” — those measure different things.

Optional: `sum by (crash_reason) (increase(...))` to see **OOMKilled** vs other reasons.

### Namespace disambiguation after metrics query (required)

After the first metrics query set (OOM/resource identity checks), if results show the same workload under multiple namespaces, stop and ask the user to choose one namespace before continuing.

- Use `AskQuestion` (single-select).
- Prompt style example:
  - `I found this workload in <env> (cluster <cluster>) under two namespaces. Which scope should I analyze?`
- Include namespace options (and cluster/env labels when helpful).
- Continue only after one namespace is selected.
- Do not aggregate multiple namespaces unless user explicitly asks for combined analysis.

---

## Step 4 — Usage vs limits (memory and CPU)

Use Groundcover metrics (names may include):

| Metric | Use |
|--------|-----|
| `groundcover_container_memory_used_percent` | Usage vs **limit** (OOM context) |
| `groundcover_container_memory_working_set_bytes` | Absolute memory |
| `groundcover_container_memory_limit_bytes` / `groundcover_container_cpu_limit_m_cpu` | Confirmed limits from metrics |
| `groundcover_container_cpu_usage_percent` | CPU vs limit |
| `groundcover_container_cpu_throttled_rate_millis` | CPU throttling pressure (capacity contention) |
| `groundcover_container_cpu_request_usage_percent` / `groundcover_container_cpu_request_m_cpu` | CPU vs request and request baseline |

For resource and crash analysis, **always** filter **`container="integration"`** (main app container). Do **not** aggregate or report sidecar containers (e.g. statsd exporters) for CPU/memory decisions or OOM counts.

Also filter by **`workload`**, **`namespace`**, and **`env`** as needed.

Compute **qualitative bands** over the same `<RANGE>` as OOMs:

- **Average** usage vs limit (e.g. `avg_over_time` per series, then aggregate sensibly).
- **Peak** (e.g. `max_over_time`) for memory and CPU.
- For CPU, also compute sustained pressure indicators (see Step 4a) before recommending changes.

Avoid quoting a single number without saying whether it is **per-pod**, **aggregated**, or **max across replicas**.

---

## Step 4a — Detailed CPU analysis (required for CPU recommendations)

For CPU recommendations, do not rely on a single `max` spike. Build a fuller signal using the same windows (`5d`, `3d`, `1d`) and `container="integration"` scope.

### Required CPU signals

1. **CPU usage vs limit**:
   - `avg(avg_over_time(groundcover_container_cpu_usage_percent{...}[<RANGE>]))`
   - `max(max_over_time(groundcover_container_cpu_usage_percent{...}[<RANGE>]))`
2. **CPU usage vs request**:
   - `avg(avg_over_time(groundcover_container_cpu_request_usage_percent{...}[<RANGE>]))`
   - `max(max_over_time(groundcover_container_cpu_request_usage_percent{...}[<RANGE>]))`
3. **CPU throttling intensity**:
   - `avg(avg_over_time(groundcover_container_cpu_throttled_rate_millis{...}[<RANGE>]))`
   - `max(max_over_time(groundcover_container_cpu_throttled_rate_millis{...}[<RANGE>]))`
4. **Assigned CPU context**:
   - runtime `groundcover_container_cpu_request_m_cpu` and `groundcover_container_cpu_limit_m_cpu`
   - GitOps request/limit from values files

### Interpretation rules (CPU)

- **Burst-only pattern:** peak CPU >100% but average CPU remains moderate and throttling is low/rare. This usually does **not** justify immediate limit increase.
- **Sustained saturation pattern:** average CPU near limit (e.g. high and persistent across `5d`, `3d`, `1d`) and/or recurring throttling. This supports a CPU increase recommendation.
- **Overprovisioned pattern:** low average CPU, limited bursts, and near-zero throttling across windows. This supports a CPU decrease/rightsize recommendation.

When CPU and memory conclusions differ, provide both explicitly (for example: memory hold, CPU small increase).

---

## Step 4b — Rabbit queue health analysis (Groundcover MCP; additive, keep core flow unchanged)

This step is **additive** to the existing Groundcover analysis. Do not remove or weaken any existing CPU/memory/OOM logic.

### Goal

From Groundcover RabbitMQ metrics, collect:

- Current **consumers** (**per-queue** for interpretation; optional **labeled** aggregate sum — see **Delta and ETA calculations**)
- Current **messages in queue** (total and ready when available)
- **3-hour message delta**
- **Drain ETA** estimate with current consumers
- Recommendation whether `max_worker_count` should change for the client

### Required behavior

1. Confirm metric names exist in the selected Groundcover backend (`query_metrics` `get_names` / `search_metrics_metadata`):
   - `rabbitmq_queue_consumers`
   - `rabbitmq_queue_messages`
   - `rabbitmq_queue_messages_ready` (optional but recommended)
2. Resolve variables:
   - `environment` from user input (`production`, `preprod`, etc.; maps to `applicative_environment` label where applicable)
   - `service` defaults to `squid` for squid workloads unless user says otherwise
   - `account_id` derived from workload/account naming (ask only when ambiguous)
   - For queue regex selectors, always scope consumers/messages to both:
     - `queue=~".*<account_id>.*"`
     - `queue=~".*<service>.*"`
     - Never use account-only queue selectors for consumer totals.
3. Query windows:
   - **Current snapshot**: instant query at `now`
   - **Trend window**: range query over last **3h** with a practical step (e.g. `60s` or `300s`)

### Delta and ETA calculations

**Consumers: per-queue vs `sum()` (reporting, not a behavior change):** RabbitMQ exposes **one time series per queue**. A **`sum(rabbitmq_queue_consumers{...})`** over all selectors that match multiple queues is the **sum of consumers across every matching queue** (many queues × consumers each). **Do not** present that value as “consumers on one queue” or compare it to a **per-queue** operational cap (e.g. max consumers/workers per queue, commonly on the order of **~20**) without explicitly labeling it as an **aggregate across queues**. For proximity to a **per-queue** ceiling and for `max_worker_count` rationale, use **`max by (queue) (rabbitmq_queue_consumers{...})`**, **`topk(K, ...)`**, and/or a short **`sum by (queue) (...)`** table (same `applicative_environment` + account + service queue filters as elsewhere). You may still compute **`sum(...)`** as an optional **fleet-wide** total; if included, label it clearly (e.g. “sum of consumers across all matching queues”).

Compute the following from queue messages series scoped to account/service/environment:

- `current_total_messages` = latest value of `rabbitmq_queue_messages` (same filters as today; **`sum(...)`** here is correct for **total backlog** across matching queues)
- **Per-queue consumers (use for interpretation and “near ceiling”):** instant query using the same filters as the Consumers panel, e.g. **`max by (queue) (rabbitmq_queue_consumers{applicative_environment="<env>", queue=~".*<account_id>.*", queue=~".*<service>.*"})`** and/or **`topk(5, sum by (queue) (rabbitmq_queue_consumers{...}))`**, and/or a **`sum by (queue) (...)`** table of queue → consumers
- **Optional aggregate consumers across queues:** `sum(rabbitmq_queue_consumers{applicative_environment="<env>", queue=~".*<account_id>.*", queue=~".*<service>.*"})` — **only** with explicit **aggregate** labeling in the output if you show the scalar (do not treat as a single-queue count)
- `messages_3h_ago` = earliest value in last 3h window
- `delta_3h` = `current_total_messages - messages_3h_ago`
- `drain_rate_per_hour`:
  - if `delta_3h < 0` then `abs(delta_3h) / 3`
  - else treat as backlog growth or flat (no positive drain rate)
- `eta_hours`:
  - if `drain_rate_per_hour > 0` then `current_total_messages / drain_rate_per_hour`
  - else `N/A` (backlog not draining)

### Interpretation for `max_worker_count`

Use queue trend as an **additional** signal (not a replacement for CPU/memory/OOM rules):

- **Increase candidate** when:
  - backlog is growing (`delta_3h > 0`) or flat at high level, **and**
  - ETA is very large or unavailable (not draining), **and**
  - **per-queue** consumers (from `max by (queue)` / per-queue table — not an unlabeled `sum()` across queues) are near the known **per-queue** operational ceiling and/or CPU has headroom.
- **Hold** when:
  - backlog is draining (`delta_3h < 0`) with reasonable ETA and no user-impact indicators.
- **Decrease/avoid increase** when:
  - queue is near-zero and stable, or **per-queue** consumers are mostly idle.

When recommending `max_worker_count` increase:

1. Keep increments conservative (e.g. +10-30% step or small absolute bump).
2. Reconcile with CPU findings (Step 4a) and quota checks (Step 5).
3. Prefer account-specific override in `account_values/<env>/<account>.yaml`.
4. Keep service-specific scope (e.g., `squid`) and do not change unrelated services.

### If Rabbit queue metrics are unavailable in Groundcover

- Continue and complete the original Groundcover resource analysis unchanged.
- In output, set queue section to `not available (RabbitMQ metrics missing in current Groundcover backend/scope)`.
- Do not block the core skill when queue metrics are missing.

---

## Step 5 — Cluster / quota sanity (before recommending increases)

Before recommending **higher** `requests` or `limits`:

1. Consider **namespace ResourceQuota**, **LimitRange**, and **cluster allocatable** headroom if you have access (kubectl, internal docs, or platform dashboards). If you cannot verify, **state that assumption** and still give a conservative recommendation (smaller steps, or “confirm quota before applying”).
2. Do not propose limits that are obviously **unschedulable** for the node pool (e.g. single-replica memory larger than common node capacity) without flagging the risk.

---

## Step 6 — Decision rules

### When to **increase** resources

Recommend **increase** only if evidence supports it, for example:

- **Non-trivial `OOMKilled` count** over the window **and**
- Memory metrics show **repeated** pressure at the limit (e.g. peaks near **100%** of limit, or working set near/above limit), **or** a clear sustained upward trend — not a single stray point.
- For CPU increases, require **sustained CPU pressure evidence** from Step 4a (not just a single spike): recurrent high usage and/or recurrent throttling across windows.

**Sporadic OOMs** (very low count, no matching memory pressure in the same window): prefer **investigation** (job shape, leaks, batch spikes) or a **small** bump / HPA review rather than a large limit increase.
**Sporadic CPU peaks** without sustained pressure or throttling: prefer **hold** + monitoring and optional small bump only if there is user-facing impact (latency/error/backlog).

When you recommend an increase:

1. **Locate** the authoritative YAML with this strict order:
   - First target: `<integration-repo>/.../account_values/<env>/<account>.yaml`
   - If `resources` are not explicitly present there, treat them as **inherited** from environment/service defaults, but keep recommendation targeting the **account file**.
   - Use service/environment defaults (e.g. `<env>/values.yaml`) only to compute the current effective baseline; do **not** use them as the primary change target for account-specific tuning.
   - Read **current/effective** `resources.requests` / `resources.limits` and state whether values are explicit in account file or inherited.
2. **`git log` / `git blame`** (or IDE history) on that block: if the limits were **raised recently** (use a reasonable threshold, e.g. last **14 days**), **warn** the user that another raise may stack on a fresh change — suggest confirming the prior rollout and whether OOMs persisted after it.

### When to **decrease** resources

Suggest **decrease** when **all** of the following hold over the window:

- **OOMKilled** count is **negligible or zero** (and no systematic crash pattern).
- Observed usage stays **well below** half of **limit** (and below **request** where relevant) — e.g. sustained headroom **> 2×** typical working set vs limit, without chronic throttling that hurts SLOs.
- For CPU decreases, confirm low CPU utilization plus low throttling over `5d`, `3d`, and `1d`; avoid reductions when burstiness is frequent.

Phrase as a **rightsizing** suggestion with risk notes (spiky workloads may need buffer).

### When to **hold**

Mixed signals (low average, rare spikes, few OOMs, or uncertain throttling impact): recommend **hold** + monitoring + optional small adjustments; cite metrics.

### CPU-specific recommendation output (required)

Always include a CPU sub-decision, even when the overall decision remains a single word:

- `CPU recommendation`: `increase` / `decrease` / `hold`
- `CPU rationale`: 2-3 bullets using Step 4a signals (usage %, request usage %, throttling, and trend windows)
- `CPU confidence`: `high` / `medium` / `low`

---

## Step 6a — Validate the integration GitOps repo before applying YAML changes

Use this whenever the outcome could include **editing files in the integration GitOps repository** (the integration repo that uses **`gitops_master`** for GitOps config—see **Integration GitOps repo (terminology)** above). The **local directory name is not fixed**; validate the **git root** you will edit, not a hard-coded folder name.

If the target values live **only** in a **different** GitOps repo (not the integration repo), skip this branch check for the integration repo; apply that repo’s own conventions if documented.

### Convention

| Item | Value |
|------|--------|
| Repository | **Integration GitOps repository** (integration repo; **folder name on disk may vary**) |
| Branch for GitOps config | **`gitops_master`** |

### Validation (run from that repo’s root)

1. **Resolve** the integration GitOps repo path (same discovery order every time; no change to pass/fail rules):
   - **Workspace first:** search open **workspace folder(s)** for a directory that contains **`integration_chart/`** and **`account_values/`** (or other known layout for your org’s integration GitOps repo).
   - **Then `~/hiredscore/git/`:** if nothing is found in the workspace, search **`$HOME/hiredscore/git/`** (same markers: `integration_chart/`, `account_values/`). Typical clone directory names include **`integration_gitops`** and **`integration`**; if several candidates match, prefer the tree that matches **remote URL** / **account_values** layout and **do not** confuse with unrelated repos named `integration_*`.
   - **Ask the user** only if still unresolved: **“Which path is the integration GitOps clone?”** (do not assume it is named `integration_gitops`).
2. Run **`git rev-parse --is-inside-work-tree`** and **`git branch --show-current`** (or `git symbolic-ref --short HEAD`) in that directory.
3. **Pass** if the current branch name is **`gitops_master`** and the repo is a valid git work tree.
4. **Fail** if any of the following:
   - The integration GitOps repo could not be found or identified
   - Git commands error (not a clone, corrupt metadata, etc.)
   - Current branch is **not** `gitops_master`

### When validation fails — user guidance (do not act without approval)

1. **Do not** run `git checkout`, `git switch`, `git pull`, or any branch-changing command **unless the user explicitly asks you to** (e.g. “checkout gitops_master for me”).
2. **Do** tell the user clearly that:
   - Integration GitOps changes should be made from **`gitops_master`** on the **integration** GitOps repo (whichever path they use locally).
   - They should locally switch that repo to **`gitops_master`** (for example: `git fetch origin` and `git checkout gitops_master`, or equivalent), then **confirm** when ready.
3. If the user **does not** switch branches or **declines** automation: treat **`integration_gitops_edits_allowed` = false** (flag name is historical; meaning: **edits to the integration GitOps repo are not allowed**).

### Effect on file edits

| State | Behavior |
|-------|----------|
| Validation **passes** (`gitops_master`) | You **may** apply justified YAML edits per Step 7. |
| Validation **fails** or user **did not** move to `gitops_master` | **Do not** write or patch files in the **integration GitOps repo**. Still complete the Groundcover analysis and decision. **Put all proposed YAML changes only in the output** (copy-paste-ready blocks or a unified diff in markdown). |

Reading YAML on another branch for **context** is allowed; **persisting** changes is not until the branch rule is satisfied and the user wants edits applied.

---

## Step 7 — GitOps edits (only if justified **and** Step 6a allows)

1. Proceed with patches **only** when Step 6a validated **`gitops_master`** (or the user explicitly approved a branch change and validation now passes).
2. For `integration_gitops/integration_chart`, resolve the **account-specific** file first:
   - Preferred target: `integration_gitops/integration_chart/account_values/<environment>/<account>.yaml`
   - Do this by deriving account id from workload/namespace and matching it to `<account>.yaml`.
3. Always deliver account-specific override suggestions/edits in that account file, even when current resources are inherited from environment defaults.
4. Change **only** the values files that apply to that account’s deployment (match account/service/integration structure — e.g. `hs_export.accounts.<account>.systems.<type>.<integration>.resources` for integration chart patterns).
5. **Do not** suggest or apply account resource changes in environment-wide defaults such as:
   - `integration_gitops/integration_chart/<environment>/values.yaml`
   unless the user explicitly requests a global environment default change.
6. Keep **request ≤ limit** and preserve existing chart conventions (indentation, anchors).
7. Do not refactor unrelated YAML.
8. If Step 6a **does not** allow edits: **skip** this step for the repo; include the same content as **suggested changes** in the report (see Output template).

---

## Output template

Deliver the same structure every run:

Precondition: MCP health checks succeeded. If not, follow the MCP-unavailable rule in **Prerequisites** and stop.

### 1) Scope table

| Field | Value |
|------|-------|
| Environment | `<env>` |
| Cluster | `<cluster>` |
| Namespace | `<namespace>` |
| Workload | `<workload>` |
| Time range | `<range>` |
| Backend context | `<active backend context (managed by default backend rule/skill)>` |
| Resources decision | `increase` / `decrease` / `hold` (same conclusion as section 5; fill after analysis) |
| Resource config last update | `<date, commit message>` from `git blame`/`git log` on current resource block (or `not available`) |

### 2) OOM trend comparison table

Counts: **`container="integration"`** and **`crash_reason="OOMKilled"`** only.

Use fixed windows when data exists:

| Window | OOMKilled count | Interpretation |
|--------|------------------|----------------|
| Last 5d | `<n>` | baseline |
| Last 3d | `<n>` | mid-range trend |
| Last 1d | `<n>` | most recent trend |

Add a one-line trend summary, for example:
- `Trend: 100 (5d) -> 10 (3d) -> 0 (1d), indicating recent stabilization.`

### 3) Resource behavior comparison table

All values below: **`container="integration"`** only (no sidecars).

| Metric | Avg (5d) | Peak (5d) | Avg (3d) | Peak (3d) | Avg (1d) | Peak (1d) |
|--------|----------|-----------|----------|-----------|----------|-----------|
| Memory used % | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |
| CPU used % | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |
| CPU throttled rate (mCPU) | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |
| Memory working set | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |

### 4) Limits and assigned resources table

Runtime row: limits/requests from metrics for **`container="integration"`** only.

| Source | CPU request | CPU limit | Memory request | Memory limit |
|--------|-------------|-----------|----------------|--------------|
| GitOps current | `<...>` | `<...>` | `<...>` | `<...>` |
| Runtime observed context | `<...>` | `<...>` | `<...>` | `<...>` |

### 5) Decision

- **Decision:** `increase` / `decrease` / `hold`
- **Why (short):** 2-4 bullets based on OOM trend + usage trend + limits.
- **CPU recommendation:** `increase` / `decrease` / `hold`
- **CPU rationale:** 2-3 bullets based on sustained CPU usage trend + request usage trend + throttling trend.
- **CPU confidence:** `high` / `medium` / `low`
- **Queue recommendation (`max_worker_count`):** `increase` / `hold` / `decrease` / `not available`
- **Queue rationale:** 2-4 bullets using **per-queue** consumer signals (and/or a **labeled** aggregate sum if used), current queue size, 3h delta, and ETA.
- **Risk notes:** quota/scheduling, recent prior bump, and confidence.

### 6) Change delivery

- If integration repo editing allowed: files changed (prefer account file under `account_values/<env>/<account>.yaml`).
- If not allowed: proposed YAML snippet/diff only.

### 7) Queue health table (Groundcover RabbitMQ)

| Field | Value |
|------|-------|
| Data source | `Groundcover query_metrics (RabbitMQ metrics)` |
| Environment | `<queue_env>` |
| Account/service scope | `<account_id> / <service>` |
| Consumers (per-queue max / top queues, or small `sum by (queue)` table) | `<values>` |
| Consumers (optional: sum across matching queues — label as aggregate) | `<n or omit>` |
| Current messages (total) | `<n>` |
| Current messages (ready) | `<n or N/A>` |
| Messages 3h ago | `<n>` |
| Delta (last 3h) | `<+/-n>` |
| Predicted drain ETA | `<hours or N/A>` |
| Queue recommendation (`max_worker_count`) | `increase` / `hold` / `decrease` / `not available` |

## MCP call optimization (keep final result quality)

Use this fixed execution pattern to reduce runtime without changing conclusions:

1. **Batch independent calls in parallel** per phase (discovery, OOM trend, resource behavior).
2. **Two-stage querying**:
   - Stage A (lightweight): health check, scope discovery, workload identity.
   - Stage B (heavy): trend and behavior metrics only after scope is confirmed.
3. **Narrow scope early** and reuse it for all calls:
   - `backend`, `env`, `cluster`, `namespace`, `workload`, `container="integration"`.
4. **Prefer aggregate instant queries** for report-ready values:
   - `increase(...[5d|3d|1d])`, `avg_over_time(...)`, `max_over_time(...)`
   - avoid large raw range matrices unless needed for debugging.
5. **Compute trend windows once** (`5d`, `3d`, `1d`) and reuse those results across tables.
6. **Avoid duplicate fallback calls**:
   - consult HSConfiguration mapping only when Groundcover mapping is ambiguous/missing.
7. **Fail fast on MCP down**:
   - follow Prerequisites rule and stop immediately (no partial summaries).
8. **Keep discovery payload small**:
   - use `limit`, precise filters, and avoid broad wildcard scans after identity is established.
9. **Queue analysis optimization**:
   - discover metric availability once (`rabbitmq_queue_*`), then run queue queries in parallel (**per-queue consumer** breakdown + optional labeled `sum`, `messages`, `messages_ready`, plus 3h range).
   - compute `delta_3h` and ETA from one range window; avoid repeated overlapping range calls.
   - keep queue filters service-scoped (`account_id` + `service`) to avoid cross-service overcount.

## Mapping example

Use this as a validation case for mapping behavior:

- Input workload: `hiredscore-hs-export-ats-workday-default`
- Input cluster: `preprod-0001`
- Expected mapping target: `backendId: preprod-us-east-1`, `cluster: preprod-0001`
- Namespace expectation: `integration-hiredscore-preprod`
- If Groundcover cannot resolve this directly, first check backend/instance context, then verify through HSConfiguration (`cell`, `environment`, `region`) and continue analysis.

---

## Troubleshooting

| Symptom | Cause | Action |
|---------|--------|--------|
| MCP tools missing | Groundcover not configured | Point user to Confluence install doc (link in Prerequisites) |
| `query_events` empty | Filters or retention | Rely on `groundcover_container_crash_count` + metrics |
| Queue totals differ from dashboard expectation | Different filters, scope, or datasource | Use Groundcover-only queue formulas in Step 4b with explicit `applicative_environment`, `account_id`, and `service` filters |
| Workload not found with provided environment | Wrong/ambiguous cluster mapping | Enumerate env+cluster combos first, then ask for cluster/cell/environment/region |
| Expected preprod cluster missing in results | Groundcover backend context mismatch | Ask user to confirm the active backend via the default backend rule/skill flow, then rerun analysis |
| Two workloads same name | Different namespaces | Split by namespace or sum only what user requested |
| Suggested file is environment defaults | Wrong target scope for account tuning | Always put account recommendations in `account_values/<env>/<account>.yaml`; if resources are inherited, mention inherited baseline and still suggest an account override there. Use `<env>/values.yaml` only for baseline reference unless user requested global change |
| Wrong branch for integration GitOps repo | Not on `gitops_master` | Guide user to switch; output suggestions only until validated |
| User will not switch branches | Policy / timing | Complete analysis; **no** file writes in the integration repo; paste YAML into output |
| Unsure which folder is the integration repo | Clone name differs | Use **Integration GitOps repo (terminology)**; try **`~/hiredscore/git/`** if not in workspace; use `git remote` + paths; ask user if still ambiguous |
| GitOps repo “not found” | Only searched the open workspace | Also search **`~/hiredscore/git/`** for `integration_chart/` + `account_values/` (see **Step 6a** step 1) before concluding the clone is absent |
| Consumers “too high” vs per-queue cap (e.g. ~20) | **`sum(rabbitmq_queue_consumers{...})` stacked many queues** | **Expected:** sum is **total across queues**. Report **`max by (queue)`** / **`topk`** / **`sum by (queue)`** for per-queue counts; label any **`sum(...)`** scalar as aggregate across queues (see **Delta and ETA calculations**) |
| Consumers unexpectedly high | Account-wide queue selector aggregated multiple services | Re-run consumers query with both `queue=~".*<account_id>.*"` and `queue=~".*<service>.*"`; validate with `sum by (queue)` |

---

## References

- Groundcover MCP tool schemas: `mcps/user-groundcover/tools/*.json` (in Cursor project metadata).
- Internal MCP setup: https://confluence.workday.com/display/HSSUPPORT/Install+MCP+-+HiredScore
