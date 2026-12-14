# Intake questions (A-H)

Design principle: **ask only what cannot be discovered; auto-derive and confirm the rest.** Keep it to a single batched round where possible.

## A - The returning person (ASK)
- Name and pronouns. Used throughout for personalization ("Welcome back, <name>"); if unknown, use they/them.
- Prior focus / what they owned before leaving. **The single most important input** - it drives the "where you fit best" re-entry recommendation. Offer options biased to the team's repos, allow multi-select or free text.
- Seniority / role - sets tone and depth (a returning staff engineer needs different framing than a mid-level one).

## B - Time window (ASK)
- Leave start and end dates. Everything keys off this: the git log window, which sprints count, the "what shipped" scope. Do not default silently to 6 months - ask.

## C - Team and work attribution (ASK id, DERIVE roster)
- Jira board id and the team's label (e.g. a `TeamX` scoping label), if one exists.
- From those, auto-derive the roster from in-window sprint assignees and the shipped work from the label. **Confirm** the derived roster; do not ask the user to type it.

## D - Code surface (DERIVE, CONFIRM)
- Rank repos in the workspace by commit count within the window; propose the top few; ask "these plus any others?".
- Resolve name aliases: a repo the user names in chat may be a different directory on disk. Confirm the mapping.

## E - Roadmap source (ASK - never assume Jira)
- Where the forward plan lives: a skill/worked-example, a Confluence page, a Jira label, or a list the user pastes. Team roadmaps are frequently NOT in Jira (a roadmap label may be nearly empty), so ask rather than assume.
- Offer an optional field to paste the authoritative initiative list up front - saves a correction round when auto-discovery is partial.

## F - Domain / business terms (ASK - highest value)
- "What business/product terms should the book explain that a returner will not find by reading code?" Product tiers, product names, internal initiative names, etc.
- Get a one-line definition each. If the user does not know one, mark it pending rather than inventing.
- Why it matters: code search for these returns nothing, and without the ask you silently produce a weak product-context section.

## G - Data sources (DERIVE, do not ask)
- Probe for Jira / Confluence / web / MCP / `gh` / git yourself and report what you can and cannot reach. Only ask the user to fill gaps you cannot cover.

## H - Book shape (ASK)
- Which sections to include (see the default menu in SKILL.md).
- **How to scope the AI section**: internal tooling only (default) vs opt-in external landscape. This is the one thing that most often over-scopes if not asked.

## Guardrails to bake in (not questions)
- AI section defaults to internal tooling only; external landscape is opt-in.
- Domain terms need an explicit ask (Group F).
- Freshness caveat when `git fetch` is blocked: use cached `origin/master` and state the anchor.
- Support a pasted authoritative roadmap/initiative list (Group E).
