---
name: connect-team-sprint-planning
description: >-
  End-to-end sprint planning for the HS Core Connect Jira team: reads a local
  team config, calculates capacity from days-off input, fetches and
  quick-grooms the backlog, guides interactive ticket selection with a live
  capacity counter, creates the sprint in Jira, clones standing placeholder
  tickets, and moves everything in. Use when the user invokes
  /connect-team-sprint-planning, says "plan sprint", "sprint planning", "plan
  the next sprint", "prepare sprint", "create sprint for", or "fill the sprint".
---

# connect-team-sprint-planning

Guides the complete sprint planning ritual for **HS Core Connect**:
capacity → backlog → grooming → selection → create sprint → summary.

Scope: **HS Core Connect** only. Opt in via `connect-team` in `~/.config/hs-ai-knowledge/hs_skill_scopes`.

The skill is driven by a **`team.yaml`** config file in the same directory.
Edit that file to add/remove members or change capacity defaults.
Days off for the sprint are entered interactively each time you run the skill — no file editing needed before planning.

---

## Required MCPs

| MCP | Used for |
|-----|----------|
| `user-jira` (`executeApi`) | All Jira calls: backlog search, sprint creation, issue move, ticket clone. `executeApi` runs JavaScript **server-side in the MCP sandbox** — no local JS runtime required on your machine. No native sprint-create/search tools exist in the MCP; `executeApi` against the Agile API is the supported path. |

---

## Before you start

Locate the skill directory and `team.yaml`:

```bash
SKILL_DIR="$(find ~/.cursor/skills/connect-team/connect-team-sprint-planning 2>/dev/null -maxdepth 0 -type d | head -1)"
# Fallback: hs-ai-knowledge source
SKILL_DIR="${SKILL_DIR:-$(ls -d ~/hiredscore/git/hs-ai-knowledge/skills/connect-team/connect-team-sprint-planning 2>/dev/null)}"
TEAM_YAML="$SKILL_DIR/team.yaml"
```

Read `team.yaml` with the Read tool. All seven steps reference this config.

---

## Step 1 — Load config + sprint window

1. Read `team.yaml`. Extract:
   - `team.name`, `team.group_name`, `team.jira_project`, `team.board_id`
   - `team.sprint_duration_weeks`, `team.workday_hours`, `team.daily_hours_fraction`
   - `team.members[]` (name + jira_username + optional additional_factor)

2. If `board_id` is `null`, discover it:

   ```javascript
   // executeApi
   const res = await jira("/board?name=HS+-+Core+-+Connect&type=scrum")
   const data = await res.json()
   return data.values?.[0]?.id ?? null
   ```

   Save the resolved `board_id` back into `team.yaml` using StrReplace so
   future runs skip this step.

3. **Auto-suggest the sprint name** by reading the current active sprint:

   ```javascript
   // executeApi — find the latest sprint for this board to derive the next name
   const searchRes = await jira(
     `/search?jql=project=HSDEV AND "Scrum Team"="HS - Core - Connect" AND sprint in openSprints()&maxResults=1&fields=customfield_10005`
   )
   const data = await searchRes.json()
   const sprintRaw = data.issues?.[0]?.fields?.customfield_10005?.[0] ?? ""
   // sprintRaw looks like: "...name=Core - Connect/26/Jun/1,startDate=..."
   const nameMatch = sprintRaw.match(/name=([^,\]]+)/)
   return nameMatch?.[1]?.trim() ?? null
   ```

   Parse the current sprint name using the convention:
   `{group_name}/{YY}/{MMM of start date}/{index}` (e.g. `Core - Connect/26/Jun/1`)

   **Sprint naming convention** (from `team.yaml` comments):
   - Format: `{group_name}/{YY}/{MMM of start date}/{index}`
   - `YY` = 2-digit year of the sprint start date
   - `MMM` = 3-letter month abbreviation of the **start date** (Jan, Feb, …, Dec)
   - `index` = 1-based counter that **resets to 1 when the start month changes**

   **Auto-derive the next sprint name** from the current one:
   - Parse `YY`, `MMM`, `index` from the current sprint name
   - Proposed start date = day after current sprint end + 1 day
   - If proposed start month == current sprint start month → increment index
   - If proposed start month differs → reset index to 1, update MMM (and YY if year rolls)
   - Proposed end date = start + `sprint_duration_weeks × 7` days

   **Example derivation:**
   | Current sprint | Proposed start | Next sprint name |
   |---|---|---|
   | `Core - Connect/26/Jun/1` (ends Jun 22) | Jun 23 | `Core - Connect/26/Jun/2` |
   | `Core - Connect/26/Jun/2` (ends Jul 6) | Jul 7 | `Core - Connect/26/Jul/1` |
   | `Core - Connect/26/Dec/2` (ends Jan 5) | Jan 6 | `Core - Connect/27/Jan/1` |

4. Ask the user to confirm or override the sprint details:
   > "Proposed next sprint: **{suggested_name}** ({start_date} → {end_date}). Confirm or provide different dates/name?"
   - Start date (ISO: `YYYY-MM-DD`)
   - End date — default = start + `sprint_duration_weeks × 7` days

---

## Step 2 — Capacity calculation

1. Count **business days** in the sprint window (Mon–Fri).

2. **Ask the user for days off per member** — do not read from a file:

   > "How many business days off does each member have during this sprint?
   > (PTO, holidays, sick leave — enter 0 if none)
   >
   > | Member | Days off |
   > |--------|----------|
   > | Ahmad  | ___      |
   > | Yotam  | ___      |
   > | Itamar | ___      |
   > | Tal    | ___      |"

   Wait for the user's reply before continuing. Accept a single number per member or a table response.

3. For each member compute:
   ```
   available_days    = business_days - days_off_entered
   additional_factor = member.additional_factor ?? 1.0
   capacity_hours    = available_days
                       × team.daily_hours_fraction
                       × team.workday_hours
                       × additional_factor
   ```
   Example with defaults (daily_hours_fraction=0.72, workday_hours=8):
   - Full member (factor 1.0): 10 × 0.72 × 8 × 1.0 = **57.6 h**
   - Part-time (factor 0.56):  10 × 0.72 × 8 × 0.56 = **32.3 h**

4. Display the calculated capacity table:

   > "Team capacity for **{sprint_name}** ({start} → {end}):
   >
   > | Member | Avail days | h/day | Factor | **Capacity** |
   > |--------|-----------|-------|--------|-------------|
   > | Ahmad  | 10        | 5.76  | 1.00   | **57.6 h**  |
   > | Yotam  | 10        | 5.76  | 1.00   | **57.6 h**  |
   > | Itamar | 10        | 5.76  | 1.00   | **57.6 h**  |
   > | Tal    | 10        | 5.76  | 0.56   | **32.3 h**  |
   > | **Total** |        |       |        | **205.1 h** |
   >
   > Looks right? Or adjust any value before we proceed to the backlog?"

   Apply any corrections and recalculate before continuing.

5. Record `total_capacity_hours` for the counter in Step 5.

---

## Step 3 — Fetch prioritised backlog

One Jira call — never call per-ticket:

```javascript
// executeApi
const project = "HSDEV"
const res = await jira(
  `/search?jql=project=${project} AND "Scrum Team"="HS - Core - Connect" AND sprint is EMPTY AND status not in (Done,Closed,Resolved) ORDER BY priority ASC, updated DESC&maxResults=60&fields=summary,description,issuetype,priority,assignee,customfield_10016,labels,components,timeoriginalestimate`
)
const data = await res.json()
return data.issues.map(i => ({
  key: i.key,
  summary: i.fields.summary,
  type: i.fields.issuetype?.name,
  priority: i.fields.priority?.name,
  estimate_seconds: i.fields.timeoriginalestimate,
  description: (i.fields.description || "").slice(0, 600),
  assignee: i.fields.assignee?.displayName ?? null
}))
```

`timeoriginalestimate` is in seconds. Convert: `hours = estimate_seconds / 3600`.
If `null`, display as `?h`.

---

## Step 4 — Quick grooming scan

For each ticket from Step 3, fast-check three signals:

| Signal | Pass condition |
|--------|---------------|
| **Description present** | `description` non-empty and > 100 chars |
| **Acceptance Criteria** | Description contains `- [ ]` OR `Acceptance Criteria` (case-insensitive) |
| **Not oversized** | `estimate_seconds` ≤ 57600 (16 h) OR estimate is null |

Assign a readiness badge:
- `✅ ready` — all three pass
- `⚠️ needs work` — description missing ACs or is short
- `🔴 blocked` — description absent (< 100 chars or empty)

Do **not** block ticket selection based on the badge — surface it as info only.

---

## Step 5 — Interactive ticket selection

Present the ranked backlog table:

```
Backlog — select tickets by number (or type ticket keys directly)
Sprint capacity: 0 h / {total_capacity_hours} h used

 #   Key          Type   Pri    Est    Status       Summary
 1   HSDEV-1234   Story  High   8h    ✅ ready      Improve candidate card loading
 2   HSDEV-1235   Bug    High   4h    ✅ ready      Fix null pointer in scoring
 3   HSDEV-1236   Story  Med   16h    ⚠️ needs work  Refactor notification engine
 4   HSDEV-1237   Task   Med    ?h    🔴 blocked    Update dependencies
 ...
```

Loop:
1. Ask: `"Which tickets to add? (numbers, keys, or 'done' to finish)"`
2. For each selected ticket:
   - Add to `selected_tickets[]`
   - Add estimate to `committed_hours` (treat `?h` as 0 for counter)
   - Re-display running total: `Sprint capacity: {committed_hours} h / {total_capacity_hours} h`
3. If `committed_hours >= total_capacity_hours`:
   > "⚠️ Sprint is at or over capacity ({committed_hours} h / {total_capacity_hours} h).
   > Continue adding tickets anyway?"
4. Continue until user types `done` or confirms the selection.

After the user says `done`, show the final selected list and ask:
> "Confirm creating sprint **{sprint_name}** ({start} → {end}) with these
> {N} tickets ({committed_hours} h / {total_capacity_hours} h)? (yes / no)"

---

## Step 6 — Create sprint + move tickets

Only proceed after the user confirms in Step 5.

### 6a — Create the sprint

```javascript
// executeApi
const token = process.env.MCP_JIRA_TOKEN
const res = await fetch("https://jira2.workday.com/rest/agile/1.0/sprint", {
  method: "POST",
  headers: {
    "Authorization": `Bearer ${token}`,
    "Content-Type": "application/json"
  },
  body: JSON.stringify({
    name: sprintName,
    startDate: startDate,     // "YYYY-MM-DD"
    endDate: endDate,         // "YYYY-MM-DD"
    originBoardId: boardId
  })
})
const sprint = await res.json()
return { sprintId: sprint.id, sprintName: sprint.name, self: sprint.self }
```

Capture `sprintId` from the response. If the call fails, surface the full
error and stop — do not retry silently.

### 6b — Clone placeholder tickets into the sprint

Read `sprint_template_tickets[]` from `team.yaml`. For each template key:

1. **Fetch the template ticket** to read its fields:

   ```javascript
   // executeApi — repeat for each template key
   const res = await jira(`/issue/${templateKey}?fields=summary,description,issuetype,priority,timeoriginalestimate,customfield_15100,customfield_10006,components,labels`)
   const t = await res.json()
   return t.fields
   ```

2. **Create a clone** (new issue with the same fields, no sprint):

   ```javascript
   // executeApi
   const res = await jira('/issue', {
     method: 'POST',
     body: JSON.stringify({
       fields: {
         project:      { key: 'HSDEV' },
         summary:      templateFields.summary,
         description:  templateFields.description,
         issuetype:    { id: templateFields.issuetype.id },
         priority:     { id: templateFields.priority?.id },
         timeoriginalestimate: templateFields.timeoriginalestimate,
         // preserve scrum team custom field
         customfield_15100: templateFields.customfield_15100,
         // preserve epic link if set
         ...(templateFields.customfield_10006
           ? { customfield_10006: templateFields.customfield_10006 }
           : {}),
         components: templateFields.components ?? [],
         labels:     templateFields.labels ?? []
       }
     })
   })
   const clone = await res.json()
   return clone.key   // e.g. "HSDEV-48001"
   ```

3. Collect all cloned keys into `cloned_keys[]`.

If a clone fails, log the error and continue with the next template — do not
abort the whole sprint creation.

### 6c — Move all issues into the sprint

Combine `selectedKeys` (user-selected tickets from Step 5) with `cloned_keys`
(placeholder clones from Step 6b) into one array:

```javascript
// executeApi
const token = process.env.MCP_JIRA_TOKEN
const allKeys = [...selectedKeys, ...clonedKeys]
const res = await fetch(
  `https://jira2.workday.com/rest/agile/1.0/sprint/${sprintId}/issue`,
  {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${token}`,
      "Content-Type": "application/json"
    },
    body: JSON.stringify({ issues: allKeys })
  }
)
return res.status
```

A `204 No Content` response means success. Any other status is an error —
surface it with the response body.

---

## Step 7 — Summary

Print a concise planning summary:

```
✅ Sprint created: {sprint_name}
   📅 {start_date} → {end_date}
   👥 {N} team members | 🕐 {total_capacity_hours} h total capacity

📋 Committed tickets ({committed_hours} h, {pct}% of capacity):
   HSDEV-1234  8h  ✅  Improve candidate card loading
   HSDEV-1235  4h  ✅  Fix null pointer in scoring
   HSDEV-1236 16h  ⚠️  Refactor notification engine
   ...

🔁 Cloned placeholders (added automatically):
   HSDEV-48001  →  cloned from HSDEV-47878  [Placeholder] Mentoring, Interviewing & Onboarding
   HSDEV-48002  →  cloned from HSDEV-47879  [Placeholder] On Call & Maintenance

⚠️  Tickets needing grooming attention: HSDEV-1237 (blocked), HSDEV-1238 (needs work)
   Consider running jira-quality on these before the sprint starts.

🔗 Board: https://jira2.workday.com/jira/software/projects/HSDEV/boards/{board_id}

💡 Before kicking off the sprint, set Sprint Goals in Jira:
   Open the sprint on the board → Edit → add 1–3 goals describing what the team aims to deliver.
```

Capacity buffer = `total_capacity_hours - committed_hours`. If `committed_hours`
exceeded capacity, display the overage in bold.

---

## Error handling

| Situation | Action |
|-----------|--------|
| `team.yaml` not found | Tell user the expected path; show a copy of the schema to create it |
| `board_id` still null after Jira lookup | Ask the user to set it manually in `team.yaml` |
| Sprint creation 403/401 | User may lack "Manage Sprints" permission — instruct them to contact a Jira admin |
| Clone fails for one placeholder | Log the error, skip that placeholder, continue — do not abort the sprint |
| Clone fails for all placeholders | Surface all errors; sprint is still created and selected tickets are moved |
| Ticket move partial failure | List which keys failed, provide the manual Jira drag-and-drop URL |
| Estimate is null for a ticket | Count as 0 h in the capacity counter; flag with `?h` in the display |

---

## Updating the team

To add/remove members or change capacity defaults (`workday_hours`, `daily_hours_fraction`, `additional_factor`), edit `team.yaml` directly — the skill re-reads it on every invocation.

Days off for each sprint are entered interactively when the skill runs — no file editing needed before planning.

## Related skills

- `connect-team-retro` — sprint retrospective prep and facilitation
- `hs-validate-sprint` — sprint compliance audit (optional cross-check)
- `jira-quality` — deeper grooming quality checks on individual tickets
