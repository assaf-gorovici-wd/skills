---
name: psdev-oncall-tracker
description: "Scan Groundcover logs for integration task errors (hs_export, squid, hs_workflows, ats_actions) over the last 24h across preprod and production in US and EU, group by client/account, classify severity, categorize issue types, and produce a tracked issue table with per-row Jira create links or buttons. Use when starting an oncall shift, reviewing integration health, or generating a shift handoff report."
---

# PS Dev Oncall Tracker

Proactive shift-level scanner: queries Groundcover for integration task failures, groups them by client, classifies severity, and outputs a tracked issue table the oncaller can use for triage. Jira tickets are created **only when the user chooses** a row (canvas button or explicit request).

## AskQuestion (always use for structured user choices)

Use the **`AskQuestion`** tool for **all** structured decisions. Do not use plain-chat choice lists when `AskQuestion` is available.

## Phase 1 — Setup

### 1. Verify MCP connections

| MCP | Required | If missing |
|-----|----------|------------|
| **Groundcover** (`user-groundcover`) | Yes | Stop — skill needs Groundcover for log queries. |
| **Jira** (`user-jira`) | Recommended | Warn: cannot match existing tickets or create on demand; canvas shows create buttons only. |

### 2. Resolve scan scope and time window

Read [references/environments.md](references/environments.md).

**Default:** scan all four backends — `prod-us-east-1`, `preprod-us-east-1`, `prod-eu-central-1`, `preprod-eu-central-1` (production + preprod, US + EU). Do **not** ask the user to pick a single env/region unless they want a narrower scope.

Use **AskQuestion** only for:

| Parameter | Options |
|-----------|---------|
| **Scope** | `All backends (default)` · `Production only` · `Preprod only` · `US only` · `EU only` · `Single backend` |
| **Time window** | `Last 24h` (default) · `Last 12h` · `Last 6h` · `Custom` |

If **Single backend**, ask which `X-Backend-Id` (the four IDs above). Derive `period` from the time window (e.g. `PT24H`).

### 3. Multi-backend Groundcover passes

For **each** backend in the resolved scope list:

1. Switch Groundcover to that `X-Backend-Id` per [references/environments.md](references/environments.md) § Backend switching, verify, then run Phase 2 below for that pass.
2. Tag every issue with `backend`, `env` (`production` \| `preprod`), and `region` (`us` \| `eu`) per [references/environments.md](references/environments.md).
3. Append issues to a single combined list (do not merge rows across backends).

Run **release-groundcover-backend.sh** only after **all** backends in scope are scanned.

## Phase 2 — Data Collection (per backend)

Read [references/queries.md](references/queries.md) for the exact gcQL queries. For each backend pass, execute them **in order**.

### Step 1: Error overview across all integration services

Query error logs across the four integration services to get a high-level picture:

- `hs_export` workers
- `squid` workers
- `hs_workflows` workers
- `ats_actions` workers

Use the error-ratio-by-workload query from `references/queries.md` §1 to identify which workloads have elevated error rates.

### Step 2: Error breakdown by account

For each workload with errors, drill into error logs grouped by `account_id` (or nearest equivalent field: `hs_account_id`, `account`). Use the per-account error query from `references/queries.md` §2.

### Step 3: Error categorization

For each account with errors, pull the **top error messages/exception types**. Use the error-classification query from `references/queries.md` §3. Capture:

- Exception class / error type
- Representative error message (truncated to ~200 chars)
- Count of occurrences
- First and last occurrence timestamps

### Step 4: Sporadic vs persistent detection

For each account+error combination, determine if the issue is **sporadic** or **persistent**:

Read [references/classification.md](references/classification.md) for the full classification logic. The key signals:

| Signal | Sporadic | Persistent |
|--------|----------|------------|
| Occurrence count vs total tasks | < 5% error rate | >= 5% error rate |
| Time span | Clustered in < 30 min window | Spread across > 2h or recurring |
| Unique task IDs affected | 1–2 | 3+ |
| Pattern | Single burst, then healthy | Repeated failures across time |

### Step 5: Check related K8s events (optional)

If persistent errors are found, check for OOMKills, pod restarts, or crash loops using `query_events` scoped to the affected namespace/workload. This helps determine if the root cause is infrastructure vs application.

## Phase 3 — Classification

Read [references/classification.md](references/classification.md) for the full classification rules.

### Severity assignment

| Severity | Criteria |
|----------|----------|
| **Critical** | >= 50% error rate for a client across any service; or total task failures > 100 in window; or all tasks for a client failing |
| **High** | 20–49% error rate; or persistent failures across multiple entity types; or 50–100 failures in window |
| **Medium** | 5–19% error rate; or persistent failures on a single entity type; or 10–50 failures |
| **Low** | < 5% error rate; or sporadic/isolated failures; or < 10 failures |

When multiple rows match, assign the **worst matching severity** (see [references/classification.md](references/classification.md)).

### Issue categories

| Category | Description |
|----------|-------------|
| **Connector Error** | Source system API failures (timeouts, auth errors, HTTP 4xx/5xx from Workday/SF/etc.) |
| **Adaptation Error** | Squid parsing/normalization failures (missing fields, schema mismatch, config issues) |
| **Workflow Error** | hs_workflows processing failures (business logic, state machine, downstream service errors) |
| **Infrastructure** | OOMKills, pod crashes, Redis/RabbitMQ/MongoDB connectivity, resource exhaustion |
| **Data Quality** | Malformed payloads, unexpected null fields, encoding issues from source |
| **Rate Limit** | API throttling from source systems |
| **Configuration** | Missing or invalid adaptation config, account settings, feature flags |
| **Unknown** | Cannot categorize from available logs |

### Worth investigating?

Apply this decision tree (see [references/classification.md](references/classification.md)):

1. **Critical or High severity** → Flag for immediate action (user may still skip Jira).
2. **Medium severity + persistent** → Strong candidate for a tracking ticket if the user agrees.
3. **Medium severity + sporadic** → Monitor.
4. **Low severity** → Usually awareness only.

**Investigate?** column guides priority; it does **not** auto-create Jira tickets.

## Phase 3b — Jira dedup (before canvas)

Read [references/jira-tickets.md](references/jira-tickets.md).

For each classified issue:

1. Compute the **fingerprint**.
2. If Jira MCP is available, search `HSDLV` tickets with that fingerprint in the description (`searchJiraTickets`).
3. When a match exists, record `jiraKey` and `jiraStatus` (status name from search results, e.g. `Open`, `In Progress`); otherwise both `null`.

**Never** call `createNewJiraTicket` during the scan.

## Phase 4 — Output

### Canvas report

Present the results in a **Cursor Canvas** named `psdev-oncall-tracker.canvas.tsx` (same basename as this skill). The canvas must include:

1. **Summary stats** — total issues found, breakdown by severity (Critical/High/Medium/Low), accounts affected
2. **Issue tracker table** — the main deliverable, with columns:

| Column | Content |
|--------|---------|
| # | Row number |
| Account | Client/account name |
| Env | `production` or `preprod` |
| Region | `us` or `eu` (from Groundcover backend) |
| Service | Which worker (hs_export / squid / hs_workflows / ats_actions) |
| Category | Issue category from the classification above |
| Severity | Critical / High / Medium / Low |
| Error Summary | Truncated error message or exception type |
| Count | Number of occurrences in the window |
| Persistent? | Yes / No |
| Investigate? | Yes / Monitor / No — based on the decision tree |
| **Jira** | If `jiraKey` set: link + `jiraStatus` (e.g. `HSDLV-55711` · Open). Else: **Create ticket** button (see [references/jira-tickets.md](references/jira-tickets.md)) |

3. **Issue tracker filters** — independent pill groups; combine with **AND** (a row must match every active non-All filter):

| Group | Pills | Field |
|-------|-------|-------|
| **Severity** | `All` · `Critical` · `High` · `Medium` · `Low` | `severity` |
| **Environment** | `All` · `production` · `preprod` | `env` |
| **Region** | `All` · `us` · `eu` | `region` |
| **Jira ticket** | `All` · `Open ticket` · `No ticket` | `jiraKey` — `Open ticket` = row has matched open HSDLV key; `No ticket` = `jiraKey` is null (shows **Create ticket**) |

Show a short caption under the pills with the filtered row count (e.g. `12 of 24 issues`). Summary stats at the top stay **unfiltered** (full scan totals).

4. **Timestamp** — when the scan was performed, time window, and **list of backends scanned**

**Do not** add a separate **Jira-Ready Summaries** section.

#### Canvas Jira button behavior

Read [references/jira-tickets.md](references/jira-tickets.md) for the full canvas ↔ agent flow.

- Each issue row includes `fingerprint`, optional `jiraKey`, and optional `jiraStatus` (when dedup or create finds a ticket).
- **Create ticket** → popup with **Copy to clipboard** for agent instructions (no auto-prompt; see [references/jira-tickets.md](references/jira-tickets.md)).
- When the user pastes the phrase (or `lastPromptedFingerprint` is set in `.canvas.data.json`), create **one** ticket per [references/jira-tickets.md](references/jira-tickets.md): readable investigation **description** (no “user confirmed”, no epic/sprint/team in the body); set epic, sprint, and scrum team via **`setJiraTicketField`** and **verify epic** before reporting success; board **15094**; set `jiraKey` and `jiraStatus` on the canvas row **only after epic verification passes**.

### Handoff notes

At the bottom of the canvas, include:
- Total accounts scanned (from error logs — not all accounts, only those with activity)
- Accounts with zero errors (healthy)
- Any infrastructure events (OOMs, restarts) observed
- Recommended focus areas for the shift
- Per-backend summary (issue count per `prod-us-east-1` / `preprod-us-east-1` / `prod-eu-central-1` / `preprod-eu-central-1` scanned)
- Count of rows that already have an open HSDLV ticket vs rows still showing **Create ticket**
