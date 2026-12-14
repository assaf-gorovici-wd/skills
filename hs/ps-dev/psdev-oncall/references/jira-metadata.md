# Jira metadata (Phase 4e–4f)

**Gate:** User did **not** pick **`skip_jira`** in 4a. Skip this file entirely on `skip_jira`.

**Placement:** After **4d** (issue type), **before** `jira_create_issue`. Applying fields happens **after** create (**4f**).

**Optional:** User may **Skip** any 4e field — tickets are still created; Jira defaults apply for that field.

**Scope:** Same metadata values apply to **every** ticket created in this run.

---

## Step 4e — Optional metadata (one AskQuestion, five questions)

Same UX as Phase 1 setup ([setup-questions.md](setup-questions.md)): **one** `AskQuestion` titled **`psdev-oncall`**, **`questions`** array with **five separate questions** — not five tool calls, and **not** one question whose option list mixes assignee + points + team + sprint + epic.

| Field | Value |
|-------|--------|
| **title** | `psdev-oncall` |
| **Execution** | Single `AskQuestion` with 5 entries in `questions` |

Each sub-question: **`allow_multiple`:** `false`. Recommended labels only — no pre-select.

### 4e1 — Assignee (`id`: `assignee`)

**Prompt:** `Assignee? Same value applied to all tickets created in this run.`

| id | label |
|----|--------|
| `assignee_current` | Jira current user **(recommended)** |
| `assignee_skip` | Skip |

### 4e2 — Story points (`id`: `story_points`)

**Prompt:** `Story points? Same value applied to all tickets created in this run.`

| id | label |
|----|--------|
| `sp_1` | 1 |
| `sp_2` | 2 |
| `sp_3` | 3 |
| `sp_5` | 5 |
| `sp_7` | 7 |
| `sp_skip` | Skip |

### 4e3 — Scrum team (`id`: `scrum_team`)

**Prompt:** `Scrum team? Same value applied to all tickets created in this run.`

| id | label |
|----|--------|
| `scrum_tlv2` | HS - PSDev - TLV2 |
| `scrum_tlv1` | HS - PSDev - TLV1 |
| `scrum_dub3` | HS - PSDev - DUB3 |
| `scrum_dub4` | HS - PSDev - DUB4 |
| `scrum_support_tier1` | HS - Support - Tier 1 |
| `scrum_support_tier2` | HS - Support - Tier 2 |
| `scrum_skip` | Skip |

### 4e4 — Sprint (`id`: `sprint`)

**Prompt:** `Sprint team? Active sprint resolved automatically. Same value applied to all tickets created in this run.`

| id | label |
|----|--------|
| `sprint_launchcraft` | LaunchCraft Implementation |
| `sprint_tlv2` | TLV2 |
| `sprint_tlv1` | TLV1 |
| `sprint_dub3` | DUB3 |
| `sprint_dub_puca` | Dub Puca |
| `sprint_skip` | Skip |

### 4e5 — Epic (`id`: `epic`)

**Prompt:** `Epic? Same value applied to all tickets created in this run.`

| id | label |
|----|--------|
| `epic_oncall` | HSDLV-55705 **(Recommended - OnCall Epic)** |
| `epic_skip` | Skip |

---

## Parse 4e answers

Read each sub-question answer by its **`id`** (`assignee`, `story_points`, `scrum_team`, `sprint`, `epic`).

| Answer id | Action |
|-----------|--------|
| `assignee_skip`, `sp_skip`, `scrum_skip`, `sprint_skip`, `epic_skip` | Do not set that field |
| Any other option id in that sub-question | Set that field (see below) |

Sub-questions are independent — no cross-field conflict rules.

---

## Resolve values

### Assignee (`assignee_current` only)

1. **`jira_search`:** `assignee = currentUser() ORDER BY updated DESC` (limit 1).
2. Use `assignee.name` from the result (fallback: ticket reporter username from session if probe empty).
3. **`jira_update_issue`:** `fields` = `{"assignee": "<name>"}`.

### Story points

Map id → value: `sp_1`→`1`, `sp_2`→`2`, `sp_3`→`3`, `sp_5`→`5`, `sp_7`→`7`.

**`jira_update_issue`:** `additional_fields` includes `"customfield_10002": <number>`.

### Scrum team

Map id → exact Jira option string:

| id | value |
|----|-------|
| `scrum_tlv2` | `HS - PSDev - TLV2` |
| `scrum_tlv1` | `HS - PSDev - TLV1` |
| `scrum_dub3` | `HS - PSDev - DUB3` |
| `scrum_dub4` | `HS - PSDev - DUB4` |
| `scrum_support_tier1` | `HS - Support - Tier 1` |
| `scrum_support_tier2` | `HS - Support - Tier 2` |

**`jira_update_issue`:** `additional_fields` includes `"customfield_15100": [{"value": "<string>"}]`. Do not guess variants.

### Sprint (active sprint lookup)

**Support Project Bypass:** If the project selected in Step 4b is `HSSPT`, automatically treat the sprint result as `sprint_skip` and **do not execute** the sprint lookup query.

**`sprint_launchcraft` — hardcoded, no lookup:**

**`jira_update_issue`:** `additional_fields` includes `"customfield_10005": 120866`. Skip lookup entirely.

**All other non-skip options — active sprint lookup:**

Map id → team code and preferred sprint name substring:

| id | Team code | Prefer sprint name contains |
|----|-----------|----------------------------|
| `sprint_tlv2` | `TLV2` | `PS Dev TLV2` |
| `sprint_tlv1` | `TLV1` | `PS Dev TLV1` |
| `sprint_dub3` | `DUB3` | `PS Dev DUB3` |
| `sprint_dub_puca` | `Dub Puca` | `PS Dub Puca` |

1. **`jira_search`:** `project = {projectKey from 4b} AND Sprint in openSprints() ORDER BY updated DESC` — limit up to 50, field `customfield_10005`.
2. Parse each sprint blob for `id=`, `state=`, `name=`.
3. Keep **`state=ACTIVE`** only.
4. Filter names containing the **team code**; prefer rows where name contains the **prefer** substring.
5. **`jira_update_issue`:** `additional_fields` includes `"customfield_10005": <numeric id>`. Never use display name alone.

**If lookup fails:** Do not fail ticket create; print: `Sprint ({team code}): no active sprint found — not set`.

### Epic (any non-skip option)

**`jira_update_issue`:** `additional_fields` includes `"customfield_10006": "<epic key>"` (e.g. `"HSDLV-55705"`).

**Verify:** after updating, call `jira_search` with `jql: key = {ISSUE_KEY}` and `fields: customfield_10006`. If the value is still null, retry once. If it still fails, print under `Metadata skipped:` and tell the user it failed.

---

## Step 4f — Apply after create

For each key returned from **`jira_create_issue`** in this run:

1. Assignee (if assignee ≠ `assignee_skip`)
2. Story points (if story_points ≠ `sp_skip`)
3. Scrum team (if scrum_team ≠ `scrum_skip`)
4. Sprint ID (if sprint ≠ `sprint_skip`)
5. Epic (if epic ≠ `epic_skip`)

One **`jira_update_issue`** call per ticket with all applicable fields merged. Field failures are **non-blocking** — log and continue; still run Phase 5.

---

## After create — print block

Extend **`## Jira tickets created`**:

- One bullet per ticket key (link + short summary) — unchanged.
- **`Metadata applied:`** line listing what was set on all tickets (assignee display name, story points, scrum team, sprint name + id, epic key).
- **`Metadata skipped:`** lines for sprint lookup failures or epic verify failures only.

Then **Phase 5** Investigate — unchanged.
