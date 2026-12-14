---
name: answer-ask-stream
description: >-
  Draft an answer to a question posted in the #hs-ask-platform-stream Slack channel,
  starting from a Slack message permalink. Fetches the message and its thread from the
  Slack archive, classifies the topic (long-running workflow questions —
  setup_integration, historical_export, readapt — or integration incidents that need
  the integration-investigate skill: entity sync delay, unhealthy application,
  OOM / resource pressure), mines Argo/Groundcover/CircleCI/Jira links for evidence,
  and loads the matching playbook (integration_long_running_jobs KB, or
  integration-investigate). Produces a draft reply in chat with cited evidence, next
  steps, and any info gaps — never posts to Slack. Use when the user pastes a Slack
  permalink from the ask channel and wants help triaging or answering the question.
---

# Answer Ask-Stream

This skill is split into phases. Read each reference file **when you reach that phase** — not all at once.

## Tooling note — AskQuestion

Use the **`AskQuestion`** tool for all structured decisions in this workflow (topic ambiguity, retry vs paste, KB vs incident, tighten vs stop). Do not use plain-chat "choose A / B / C" lists when `AskQuestion` is available.

1. Invoke `AskQuestion` — do not narrate that you "cannot" use it or that plain text is a substitute. If the tool is in your available tools, use it.
2. Only if `AskQuestion` is genuinely not in the session's tool list, ask the same options in **one** concise message (no meta-commentary about tools).

## Phase 1 — Setup

Read [references/setup.md](references/setup.md) and complete every step. Stop if any required step fails; do not guess around a missing MCP or an un-resolvable Slack permalink.

## Phase 2 — Classify

Read [references/classify.md](references/classify.md) and pick **one** topic:

- **Long-running workflow** (`setup_integration` / `historical_export` / `readapt`) — continue to Phase 3a.
- **Integration incident** (entity sync delay, unhealthy application, OOM / resource pressure) — continue to Phase 3b.
- **Out of scope** — stop with the message in `classify.md`.

## Phase 3a — Gather evidence (long-running workflow)

Read [references/evidence.md](references/evidence.md) and work each embedded link in the thread. Load the integration workflows knowledge base as instructed there.

### Investigation guardrails

- **Follow the steps in order.** Do not synthesize an answer before you've read the KB and the relevant evidence links.
- **Cite only what you saw.** Every claim in the draft must trace to a specific message, log line, workflow node, or KB section. Do not invent causality from a single log line.
- **Prefer "inconclusive" over weak certainty.** If the KB plus the evidence links do not support a confident answer, say so and list the missing information — do not fill the gap with a plausible-sounding guess.

## Phase 3b — Integration incident (handoff)

Read [references/integration-investigate-handoff.md](references/integration-investigate-handoff.md) and run `integration-investigate` with the Slack thread already fetched in Phase 1. Do **not** re-fetch the thread. Do **not** load the long-running-workflow KB. After the child playbook finishes (or stops with a clear outcome), continue to Phase 4 with its findings.

## Phase 4 — Draft the answer

Read [references/answer-template.md](references/answer-template.md) and produce the draft **in chat only**, using the TL;DR-first format (bottom line, then a short proven `Details` section). This skill never posts to Slack — the user copy-pastes the draft. The Slack MCP available is read-only archive (`slack_archive_search`), so posting is not possible by design.

**Safety net:** if Phases 1–3 did not give you enough to answer confidently — or you got stuck at any point — do **not** draft a Slack reply. Tell the teammate who triggered the skill, in chat, what you found, what's blocking you, and offer next options (`AskQuestion`). See the "Safety net" section in `answer-template.md`. Escalating to the operator is always preferable to sending a guess to the channel.

## Related skills

| Skill | When it is used from here |
|-------|---------------------------|
| `integration-investigate` | Phase 3b — entity sync delay, unhealthy application, or OOM / resource pressure. Resolve the `SKILL.md` path from `references/integration-investigate-handoff.md`. |
| `hs-switch-groundcover-backend` | Inherited by `integration-investigate` (and any Groundcover queries you run for an incident). |
