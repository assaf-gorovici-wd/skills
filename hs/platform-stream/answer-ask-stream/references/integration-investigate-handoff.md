# Integration-investigate handoff

Run this file **only** after Phase 2 classified the thread as an **integration incident** (Topic B). The Slack thread is already in hand from Phase 1 — do not fetch it again.

This phase does **not** invent diagnostic steps. It reads and executes the `integration-investigate` skill, then returns here so Phase 4 can draft the Slack reply.

## 1. Resolve the child skill

Read `SKILL.md` from the first path that exists:

1. `~/.cursor/skills/integration-investigate/SKILL.md`
2. `hs-ai-knowledge/skills/integration/integration-investigate/SKILL.md`

If neither path resolves, **stop** with: "Could not locate `integration-investigate/SKILL.md`. Install the skill under `~/.cursor/skills/` or confirm the path to `hs-ai-knowledge` and re-invoke." Do **not** proceed to §2 without a successfully loaded child `SKILL.md`. Do not invent diagnostic steps.

Then follow that skill, including every `references/` file it tells you to load. Do not skip its preconditions (MCP availability, Groundcover backend, Jira ticket context) or its mandatory issue-type picker.

## 2. Pass context from the Slack thread

Extract what you already have and **hand it to the child** so it does not re-ask for known values. Prefill / pre-select; still confirm with the child's `AskQuestion` when the child skill requires confirmation.

| Field | Where to get it | Child step it feeds |
|-------|-----------------|---------------------|
| Slack permalink + distilled question | Phase 1 thread | Symptom wording; issue-type pre-select |
| Jira key(s) (`HSDEV-12345` or `jira*.workday.com` URLs) | Thread text / blocks | Preconditions §3 — skip "is there a Jira ticket?" when a key is present **and** `user-jira` is available; fetch that ticket |
| Account / customer | `Client:` line, account_id, or free-text customer name | Focus-the-search `account_name` |
| Env / cell | `Env:` / `Cell:` lines, Groundcover `src_cluster`, or "production EU" / "preprod US" wording | Groundcover backend pre-select; `cluster` / `env` |
| Entity type | req / application / candidate / user / employee | Focus-the-search `entity_type` |
| Integration type / source system | Workday, SuccessFactors, Avature, ATS / HCM / VMS / CRM | Focus-the-search `integration_type` |
| Delay kind | "new" / "hasn't shown up" vs "update" / "change isn't propagating" | Focus-the-search `delay_kind` |
| Started-at / first-noticed | Timestamps in the thread or linked ticket | Query window |
| Groundcover / Grafana / Sentry URLs | Thread links | Observability queries (parse filters from URLs when possible) |
| Namespace / workload / pod | `integration-*` namespace, worker name (`hs_export`, `squid`, `hs_workflows`) | Unhealthy-application / OOM focus |

If a field is missing, let the child skill ask — do not invent it.

## 3. Execute the child playbook

1. **Jira MCP pre-flight.** Before passing any Jira key to the child, confirm `user-jira` is available. If it is not, **do not pass the key** — warn that ticket linkage will be skipped, and continue. Passing the key with Jira MCP missing makes the child hard-stop.
2. Child **AskQuestion** prompts and MCP gates still apply. Groundcover MCP is **required** on this path (unlike Phase 3a, where it is optional). If Groundcover is missing, stop with the child's exit message — then use this skill's Phase 4 **safety net** instead of drafting a Slack reply.
3. Follow `hs-switch-groundcover-backend` exactly as the child skill requires. Never hand-edit `~/.cursor/mcp.json`.
4. Pick **one** issue type via the child's picker (Entity Sync Delay / Unhealthy Application / Out of Memory / Resources). Pre-highlight from the symptom table in §2, but still confirm.
5. Run the child's investigation to completion (or until it stops with a clear user-facing outcome).
6. When the child offers to **post a Jira comment**, that AskQuestion still stands — posting to Jira is optional and approval-gated. This parent skill still **never** posts to Slack.

## 4. Return to Phase 4 with findings

Capture from the child (whatever it produced):

- Issue type that was run
- Findings (metrics, logs, exception types, pod state — each with a source)
- Root-cause hypothesis
- Suggested next actions / owner
- Gaps (wrong Groundcover backend, missing MCP, empty metrics)

Then read `references/answer-template.md` and draft the Slack reply from those findings.

**Rewrite** the child's Jira wiki headings (`h1. Findings` / `Root Cause` / `Suggested Solution`) into the Slack TL;DR template. Do not paste Jira markup into Slack.

If the child stopped before a confident root cause, do **not** draft a confident Slack answer — use the safety net in `answer-template.md`.
