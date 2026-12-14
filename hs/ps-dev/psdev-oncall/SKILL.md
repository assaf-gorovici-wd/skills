---
name: psdev-oncall
description: >-
  PS Dev on-call checkpoint and Slack alert triage tool. Fetches alerts from public 
  channels (#ps_dev_errors, #ps_dev_critical, etc.) to generate a grouped incident 
  report tracking FIRING/RESOLVED states per client. Includes interactive options to 
  create selected Jira tickets and hand off investigation via copy-paste for a new chat
  or optional inline skill chaining (hs-investigate-alert, integration-investigate,
  validate-account-resources). Use when the user types psdev-oncall, wants an on-call
  checkpoint, or needs a triage summary.
---
# psdev-oncall

Standalone trigger: **`psdev-oncall`** (no flags or shortcuts).

## User flow (mandatory — complete the whole run)

One invocation runs **all** steps in order. User must **not** type `continue`.

| Step | Phase | What happens |
|------|-------|----------------|
| 1 | 0–1 | **Setup** (Q1–Q5) — **before** report |
| 2 | 2 | **Fetch + triage** (silent) |
| 3 | 3 | **Print report** or `All clear :)` |
| 4 | 4 | **Jira guard** → select tickets → project → component → issue type → **metadata (4e, one block)** → **create** → **apply metadata** → print links |
| 5 | 5 | **Skill-chaining handoff** — **5a** gate (investigate yes/no) → **5b** (alert · delivery · playbook) only if yes — after Jira done or skip |
| 6 | 6 | **Handoff execute** — copy-paste for new chat, inline child skill, or sign-off on skip |

**Skill complete:** step 3 if `All clear :)`, step 5 if `investigate_gate` = `investigate_skip`, step 6 if `prompt_new_chat` or `inline_chain`.

**Do NOT stop after step 3** when open ≥ 1 — steps 4–5 required (step 6 unless handoff skip).

**Order:** Jira and Phase 5 handoff **after** report, **never** before. Setup **before** report.

**Post-fetch execution (steps 3–4a):** Phase 3 and Phase 4a must run back-to-back in the same automated turn. However, you must separate them into two independent output blocks: First, stream and completely close out the Phase 3 Markdown text report block. Second, immediately follow up with the Phase 4a `AskQuestion` tool call block. Do not bundle the tool block inside or above the text report layout. Scan **Open now** from your printed text for ticket options.

**Data source:** Slack archive — `slack_archive_search` on **`user-slack`**. Not live Slack. **Public channels only.**

**Speed:** Phase 0 → 1 → 2 → 3 → 4 → 5 → 6. Inline chaining (step 6 Path B) is optional and may be long-running.

## Phase map

| Phase | What |
|-------|------|
| 0 | Slack MCP gate |
| 1 | Setup Q1–Q5 |
| 2 | Fetch + triage |
| 3 | Report |
| **4** | Jira create — [jira-create.md](references/jira-create.md), [jira-metadata.md](references/jira-metadata.md), [post-report.md](references/post-report.md) |
| **5** | Skill-chaining handoff (5a gate → 5b alert · delivery · playbook) |
| **6** | Handoff execute — prompt · inline chain · skip |

**Run incomplete** when open ≥ 1 until Phase **5a** gate `AskQuestion` runs (and **5b** when user chose to investigate).

## Forbidden

- Jira or Phase 5 handoff `AskQuestion` before Phase 3 report
- Stop after report when open ≥ 1
- “Reply continue…” instead of `AskQuestion`
- Phase 5 handoff before Jira phase done (created, skipped, or Jira unavailable)
- **Inline chain** (`handoff_delivery` = `inline_chain`) before Phase 3 report
- **Inline chain** before Phase 4 finished (Jira created, `skip_jira`, or Jira unavailable)
- Duplicate Jira tickets for the same **Jira ticket key** in one run
- Merging metadata options into **one sub-question** — Jira 4e: **one AskQuestion** with five `questions` entries ([jira-metadata.md](references/jira-metadata.md))
- Phase 5 **5a gate** on the same form as alert / delivery / playbook — use **two** `AskQuestion` calls: 5a (one question), then 5b only if `investigate_yes` ([post-report.md](references/post-report.md))
- Phase 5 **5b** before 5a answers `investigate_yes` — never ask what/how before the user opts in
- Five separate `AskQuestion` tool calls for metadata — use **one** call with five `questions` entries
- Re-fetching Slack archive for triage when executing Phase 6 inline chain

## AskQuestion (required)

Setup, Jira (select tickets / project / component / issue type / metadata 4e), Phase 5 handoff (5a gate, then 5b alert · delivery · playbook if yes). Recommended labels only — no pre-select.

---

## Phase 0 — Slack MCP

[references/setup-mcp.md](references/setup-mcp.md). Fail → exit. **Jira is not checked here.**

---

## Phase 1 — Setup

[references/setup-questions.md](references/setup-questions.md). Q4 and Q5: shown if window is ≥8h.

---

## Phase 2 — Fetch and triage

No `AskQuestion`. [references/fetch-queries.md](references/fetch-queries.md), [references/triage-and-report.md](references/triage-and-report.md).

---

## Phase 3 — Report

[references/triage-and-report.md](references/triage-and-report.md). **0 open** → `All clear :)` stop. **≥1 open** → continue to Phase 4 in same run.

---

## Phases 4–6

[references/post-report.md](references/post-report.md), [references/jira-create.md](references/jira-create.md).

---

## References

| File | Purpose |
|------|---------|
| [references/setup-mcp.md](references/setup-mcp.md) | Slack MCP |
| [references/channels.md](references/channels.md) | Channels |
| [references/setup-questions.md](references/setup-questions.md) | Q1–Q5 |
| [references/fetch-queries.md](references/fetch-queries.md) | Pagination |
| [references/triage-and-report.md](references/triage-and-report.md) | Triage, report |
| [references/jira-create.md](references/jira-create.md) | Jira grouping, MCP, create |
| [references/jira-metadata.md](references/jira-metadata.md) | Optional assignee, points, team, sprint, epic (4e–4f) |
| [references/post-report.md](references/post-report.md) | Phases 4–6, skill chaining |
