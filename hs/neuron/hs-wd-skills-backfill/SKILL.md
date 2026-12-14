---
name: hs-wd-skills-backfill
description: >-
  Run and track WD Skills historical enrichment backfills end-to-end. Use when
  explicitly triggered to start a new backfill, check backfill status, or update
  the Confluence runbook. Agent drives the conversation: presents Jenkins URL,
  collects inputs, monitors progress via Groundcover, and updates the runbook.
---

# WD Skills Historical Enrichment Backfill

This skill guides the full lifecycle of a WD Skills historical enrichment
backfill — from kicking off a Jenkins job through monitoring completion and
updating the Confluence runbook. The **agent drives the conversation**: it tells
the operator what to do and collects inputs at each step.

## Prerequisites

| Resource | Value |
|----------|-------|
| Confluence runbook | Page ID `4432967334` — [Runbook of WD Skills Historical Enrichment](https://confluence.workday.com/display/HSDT/Runbook+of+WD+Skills+Historical+Enrichment) |
| Jenkins job | [batch_skills_enrichment_tasks_runner](https://jenkins-ng.cplane.omcomcom.com/view/Brain/job/batch_skills_enrichment_tasks_runner/) |
| Groundcover MCP | Required for monitoring — use `hs-switch-groundcover-backend` skill to set the correct backend |
| Confluence MCP | Required for reading the runbook (use `get_page_content`). **All writes** go through `hs-update-confluence` skill (raw XHTML via REST API) |

### Region / Cell to Groundcover mapping

| Region | Cell | Cluster (gcQL filter) | Groundcover MCP server |
|--------|------|-----------------------|----------------------|
| us-east-1 | 0000 | `services-production-big` | `user-groundcover-mcp-prod-us-east-1` |
| us-east-1 | 0001 | `production-0001` | `user-groundcover-mcp-prod-us-east-1` |
| eu-central-1 | 0000 | `services-production-de` | `user-groundcover-mcp-prod-eu-central-1` |

If separate per-backend MCP servers are configured (e.g.
`user-groundcover-mcp-prod-us-east-1`), call the correct server directly — no
backend switching needed.

The **cluster** value is derived from region + cell and must be used in all gcQL
queries. The agent must confirm this value with the operator before querying.

### Critical rules

1. **Always filter by `initiator:manual`** when querying Groundcover for backfill
   progress. Other initiator values (`recovery`, `integration_long_running_jobs`,
   `ongoing_integration`) are unrelated background traffic and will pollute counts.
2. **One account at a time.** Do not start a new backfill while another is still
   processing — the enrichment queue is shared.
3. **On failure, escalate.** If errors spike or processing stalls, do not attempt
   restarts or debugging. Report the issue to the owning team.
4. **Confirm before every runbook update.** Before writing to Confluence, always
   use `AskQuestion` to show the operator exactly what will be written (field
   values, status change, stats) and get explicit approval. Never update the
   runbook silently.

---

## Phase 1 — Kick off

Present the Jenkins URL to the operator and collect job details.

**Agent action:** Show the Jenkins URL and collect the following data. Use
`AskQuestion` only for fields with predefined options. For free-text fields, ask
the operator directly in chat.

| Field | How to collect |
|-------|---------------|
| Account name | Ask in chat (free text, mandatory) |
| Region | `AskQuestion` dropdown: `us-east-1`, `eu-central-1` |
| Cell ID | `AskQuestion` dropdown: `0000`, `0001` |
| Date range | `AskQuestion` dropdown: `2025-01-01 to 2026-06-01` (current standard), or custom via Other |
| Jenkins build number | Ask in chat (free text, mandatory) |

**Then confirm before writing.** Use `AskQuestion` to show the operator a summary:

> I'm about to create a new row in the runbook:
> - Account: **X**, Region: **Y**, Cell: **Z**, Date range: **A to B**
> - Status: IN PROGRESS, Jenkins build: **#N**
>
> Proceed?

Only after approval:
1. Read the current runbook page via `hs-update-confluence` workflow (fetch raw
   XHTML via REST API to `/tmp/confluence_page.html`)
2. Add a new `<tr>` row to the Execution Matrix table with the collected data,
   status = IN PROGRESS, entities = TBD
3. Push the updated page

### XHTML template for a new row

```xml
<tr>
  <td>PRIORITY</td>
  <td>ACCOUNT</td>
  <td>production</td>
  <td>REGION</td>
  <td>CELL_ID</td>
  <td>DATE_START &ndash; DATE_END</td>
  <td><ac:structured-macro ac:name="status"><ac:parameter ac:name="colour">Blue</ac:parameter><ac:parameter ac:name="title">IN PROGRESS</ac:parameter></ac:structured-macro></td>
  <td>TBD</td>
  <td>&mdash;</td>
  <td>&mdash;</td>
  <td>&mdash;</td>
  <td>&mdash;</td>
  <td>&mdash;</td>
  <td><a href="https://jenkins-ng.cplane.omcomcom.com/view/Brain/job/batch_skills_enrichment_tasks_runner/BUILD_NUM/">#BUILD_NUM</a></td>
</tr>
```

**Priority** = last row's priority + 1 (read from the existing table).

---

## Phase 2 — Collect entities count

The Jenkins job outputs the number of applications (entities) when it finishes.

**Agent action:** Ask the operator for the entities count using `AskQuestion`.

**Then confirm before writing.** Use `AskQuestion`:

> I'm about to update the **ACCOUNT** row — set entities to **1.3M**. Proceed?

Only after approval: Update the row in the runbook, replacing `TBD` with the
count. Use the `hs-update-confluence` workflow (fetch XHTML, StrReplace `>TBD<` →
`>1.3M<` in the account's row context, push).

---

## Phase 3 — Monitor progress

Switch to the correct Groundcover backend (based on region) and poll enrichment
logs.

### gcQL query templates

**Total processed count (since backfill started):**

```
* | filter namespace:enrichment-service-bg cluster:CLUSTER account_id:ACCOUNT initiator:manual "Successfully enriched application document" | stats count() as processed
```

Replace `CLUSTER` with the value from the mapping table (e.g. `services-production-big`).
Use `period` = `P7D` (7 days). This is safe because the `account_id` +
`initiator:manual` filters prevent false data from other accounts or initiators.

**Processing rate (recent window):**

```
* | filter namespace:enrichment-service-bg cluster:CLUSTER account_id:ACCOUNT initiator:manual "Successfully enriched application document" | stats count() as processed
```

Use `period` = `PT15M` (last 15 minutes). Divide by 15 to get rate per minute.

**Error count:**

```
* | filter namespace:enrichment-service-bg cluster:CLUSTER account_id:ACCOUNT initiator:manual "error" | stats count() as errors
```

### On-demand status check

The operator triggers a status check by asking (e.g. "check status", "how is the
backfill going"). **Before querying**, the agent must confirm the query parameters
with the operator using `AskQuestion`:

> I'm about to query Groundcover with these parameters:
> - **Account ID:** paris
> - **Region:** us-east-1
> - **Cluster:** services-production-big
> - **Namespace:** enrichment-service-bg
> - **Initiator filter:** manual
>
> Proceed?

Only after approval, the agent then:

1. Query total processed count and recent rate (last 15 min)
2. Calculate: `progress = processed / total_entities * 100`
3. Calculate ETA: `remaining = total_entities - processed; eta = remaining / rate`
4. Report to the operator: processed, progress %, rate, ETA, error count
5. **Completion signal:** 0 new saves in the last 15-minute window → proceed to
   Phase 4

### Finding start time

Query with a wider window sorted ascending to find the first log entry:

```
* | filter namespace:enrichment-service-bg cluster:CLUSTER account_id:ACCOUNT initiator:manual "Successfully enriched application document" | stats by (round_timestamp) count() as saves | sort by (round_timestamp asc) | limit 5
```

Use `period` = `P7D`.

### Finding end time

Same query but sorted descending — the last `round_timestamp` with saves is the
approximate end time.

---

## Phase 4 — Mark complete

When processing stops (0 new saves in last 15 minutes), calculate final stats:

| Stat | How to compute |
|------|---------------|
| Start (UTC) | First `round_timestamp` with saves (Phase 3 query, asc) |
| End (UTC) | Last `round_timestamp` with saves (Phase 3 query, desc) |
| Duration | End - Start (format: `~Xd Yh` or `~Xh`) |
| Time / 100K | Duration_hours / (entities / 100000), format: `~X.Xh` |
| Error Rate | errors / processed * 100, format: `X.XX%` |

**Then confirm before writing.** Use `AskQuestion` to show all computed stats:

> Backfill for **ACCOUNT** is complete. I'm about to update the runbook:
> - Status: **DONE**
> - Start: **Jun 18 20:44**, End: **Jun 19 19:37**
> - Duration: **~23h**, Time/100K: **~2.3h**
> - Error Rate: **0.24%**
>
> Proceed?

Only after approval, update the runbook row:
1. Fetch raw XHTML via `hs-update-confluence` workflow
2. Replace the status macro from IN PROGRESS to DONE:

```xml
<!-- FROM -->
<ac:structured-macro ac:name="status"><ac:parameter ac:name="colour">Blue</ac:parameter><ac:parameter ac:name="title">IN PROGRESS</ac:parameter></ac:structured-macro>
<!-- TO -->
<ac:structured-macro ac:name="status"><ac:parameter ac:name="colour">Green</ac:parameter><ac:parameter ac:name="title">DONE</ac:parameter></ac:structured-macro>
```

3. Fill in Start, End, Duration, Time/100K, Error Rate (replace `&mdash;` values)
4. Push the update

---

## Confluence update rules

**NEVER use `manage_page` MCP tool with markdown content for this page.** The
status macros contain pipe characters (`|`) that conflict with markdown table
syntax, causing macros to split across table cells and render as raw text.

**ALWAYS use the `hs-update-confluence` skill workflow:**
1. Fetch raw XHTML via REST API (`curl` with `$MCP_CONFLUENCE_TOKEN`)
2. Save to `/tmp/confluence_page.html`
3. Edit with `StrReplace` on the file (preserving all `ac:inline-comment-marker` tags)
4. Push via REST API (`urllib.request` PUT with incremented version number)

See the `hs-update-confluence` skill for the full fetch/edit/push workflow and
code templates.
