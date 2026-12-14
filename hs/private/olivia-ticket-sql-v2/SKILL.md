---
name: olivia-ticket-sql-v2
description: Reads a Paradox/Olivia support Jira ticket, searches relevant Paradox Confluence spaces (Database Glossary DTT, support/domain troubleshooting, and client spaces) for existing SQL patterns and known gotchas, traces the relevant code path in olivia-core (and olivia frontend when needed) to verify exact tables, guard conditions, feature flags, and enum values, and produces ordered, read-only MySQL queries labeled by target database (applydb vs highio). Use when the user shares a support ticket key or link and asks for SQL, queries, or help investigating a candidate, messaging, scheduling, status, workflow, job, or ATS integration issue in Olivia.
disable-model-invocation: true
---

# Olivia Support Ticket → Investigation SQL (v2 — with Confluence Context)

Turns a support Jira ticket into a **short, scannable investigation plan** and an ordered set of **read-only MySQL 8** queries against the Olivia (`olivia-core`) databases. The skill **only suggests queries** — it never executes them and never connects to a database.

Write for a **support analyst**: clear, plain language, zero clutter. Do the Confluence lookup and deep code research quietly, then surface only what helps them investigate fast.

## Two Databases: `applydb` vs `highio`

Olivia splits tables across **two separate MySQL clusters** (`olivia-core/src/aicore/db_router/aurora_router.py` → `HighIORouter.apply_tables`). **Never JOIN a `highio` table with an `applydb` table in the same query.** Resolve IDs on one DB first, then pass them into the next query.

- **`highio`** (Aurora High-IO cluster) — **only these 18 tables**:
  - Messaging: `ai_messages`, `ai_message_extra_data`, `ai_message_note`, `ai_message_translate`, `ai_message_source_identifiers`, `ai_message_source_identifier_translates`, `ai_message_device_types`, `ai_candidate_message_reactions`, `ai_phone_app_message_logs`
  - Status & workflows: `ai_lead_journey_progresses`, `ai_workflow_instructions`
  - Logs & audit: `ai_audit_crud`, `ai_logging`, `ai_logging_schedule`, `ai_job_actions`, `ai_user_report`, `ai_genai_requests`, `ai_candidate_timezone_detection_histories`
- **`applydb`** (main RDS / read replica) — **every other table** (`ai_companies`, `ai_leads`, `ai_lead_extra_data`, `ai_jobs`, `ai_live_jobs`, `ai_applied_jobs`, `ai_job_locs`, `ai_company_users`, `authtools_user`, `ai_interviews`, `ai_itv`, `ai_itv_detail`, `ai_message_delivery_errors`, `ai_candidate_unsubscribed_preferences`, `ai_ats_integrations`, `ai_external_map_ids`, `ai_external_requests`, `ai_workflows`, `ai_candidate_journeys`, `ai_stage_statuses`, `django_content_type`, etc.).

Every query **must** be labeled **`[applydb]`** or **`[highio]`** in its heading and in a top SQL comment (`-- DB: applydb` or `-- DB: highio`).

## Workflow

```
- [ ] 1. Fetch the ticket
- [ ] 2. Extract known facts & gaps
- [ ] 3. Search Confluence (DTT + matched domain/client spaces) for existing SQL & context
- [ ] 4. Trace olivia-core (silently) to verify tables, guards & enums
- [ ] 5. Build 3–6 ordered, DB-labeled queries
- [ ] 6. Present in the clean analyst format
```

### 1. Fetch the ticket

Use `user-jira-ghe-paradox` → `getTicketDetails` with the ticket key (inspect its schema via `GetDynamicTools` first). Read the summary, description, **all comments**, and attachment names. If given a URL, extract the key.

### 2. Extract known facts & gaps

Pull out only the facts needed to scope the investigation: company, candidate (name/email/phone/id), job/location, recruiter/user, UTC time window (convert from reporter's local time), and the exact symptom/error. Check links in the ticket (`/candidates/<id>`, `/company/<id>`) for direct IDs. Note anything missing.

### 3. Search Confluence for existing queries & context

Before tracing code, run a fast, token-lean Confluence search via `user-jira-ghe-paradox` → `executeApi` (uses the same Atlassian Cloud token against `https://paradoxai.atlassian.net/wiki/`). See [references/confluence-spaces.md](references/confluence-spaces.md) for the space routing table and reusable JS snippets.

1. **One search call:** Query `space = "DTT"` (Database Glossary) first, plus Tier 1 support spaces (`TS`, `VTT`, `Escalation`, `FA`), **1–3 matched Tier 2 domain spaces** for the ticket's symptom, and the **Tier 3 client space** if the ticket names a specific client. Return only compact metadata (`id`, `title`, `space`, `url`, `lastModified`, short `excerpt`).
2. **At most 1–2 page fetches:** Only pull full page content (`/wiki/rest/api/content/<id>?expand=body.storage`, stripped of HTML/XML tags inside the JS sandbox) for the top 1–2 highly relevant pages — e.g., a pre-written `DTT` troubleshooting query, a known false alarm (`FA`), or a client-specific integration doc.
3. **Never trust stale docs blindly:** Treat Confluence as a fast starting point for table clues, known gotchas, and client-specific behavior — always verify every table, column, enum, and `applydb`/`highio` placement in Step 4 against `olivia-core` and [references/schema.md](references/schema.md).
4. **If nothing relevant turns up** (or Confluence is unreachable), move straight to Step 4 without retrying broadly.

### 4. Trace `olivia-core` before writing SQL

Inspect the codebase quietly so the queries target the **actual** tables and failure modes — not guesswork:

1. Grep `olivia-core/src/` using ticket clues (and any table/feature leads from Confluence): error text, status/stage names, feature/setting names, ATS name, API path, Celery task, or `ai_logging` module/action.
   - If the ticket only quotes **UI text**, grep `/Users/assaf.gorovici/paradox/olivia/` first to find the API endpoint, then follow it into `olivia-core/src/`.
2. Read the handler → service/task → models/constants to find:
   - The **exact tables and columns** involved (including feature-specific tables not in [references/schema.md](references/schema.md)).
   - **Guard conditions & feature flags** that can silently block or skip the flow (`ai_companies.*_on`, JSON `settings`, `base_id > 0`, opt-in/status checks).
   - **Exact enum values and JSON keys** (`meta`, `data`, `extra_data`, `settings`).
   - **DB routing** (`applydb` vs `highio`) via `aurora_router.py` and any `.using(...)` calls.
3. Verify every table and column against [references/schema.md](references/schema.md) or `olivia-core/test_rc.sql`. Never invent a column.
4. Use [references/playbooks.md](references/playbooks.md) as a baseline for ID lookups and common tables, then narrow to what Confluence + the code trace showed.

### 5. Query & clarity rules

- **Keep it lean:** output **3–6 high-signal queries** by default (never dump 10+ queries). Offer follow-up queries once the analyst shares results.
- **No information overload:** do **not** dump raw code snippets, full Confluence pages, long enum tables, or exhaustive column lists. Translate what you found into 1-line plain-English explanations (with a brief `file:line` ref or Confluence link if helpful).
- **SELECT only** (read replica). No writes, DDL, or `FOR UPDATE`.
- **Label `[applydb]` or `[highio]`** on every query; never join across DBs. Chain queries clearly (`Uses <LEAD_ID> from Step 1`).
- **Tenant scope:** filter by `company_id` when present; on `highio` tables without it (`ai_messages`, `ai_lead_journey_progresses`), filter by the resolved `lead_id` / `candidate_id_id`.
- **Time & bounds:** UTC `datetime(6)` (note local→UTC conversion in a comment); add `ORDER BY … DESC LIMIT 50` on large tables; avoid `SELECT *` on `ai_leads` and `ai_messages`.
- **Unknowns:** use clear placeholders (`<LEAD_ID>`, `'<EMAIL>'`) instead of guessing. Decode only the enum values relevant to the query inline in SQL comments.

### 6. Output format

Keep the entire response short, structured, and easy to scan:

```markdown
## <KEY>: <short ticket title>

**Known:** Company `<name/id>` · Candidate `<name/email/phone/id>` · Window `<start – end UTC>` *(add Job/Location/User only if relevant)*
**Missing:** <what to ask the reporter if needed, or omit if nothing is missing>
**Confluence context:** <1-line summary + markdown link(s) to relevant DTT/support/client page(s), or omit if none matched>

### Investigation plan
<1–2 sentences summarizing what likely went wrong and the order of checks.>

- **`<table_1>` (`applydb`)** — <plain-English reason why we check this table, e.g. confirms candidate exists and isn't removed or unsubscribed>
- **`<table_2>` (`highio`)** — <plain-English reason, referencing the code condition briefly if useful, e.g. checks whether the SMS was queued or failed>
- **`<table_3>` (`applydb`)** — <plain-English reason>

### Queries

#### Step 1 · [applydb] <short goal>
**Why this table:** <one plain-English line>
```sql
-- DB: applydb (read replica)
SELECT ...
```
**Look for:** <one line on what confirms or rules out the cause>

#### Step 2 · [highio] <short goal>
**Why this table:** <one plain-English line> *(uses `<LEAD_ID>` from Step 1)*
```sql
-- DB: highio (read replica)
SELECT ...
```
**Look for:** <one line on what confirms or rules out the cause>

---
**Next:** Paste back the results (or `<LEAD_ID>` / error codes) and I'll narrow down the root cause or generate targeted follow-up queries.
```

## Additional resources

- Schema reference (DB placement, tables, columns, enums, gotchas): [references/schema.md](references/schema.md)
- Baseline per-issue-type query templates (split by `applydb` and `highio`): [references/playbooks.md](references/playbooks.md)
- Confluence space routing & token-lean `executeApi` search snippets: [references/confluence-spaces.md](references/confluence-spaces.md)
