---
name: hs-build-comeback-book
disable-model-invocation: true
description: >-
  Generate a self-contained, interactive HTML "comeback" learning book that gets an
  employee returning from a long leave current fast - what changed in the code, what the
  team shipped, the upcoming roadmap, product/domain context, and how the team works with
  AI tooling. Team- and time-span-agnostic. Auto-derives evidence from git history, Jira
  (board sprints + team label), and the hs-ai-knowledge repo, mining repos with one
  parallel subagent each, and asks the user only what it cannot discover (the returning
  person, leave dates, domain terms, section shape). Use when a manager wants an onboarding
  or ramp-up book for someone returning from parental, medical, or sabbatical leave, or
  asks to catch a returning engineer up on months of change.
---

# HS Comeback Book

Build one interactive HTML "learning book" that makes a returning employee current after a long leave. The reader opens it in a browser and navigates it over a couple of sittings; it links out to the real evidence (commits, PRs, tickets, files).

**Core principle: auto-derive first, ask last.** Probe the tools and the git history yourself. Only ask the user what genuinely cannot be discovered: who is returning, the leave dates, domain terms not in code, and which sections they want.

**Golden rule: never invent facts.** Everything in the book must trace to a commit, PR, ticket, file, or an explicit user statement. Anything you cannot verify goes into a visible "pending" list in the book and is printed to the chat at the end.

## Guardrails and defaults (do not skip)

- **AI/tooling section defaults to INTERNAL tooling only** (hs-ai-knowledge skills, MCP, SDLC, models/cost, token-saving practices). An external "AI landscape" survey is **opt-in** - only include it if the user explicitly asks. This is the section that most often over-scopes.
- **Always ask for domain/business terms explicitly.** Product terms (tiers, product names, internal initiatives) frequently do not appear in code - a code search returns nothing and silently produces a weak section. Ask the user to name and one-line-define them; flag any they cannot as pending.
- **Freshness caveat.** Detect the repo's default branch (`origin/HEAD`; fall back to `master`) - do not assume `master`. If `git fetch` is blocked (common on VPN-gated setups), read the **cached `origin/<default-branch>`** refs and state that anchor in the book (name the HEAD commit + date per repo). Do not trust local working-tree branches - they are usually stale feature branches.
- **Read-only.** This skill only reads repos/Jira/Confluence and writes one HTML file (plus optional scratch notes). Never push, never modify repos.
- **Personalize.** Use the returner's name and pronouns throughout. If pronouns are unknown, use they/them.

## Workflow

### Step 1 - Probe access and report

Before asking anything, detect what you can reach and tell the user in one short paragraph:
- Repos present in the workspace (and whether they are on stale branches).
- Whether `git fetch` works or refs are cached.
- Which live sources are up: Jira, Confluence, web, `gh`, and relevant MCP servers.
List what you cannot reach so the user can fill gaps.

### Step 2 - Intake (guided, auto-derive-first)

Ask ONLY the must-ask questions below. Everything marked *derive* you compute yourself and *confirm* rather than ask cold. See [references/intake-questions.md](references/intake-questions.md) for the full rationale and defaults.

| Group | Ask or derive | What |
|-------|---------------|------|
| A - Person | **Ask** | Name, pronouns, prior focus/ownership, seniority. Drives personalization + the re-entry recommendation. |
| B - Window | **Ask** | Leave start and end dates. Everything keys off this window. |
| C - Team | **Ask id, derive roster** | Jira board id + team label (e.g. a `TeamX` label). Then auto-derive the roster from in-window sprint assignees and **confirm** it. |
| D - Repos | **Derive, confirm** | Rank repos by commit count in the window; propose the top ones; ask "these plus any others?". Resolve name aliases (a repo named in chat may differ on disk). |
| E - Roadmap | **Ask** | Where the forward plan lives: a skill/worked-example, Confluence page, Jira label, or a pasted list. **Never assume Jira** - team roadmaps are often not tracked there. Offer an optional pasted authoritative initiative list. |
| F - Domain terms | **Ask (highest value)** | Business/product terms to explain that a returner will not find in code. Get a one-liner each; flag unknowns pending. |
| G - Data sources | **Derive** | Auto-detected in Step 1; only ask to fill gaps. |
| H - Book shape | **Ask** | Which sections to include (menu below) and how to scope the AI section (internal-only default vs opt-in external). |

Prefer a single batched question round (e.g. `AskUserQuestion`) over a long interrogation.

Default section menu (all optional, reorderable):
1. Start here (how to read, freshness caveat)
2. The big picture (the few defining shifts + current roster)
3. Code changes (per repo: themes + "will trip you up" + PR index)
4. What the team shipped (by initiative, with owners + tickets)
5. Where we are going (roadmap)
6. Product / domain context (the Group F terms)
7. AI at the company (internal tooling; external landscape only if opt-in)
8. Open questions / pending (drop if the user does not want it)

### Step 3 - Gather evidence (parallel subagents)

- **One subagent per repo.** Launch them in a single message so they run concurrently. Each agent: detect the default branch (`origin/HEAD`, fall back to `master`), `git fetch` (or fall back to cached `origin/<default-branch>`), analyze the window, and return ONLY structured evidence - themes (2 lines each, tied to ticket ids + commit hashes), "will trip you up" items (moved/renamed things, changed dev setup, breaking changes, deprecations) with file paths, new/removed top-level things, and a PR index. Evidence first, no prose about how the tech works.
- **Jira:** get the board's in-window sprints; scope shipped work by the team label; map done items to their epics/initiatives; derive the roster from assignees.
- **Roadmap:** read from the source the user named in Group E.
- **Domain terms / product context:** search code for the Group F terms; if absent, mark for the user to frame.
- Keep a running evidence file in a scratch dir so a long run survives context compaction.

See [references/evidence-gathering.md](references/evidence-gathering.md) for subagent prompt shapes and the Jira queries.

### Step 4 - Assemble the book

Copy [assets/book_template.html](assets/book_template.html) and fill it in. The template is one self-contained file (no external libraries or network) with: a sidebar section nav, per-section reading order, read-progress tracking in localStorage, a dark/light toggle, print-to-PDF, and evidence "chips."

Set the constants in the template's script - `JIRA_HOST`, `GH_ORG`, and `BOOK_ID`. `BOOK_ID` must be **unique per generation** (e.g. `<returner-slug>-YYYY-MM`) so a regenerated book does not inherit stale `localStorage` progress or navigate to a removed section. Wire evidence chips:
- Jira: `.chip.j` with `data-j="<KEY>"` -> `https://<your-jira-host>/browse/<KEY>`
- GitHub PR: `.chip.pr` with `data-pr="<repo>/<n>"` - the value must be `repo/number` (split on the first slash), not a full URL and not a bare number -> `https://github.com/<org>/<repo>/pull/<n>`
- Files: `.chip.file`, shown as monospace, not linked.
- If you drop sections (Group H), also update each remaining section's `navbtns` onclick targets so Back/Next point to the actual adjacent sections.

Every claim carries a chip or is inside a `pending` box. Use regular hyphens (`-`) throughout - never em or en dashes.

### Step 5 - Deliver and surface pending items

- Write the HTML into the user's workspace and open it.
- Print the full **pending / unverified** list to the chat as well as flagging it in the book, so the user can answer in one pass and you can regenerate.
- Offer to re-tune the re-entry recommendation once the person's prior focus is confirmed.

## Files

- [assets/book_template.html](assets/book_template.html) - the self-contained HTML shell to fill in.
- [references/intake-questions.md](references/intake-questions.md) - the A-H intake groups, rationale, defaults.
- [references/evidence-gathering.md](references/evidence-gathering.md) - subagent prompt shapes and Jira queries.
