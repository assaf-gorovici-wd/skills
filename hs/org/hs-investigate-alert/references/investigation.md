# Investigation steps

## Step 1: Gather context

Get a lead on the issue. Ask the user for one or more of:

- **Slack message link** of the critical alert (recommended)
- **Jira ticket ID** of the incident (recommended)
- Any other lead (URL, error message, service name, etc.)

Read all provided material using the appropriate MCPs (Slack, Jira, Confluence). A Slack alert or Jira ticket typically contains enough context (service, cluster, namespace, time, region) to derive all scope variables below — if so, extract them and move on without asking the user anything else.

### 1b. Resolve scope variables

Extract (or ask for) the following before proceeding. **Only use `AskQuestion`** for variables you could not derive from the alert/ticket:

- **Time range** — extract from the alert timestamp or Jira timeline. If unavailable, ask via `AskQuestion`: **Last hour** (`PT1H`) / **Last 3 hours** (`PT3H`) / **Custom range** (user supplies start/end). Do not guess or default silently. **Timezone:** if the user gives local times without TZ, state your assumption (e.g. UTC vs `Ireland/Dublin` vs `Israel/Tel Aviv`) and re-query if they correct it.
- **Groundcover backend / region** (`X-Backend-Id`) — derive from the alert's environment/region. If ambiguous, ask: `prod-us-east-1`, `preprod-us-east-1`, `prod-eu-central-1`, `preprod-eu-central-1`, or `None of these / I will provide manually`.
- **Cluster**, **namespace**, and **workload** — derive from the alert context. If the same workload name appears in multiple namespaces (e.g. primary vs `-bg`), use `AskQuestion` to pick one. Do not mix series unless the user asks.
- **Account / task name** (if applicable)

Lock all variables before moving on. These are used throughout the investigation steps.

## Step 2: Initial repository scope

Add repositories you can already identify from **Step 1** — do **not** wait until you have the “final” root-cause repo.

**What to include in this first pass**

- The **owning service repo** when you can map it from the service name, namespace, workload, or explicit repo name in the alert.
- If the incident involves a **service, ArgoCD Workflow, or ArgoCD Application**, add **`gitops`**.
- If the incident involves an **ArgoCD Workflow**, add **`ops_workflows`**.
- If the incident involves **DB, RabbitMQ, or other infrastructure resources**, add **`terragrunt`**.

**You will add more repositories later.** As the investigation proceeds, other points will often point at **additional** repos. Each time you discover a repo you need, follow the same procedure: **[adding-repos.md](adding-repos.md)**. Treat Step 2 as the **first** application of that procedure, not the only one.

**Code inspection:** Do **not** read or analyze a repository’s source/config files until that repo has been added via **[adding-repos.md](adding-repos.md)** and appears in the workspace — see the **“Do not inspect code until the repo is in the workspace”** rule there.

## Step 3: Investigate the alert

### 3a. Assess alert status

Before diving in, check the alert's current state. If the alert message says **"Resolved"**, do **not** assume the underlying issue is gone. A resolved-then-re-fired pattern is a strong signal of a **flaky alert** — one that clears temporarily (e.g., a brief metric recovery, a pod restart, a transient timeout) and then triggers again.

To assess whether a resolved alert is truly resolved or flaky:

1. **Check the channel history** — search the same Slack channel for the alert name or fingerprint over the past hours. Multiple fire → resolve cycles indicate flakiness.
2. **Re-run the alert query** — use the **Groundcover MCP** (`query_metrics`) to evaluate the metric right now. If the metric is still borderline or oscillating near the threshold, the alert is likely flaky and the issue persists.

Only treat an alert as genuinely resolved if it has stayed resolved for a sustained period (no re-fires) **and** the underlying metric is clearly healthy.

### 3b. Check for known alert playbooks

Before running the general investigation, check if the alert matches a known pattern below. If it does, follow that playbook **instead of** steps 3d–3l — it already contains the tailored gather/diagnose/act flow.

| Alert pattern | Playbook |
|---|---|
| "Application {name} has degraded" (ArgoCD) | [alerts/argocd-degraded.md](alerts/argocd-degraded.md) |

After completing a known-alert playbook, you may skip directly to Phase 3 (output) if you have found the root cause.

### 3c. Follow remediation or investigate

**If no known playbook matched but the alert itself contains remediation instructions**, follow them.

**Otherwise**, follow this general investigation flow:

### 3d. Context from Slack

Read the alert message and preceding messages in the channel — the alert may be related to an ongoing discussion or earlier alerts.

Check related Slack channels for additional context:

For Data related issues:
- `platform_data_warning_alerts`
In General:
- `ask-platform-data`
- `hiredscore-platform`
- `ask-platform-cloud`
- `ask-platform-applicative`
- `dev`

Look for related messages, similar reports, or ongoing discussions about the issue.

### 3e. Run the alert query

If the alert message contains a metric query or panel link, run the query using the **Groundcover MCP** (`query_metrics`) to understand the metric behavior around the alert time. When did it start? When did metric start to raise? Was the issue been bubbling for a while, just not alerting? Note the name of the metric to understand if the alert makes sense to you.

### 3f. Check recent commits across workspace repositories

Review recent commits in **every investigation-relevant repository** already in the workspace (skip unrelated repos like `hs-ai-knowledge`). **Do not** run `git show` / read diffs in a repo that is not in the workspace — add it via **[adding-repos.md](adding-repos.md)** first. Use the alert-query timing from 3e to set the window — start from shortly before the metric began degrading:

```bash
git log --oneline --since="{start_time}" --until="{end_time}"
```

For each commit in that window:

1. **Read the diff** — `git show {sha} --stat` first for an overview, then `git show {sha}` for the full diff if it looks relevant.
2. **Assess relevance** — does the change touch code paths, configs, or queries related to the alert? Pay attention to:
   - Application logic in the affected service
   - Infrastructure or deployment changes (Helm values, Dockerfiles)
   - Dependency bumps in `pyproject.toml`, `requirements.txt`, or lock files
3. **Check the author** — use `git log --format='%an <%ae>' -1 {sha}` or `git blame` on the relevant lines. If the author matches someone mentioned in Slack context from 3d (e.g. they reported an issue, discussed a deploy, or were on-call), that strengthens the correlation.

### 3g. Follow dependency changes (REQUIRED)

This step is **mandatory** whenever a commit in the alert window modifies `pyproject.toml`, `requirements.txt`, or any lock file. **Do not skip it.**

For **every** internal package whose version changed:

1. **Find & add the package repository** via **[adding-repos.md](adding-repos.md)**.
2. **Identify the old and new versions** from the diff.
3. **Read the CHANGELOG** (or release notes) in the package repo between the old and new versions. Look explicitly for:
   - **Breaking changes** (`### Breaks`, `BREAKING CHANGE`, major version bumps)
   - Metric, logging, or reporting changes
   - API or behavioral changes that could affect the alerting service
4. **Inspect the commits** between versions:

```bash
git log --oneline {old_version_tag}..{new_version_tag}
```

5. **For major version bumps** (e.g. 7.x → 9.x), read every breaking-change entry between the old and new major versions. A major version bump crossing multiple majors may contain **multiple** breaking changes — check each intermediate major.
6. **If you find a relevant change** (e.g. a metric unit change, a renamed field, a behavioral shift), trace the specific commit and diff to confirm it explains the alert. This is often the root cause.

### 3h. Follow stack traces across repositories (REQUIRED)

This step is **mandatory** whenever a stack trace or traceback references code from a **different repository** than the alerting service (if it looks relevant for the error). **Do not skip it.**

When an error log or traceback includes frames from an internal package or another service:

1. **Identify the external module** from the stack trace (e.g. `hs_gimme.db_facade.mongo_utils` → top-level module `hs_gimme`).
2. **Find the package name and version in the alerting service's dependencies** — search `pyproject.toml`, `requirements.txt`, `inner_requirements.txt`, or lock files for the module name. This gives you the exact repo name and pinned version.
3. **Find & add the package repository** via **[adding-repos.md](adding-repos.md)**, using the package name from above.
4. **Navigate to the exact code** referenced in the stack trace at that version — read the file and line number to understand the failure.
5. **Check recent commits** in the external repo around the alert window, just as you would for the alerting service in 3f.
6. **Cross-reference with dependency changes** — if the external package was also bumped (3g), the root cause may be in the new version's code that the stack trace points to.

The goal is the same as 3g: trace the failure to its origin, even when that origin lives in a different repository.

### 3i. Groundcover deep analysis

Use **multiple Groundcover surfaces** before concluding. Do **not** end with "the user should run more Groundcover queries" as a fix — **you** run the extra queries here (narrow time to a failure spike, reduce `limit` to get parseable JSON, try both `integration-…` and `integration-…-bg` namespaces when relevant).

**Region switching:** If the alert region differs from the default Groundcover backend, follow the [Switching Groundcover to a different region](setup.md#switching-groundcover-to-a-different-region) instructions in setup.

- **Logs:** Use `query_logs` with namespace + workload + cluster; try `containers: [integration]` for app signal; avoid sidecar-only errors unless they explain the failure. If `envs: [production]` returns nothing, retry without it (Groundcover may label `env` as `legacy` while JSON logs use `environment: production`).
- **Traces:** For outbound HTTP/DB/redis, use `query_traces` with `protocols`, `statusCodes`, workload/namespace — 404/5xx/timeouts often explain "success rate" drops without a full Python traceback.
- **Metrics:** Query symptom metrics vs alert group / task if available (`query_metrics`).
- **Events:** Check for OOM/crash/infra events (`query_events`) when relevant.
- **Adjacent correlation:** For a `Task Failed` timestamp or error spike, query a tight window (±2 min) and same `task_id` / `hs_correlation_id` / `parent_task_id` for `http.request` / `http.response` lines (Formation middleware often logs `http.response.status__numeric`).
- **Exceptions:** Quote the root exception (last meaningful traceback lines). If `metadata.truncated_content` / large `original_length` appears, the log was truncated — rely on traces + `http.response` lines.
- **Timeline:** Build a short timeline (baseline → spike → recovery). Extract the dominant error class, compute total failures where possible, and capture one or two task IDs for follow-up.

### 3j. Cross-reference commits with logs

Correlate commit timestamps with errors found in Step 3i. If errors or metric shifts started appearing right after a deploy that included a specific commit, that is a strong signal.

Summarize which commits (if any) are likely contributors and carry that context into the remaining investigation steps.

### 3k. K8S health

If the alert mentions ArgoCD Application health or Argo Workflow issues, use the **Groundcover MCP** to check:

- Pod health and status
- Replica count
- Secrets and configuration
- Recent restarts or OOMKills

You may use the GroundCover MCP in general to check K8S related information on the issue.

### 3l. Related metrics

Use the **Groundcover MCP** (`query_metrics`) to check related metrics:

- Database metrics (connections, query latency, errors)
- HTTP service success/error rates
- RabbitMQ metrics (queue depth, consumer count, publish/consume rates)
- Any other relevant dashboards for the affected service

### 3m. Sentry MCP (when logs reference Sentry)

If logs include `sentry`, `sentry_id`, or Sentry URLs:

1. Check if **Sentry MCP** tools are available in the session.
2. Search for the Sentry event by ID or by the error class/message from the logs.
3. Read the full exception with stack trace — Sentry often has the un-truncated version that Groundcover logs may have clipped.
4. Check the Sentry issue's **first seen** / **last seen** dates and frequency graph — a spike correlating with the alert window strengthens the signal.

**Note:** `sentry_id` values from logs may not resolve via `get_sentry_resource`; prefer search tools when direct lookup fails.

If Sentry MCP is not available, note it in the report and rely on Groundcover data.

### 3n. Cross-repo code correlation

**Always identify cross-repo dependencies** — the failing service may import `hs_*` packages at runtime that live in separate repos. Not having the service repo in the open workspace is **not** a reason to skip file-level analysis **after** you add it. If mapping below points at a repo that is not in the workspace yet, **add it** via **[adding-repos.md](adding-repos.md)** first; **do not** read source files or run `git blame` / file-scoped `git log` there until then (see **“Do not inspect code until the repo is in the workspace”** in that doc).

Map stack-trace paths or `hs_*` imports to `~/hiredscore/git/<repo-folder>` using this table:

| Stack / import pattern | Likely repo folder | How to confirm |
|---|---|---|
| `/home/<segment>/…` (e.g. `/home/integration/`) | `~/hiredscore/git/<segment>` (e.g. `integration`) | `ls ~/hiredscore/git/<segment>` |
| `hs_<name>` module (e.g. `hs_gimme.db_facade`) | `~/hiredscore/git/<name>` (e.g. `gimme`) | `ls ~/hiredscore/git/<name>` or search `pyproject.toml` for package name |
| `from <package>` where package not in venv | Check `pyproject.toml` or `inner_requirements.txt` → repo name | `ls ~/hiredscore/git/` |

Then (only for repos **already** in the workspace per **adding-repos.md**):

1. **Verify** mapping with `ls ~/hiredscore/git/` when ambiguous — discovery only; if the repo is missing from the workspace, run **adding-repos.md** before any file reads.
2. **Read** the file at the stack-trace path inside that workspace repo (paths often look like `~/hiredscore/git/<name>/…`).
3. **`git blame`** / **`git log`** on hot lines when it helps with ownership and recency.
4. Apply the same analysis as other workspace repos: recent commits, dependency changes, code snippets in the report.

**Output requirement:** list which repositories you analyzed and how they depend (e.g. "`integration` imports `ApplicationIntegration` from `gimme` at runtime via the published `hs_gimme` package").

## Operational learnings (apply when relevant)

- **Sentry `sentry_id` in logs** may not resolve via direct resource lookup; use search tools.
- **GCQL** may return empty for valid-looking queries; **structured `query_logs`** with namespace/workload/cluster often works better.
- **Groundcover `env` label** vs **`environment` in JSON** can differ (e.g. `legacy` vs `production`) — adjust filters accordingly.
- When the investigation gets stuck, **narrow the time window** to the failure spike and reduce `limit` for parseable results.
- Try both `integration-…` and `integration-…-bg` namespaces when relevant.
