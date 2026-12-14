# Jira create (Phase 4)

**Gate:** Phase 3 had **≥ 1 unresolved** and user did not **`skip_jira`** in Step 4a.

**Prerequisite:** Phase 3 report is in the thread. Build ticket list from triage + **Open now** in the report you printed.

## Jira MCP guard (before Step 4a questions)

Run **only when** unresolved ≥ 1 (not in Phase 0).

1. Confirm **`user-jira`** exposes **`jira_create_issue`** and **`jira_update_issue`** (read tool schemas).
2. **Probe** — **`jira_search`** with `jql: project = HSDLV ORDER BY updated DESC`, `limit: 1` (read-only connectivity check).

**If Jira unavailable:** Tell the user Jira create is skipped; continue to **Phase 5** Investigate picker (do not block the run).

**Metadata:** Field IDs and epic verification — [jira-metadata.md](jira-metadata.md) (use **`customfield_10006`** for Epic Link; verify after set).

## Ticket grouping (one create per key — no duplicates in this run)

| `jira_category` | **Jira ticket key** (dedupe) | Summary / description |
|-----------------|------------------------------|------------------------|
| **`oom`** | **`(OOM, account)`** — **one ticket per client account** for all open OOM in the window (preprod + prod, multiple pods → **one** ticket) | Summary: e.g. `OOM — {account}`; description lists each env/pod, links, times |
| **All others** (`rate`, `queue`, `sync`, `client_error`, `other`) | **Same as triage incident key** — one ticket per **(type, account, env)** (or per [triage-and-report.md](triage-and-report.md) key) | One summary per incident; do **not** create 4 tickets for 4 Slack messages of the same sync issue |

**Within this run:** At most **one** `jira_create_issue` per Jira ticket key. Merge multiple open rows into one description (numbered bullets).

**Across runs:** No Jira search for duplicates — user chose always create. Dedupe is **within the run** only.

## AskQuestion flow (Strict Multi-Block Execution)

### Execution Order Rule (Strict Layout Separation)
Phase 3 (Report) and Phase 4a (Jira tool block) must execute back-to-back in the same turn. However, to prevent the Cursor UI from rendering the question widget before the text report is visible, you MUST follow this strict token layout:

1. Write the entire Phase 3 text report from the top header down to the very final character of the "Handoff" section.
2. Print a markdown horizontal rule (`---`) to explicitly terminate the report block.
3. Only AFTER the report layout is completely terminated, output your Phase 4a `AskQuestion` tool call block as the absolute final element of your response.
4. CRITICAL: Do not bundle, nest, or embed the `AskQuestion` structure anywhere inside or ahead of the text report markdown layout. The tool call must mathematically be the final tokens emitted in your response payload.

### Step 4a — Select Tickets (multi)

| Field | Value |
|-------|--------|
| **title** | `psdev-oncall` |
| **prompt** | `Select which Jira tickets to create for unresolved incidents:` |
| **allow_multiple** | `true` |

**Data-dependency gate:** Do not build this list until the Phase 3 report is fully written. Scan the **Open now** section in the report you just printed.

**Dynamic Options Generation:**
Provide one checkbox option per unique **Jira ticket key** found in your printed report (derived using the deduplication rules in [triage-and-report.md](triage-and-report.md)), plus **`skip_jira`**.

Format the option labels clearly so the user sees the category and the specific scope:
- For OOM keys: `[OOM] {account}` (groups all envs for that account into one ticket option)
- For other keys: `[{Jira option label}] {account} — {env}` (e.g., `[Client errors] anglicare — prod`)

**Execution Rule:** Only run `jira_create_issue` for the explicit keys checked by the user. If the user selects `skip_jira`, skip ticket creation entirely.

### Step 4b — Project key (single)

Skip if **`skip_jira` only**.

| id | label |
|----|--------|
| `hsdlv` | HSDLV - Delivery (PS-Dev recommended) |
| `hsspt` | HSSPT - Support |
| `hsdev` | HSDEV - R&D |

### Step 4c — Component (single)

| id | label |
|----|--------|
| `hs_ps` | HS-Professional-Services **(recommended)** |
| `component_skip` | Skip |

If **`component_skip`:** omit component on create — do not pass `components` to **`jira_create_issue`** (no component on ticket).

### Step 4d — Issue type (single)

| id | label |
|----|--------|
| `task` | Task |
| `bug` | Bug **(recommended for production alerts)** |
| `spike` | Spike |
| `story` | Story |

Map to **`jira_create_issue`** `issue_type`: `Task`, `Bug`, `Spike`, `Story`.

### Step 4e — Optional metadata (one AskQuestion block)

Read [jira-metadata.md](jira-metadata.md). **Skip entirely** when **`skip_jira`**.

**One** `AskQuestion` titled `psdev-oncall` with **five questions** in the `questions` array. Sub-question ids: `assignee`, `story_points`, `scrum_team`, `sprint`, `epic`. Options and resolve logic defined in [jira-metadata.md](jira-metadata.md) — do not duplicate here.

**Do not** use five separate `AskQuestion` tool calls. **Do not** merge all options into one sub-question. User may Skip any field — tickets are still created.

## Create tickets

For each **Jira ticket key** explicitly selected by the user in 4a:

```text
jira_create_issue(project_key, summary, issue_type, description, components?)
```

- **project_key** — from 4b (`HSDLV`, `HSSPT`, `HSDEV` per id map or user value)
- **components** — `HS-Professional-Services` when 4c = `hs_ps`; omit when 4c = `component_skip`
- **summary** / **description** — from alert `attachments` + Open now context; include Slack permalink(s), account, env, Alertmanager/Groundcover links
- **No preview** — create immediately after 4e (or after 4d when 4e selections are empty)

**On partial failure:** Print created keys as links; note failures; still continue to Phase 5.

**Links:** `[HSDLV-123](https://jira2.workday.com/browse/HSDLV-123)` (replace prefix with actual project key).

## Step 4f — Apply metadata

After all successful **`jira_create_issue`** calls, apply 4e selections per [jira-metadata.md](jira-metadata.md):

- Apply 4e sub-question answers (`assignee`, `story_points`, `scrum_team`, `sprint`, `epic`; Skip = do not set).
- Use **`jira_update_issue`** per [jira-metadata.md](jira-metadata.md) (`customfield_10006` for epic).
- **Epic:** set Epic Link, then **read back** `customfield_10006` before listing epic under **`Metadata applied:`** — never trust `jira_link_to_epic` alone.

## After create

Print **`## Jira tickets created`** with one bullet per key (link + short summary), plus **`Metadata applied:`** / **`Metadata skipped:`** lines per [jira-metadata.md](jira-metadata.md).

Then **Phase 5** Investigate `AskQuestion` in the **same** continuation (include created Jira keys in option labels when relevant).
