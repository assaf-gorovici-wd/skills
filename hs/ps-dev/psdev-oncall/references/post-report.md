# Post-report — Phases 4–6

**Prerequisite:** Phase 3 report is **in the thread** (`# psdev-oncall — …`). **Never** Jira or Phase 5 handoff `AskQuestion` before the report.

**Gate:** **`All clear :)`** → skip this file.

## Same session

Steps 4–6 in **User flow** are mandatory when unresolved ≥ 1. No `continue` between steps.

| Wrong | Right |
|-------|--------|
| Stop after report | Report → Jira questions → create → apply metadata → Phase 5 handoff |
| Jira / handoff before report | Report first |
| Handoff before Jira done (or skip) | Jira links printed or skip → then Phase 5 |
| Inline chain before report or before Jira done | Report → Jira (or skip) → Phase 5 → Phase 6 branch |

**Run incomplete** when unresolved ≥ 1 until Phase **5a** gate `AskQuestion` runs (and **5b** when user chose to investigate).

---

## Phase 4 — Jira create

Read [jira-create.md](jira-create.md).

1. **Jira MCP guard** (only if open ≥ 1)
2. **4a** Tickets multi + `skip_jira` — after report; options from **Open now**
3. **4b–4d** Project, Component, Issue type — if not skip
4. **4e** Optional metadata — [jira-metadata.md](jira-metadata.md): **one AskQuestion**, five sub-questions (like Phase 1 setup); skip on `skip_jira`
5. **Create** — `jira_create_issue`
6. **4f** Apply metadata — `jira_update_issue` per [jira-metadata.md](jira-metadata.md) (Epic Link = `customfield_10006` + verify); print links + metadata summary
7. **Phase 5** Skill-chaining handoff — **same** continuation after links (or after Jira skip / unavailable)

---

## Phase 5 — Skill-chaining handoff (two steps — gate, then details)

**Placement:** After Phase 4 (tickets created, `skip_jira`, or Jira unavailable). **Separate output block** from the Phase 3 report (same two-block rule as 4a — do not embed tool calls inside or above the report).

**Why two steps:** Cursor shows every sub-question in one form at once. Do **not** put “investigate?” on the same form as alert + playbook — user picks yes/no first, then gets follow-up questions only if they want investigation.

### Step 5a — Investigate gate (one AskQuestion, **one** question only)

| Field | Value |
|-------|--------|
| **title** | `psdev-oncall` |
| **Execution** | Single `AskQuestion` with **exactly 1** entry in `questions` |

**Question id:** `investigate_gate`

**Prompt:** `Investigate an open alert from this checkpoint?`

| id | label |
|----|--------|
| `investigate_yes` | Yes — pick alert and playbook next |
| `investigate_skip` | No — done (no investigation handoff) |

**If `investigate_skip`:** Phase 6 Path C immediately — **do not** run 5b.

### Step 5b — What and how (one AskQuestion, **only after** `investigate_yes`)

| Field | Value |
|-------|--------|
| **title** | `psdev-oncall` |
| **Execution** | Single `AskQuestion` with **3** entries in `questions` |

**Do not** run 5b when `investigate_skip`. **Do not** merge 5a and 5b into one form.

#### 5b1 — Target alert (`id`: `target_alert`)

**Prompt:** `Which unresolved incident from Open now?`

One option per row in the printed **Open now** section (`open_1`, `open_2`, …). Label: **type · account · env** · Jira link if created in this run. Options must come from **Open now** only — do not invent extra rows.

#### 5b2 — Delivery (`id`: `handoff_delivery`)

**Prompt:** `How should investigation run?`

| id | label |
|----|--------|
| `prompt_new_chat` | Generate copy-paste for a new chat **(recommended)** |
| `inline_chain` | Run investigation skill inline in this thread **(long run — adds context; child skill may ask more questions and use extra MCP)** |

#### 5b3 — Playbook (`id`: `target_skill`)

**Prompt:** `Which investigation playbook?`

| id | label |
|----|--------|
| `hs_investigate_alert` | hs-investigate-alert — general alerts / incidents |
| `integration_investigate` | integration-investigate — sync / integration issues |
| `validate_account_resources` | validate-account-resources — OOM / resource pressure **(recommended when `jira_category` = `oom`)** |

**5b execution:** One `AskQuestion` with **three** entries (`target_alert`, `handoff_delivery`, `target_skill`) — “what” + “how to run” + “which playbook”. Still **not** combined with 5a.

### Parse Phase 5 → Phase 6

| `investigate_gate` | Next |
|--------------------|------|
| `investigate_skip` | Path C — sign-off only |
| `investigate_yes` | Run 5b, then branch on `handoff_delivery` |

| `handoff_delivery` (after yes) | Phase 6 |
|--------------------------------|---------|
| `prompt_new_chat` | Path A — copy-paste block |
| `inline_chain` | Path B — read child skill and execute inline |

Map `target_skill` id → trigger / folder name:

| id | Trigger (first line in prompt fence) | Resolve `SKILL.md` under |
|----|--------------------------------------|---------------------------|
| `hs_investigate_alert` | `hs-investigate-alert` | `~/.cursor/skills/hs-investigate-alert/` or `hs-ai-knowledge/skills/org/hs-investigate-alert/` |
| `integration_investigate` | `integration-investigate` | `~/.cursor/skills/integration-investigate/` or `hs-ai-knowledge/skills/integration/integration-investigate/` |
| `validate_account_resources` | `validate-account-resources` | `~/.cursor/skills/validate-account-resources/` or `hs-ai-knowledge/skills/ps-dev/validate-account-resources/` |

---

## Phase 6 — Execute handoff (branch on `investigate_gate` and `handoff_delivery`)

Use **`target_alert`** (`open_N`) to select the matching row from **Open now** and triage context. Do **not** re-fetch Slack archive for triage.

### Path A — `prompt_new_chat`

Print:

```markdown
## Investigate in a new chat

Copy below into a new Cursor chat (enable the skill via `cd ~/hiredscore/git/hs-ai-knowledge && make sync && make browse` if needed):

---
{skill trigger — e.g. hs-investigate-alert}

Investigate this PS Dev alert from psdev-oncall:

- **Playbook:** {skill trigger}
- **Jira:** {KEY link or —}
- **Slack:** {permalink}
- **Channel:** {name}
- **Account:** {account}
- **Environment:** {env}
- **Alert:** {summary}
- **Category:** {jira_category}
- **Open since:** {duration} (window: {Q3})
- **Alertmanager:** {url or —}
- **Groundcover / Grafana:** {urls or —}
- **Pod / workload / namespace:** {values or — — include for OOM when known; especially for validate-account-resources}
---
```

Skill **complete** after this block.

### Path B — `inline_chain`

1. **Resolve skill** — Read child **`SKILL.md`** from paths in the table above (prefer `~/.cursor/skills/<name>/` when present, else `hs-ai-knowledge/skills/...`).
2. **Read references** the child skill requires; do not invent diagnostic steps.
3. **Pass context** from psdev-oncall: selected `open_N`, Open now row, `jira_category`, Jira keys from this run, permalinks, Alertmanager/Groundcover/Grafana URLs, window (Q3). Do **not** re-run Slack archive fetch for triage.
4. **Execute** the child playbook as an extension of this run. Child **AskQuestion** prompts and MCP gates still apply (e.g. Groundcover backend for `integration-investigate`).
5. **`hs-investigate-alert` only:** Main agent **orchestrates via Task subagents** per that skill — do not perform investigation MCP on the main thread if the child skill forbids it.

Skill **complete** when the child playbook finishes or stops with a clear user-facing outcome.

### Path C — `skip`

Short sign-off (e.g. checkpoint complete, no investigation handoff). Skill **complete**.
