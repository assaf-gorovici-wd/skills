---
name: initiative-ticket-breakdown
description: >-
  Brainstorm a Stream initiative's approved Design into a set of well-scoped Jira tickets — for each,
  a title, a short description, and a short Definition of Done. It does NOT create Jira tickets; it
  produces ready-to-file ticket definitions in chat that the user creates via Marvin on Slack.
  Use when the user wants to break an initiative/design down into tickets, or draft ticket
  titles/descriptions/DoDs for an epic.
---

# Initiative Ticket Breakdown

Turns an initiative's approved **Design** into a reviewed list of ticket definitions — collaboratively,
with the user. It is a **planning/brainstorming** helper: the output is text in chat, ready to paste
into Marvin on Slack.

## Golden rules (read first)

- **No Jira writes.** This skill never creates, edits, or transitions Jira tickets. It only reads
  (optionally) and produces definitions in chat. Ticket creation happens via Marvin on Slack.
- **Brainstorm with the user.** Propose a breakdown, then iterate — split/merge/re-scope with them
  until they're happy. Don't dump a final list without discussion.
- **Short and well-defined.** Each ticket gets a crisp title, a 1–2 sentence description, and a short
  DoD (concrete completion criteria) — no padding.

## Required inputs

1. **The Design** — a link to the initiative's Design page (or the initiative name so it can be
   found). Read it as the source of scope.
2. Optional: the **Jira epic key** — to check what tickets already exist and avoid duplicates.

## Tooling

- **Confluence MCP** — `search_confluence` / `get_page_content` to read the Design (and the tracker
  if helpful).
- **Jira MCP (read-only, optional)** — `searchJiraTickets` (`"Epic Link" = <EPIC>`) or
  `summarizeJiraEpic` to see existing tickets so the breakdown doesn't duplicate them.

## Step 1 — Read the source

- Find and read the Design page (`search_confluence` for `title ~ "Design - <Initiative>"`, confirm,
  `get_page_content` verbose). Use it as the scope.
- If given an epic, read existing tickets so the breakdown complements rather than duplicates them.

## Step 2 — Brainstorm the breakdown

- Propose a first-cut list of tickets grouped logically (e.g. by phase/component), each as a distinct,
  independently shippable unit of work.
- Discuss with the user: right granularity, order/dependencies, what's in vs out of scope. Iterate.

## Step 3 — Output the ticket definitions (chat only)

For each agreed ticket, output exactly:

- **Title** — imperative, specific.
- **Description** — 1–2 sentences: what and why.
- **DoD** — 1–3 concrete, checkable completion criteria.

Present them in a clean, copy-friendly list. Optionally add a one-line note on sequencing or
dependencies. Do **not** create anything in Jira — end by reminding the user to file them via Marvin.

## Notes

- Keep descriptions/DoDs short and unambiguous; a teammate should understand the ticket without extra
  context.
- Flag anything that looks like it should be its own epic or is too big for one ticket.
