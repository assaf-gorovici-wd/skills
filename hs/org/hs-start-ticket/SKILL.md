---
name: hs-start-ticket
description: SDLC step 2 — create a feature branch for a Jira ticket and load its spec.
disable-model-invocation: true
---

# hs-start-ticket

Start work on a Jira ticket: resolve the ticket, confirm with the user, create a feature branch, then load any approved spec context. **Step 2** of the SDLC lifecycle.

> The branch-creation script (`scripts/create_branch.py`) is relative to this skill's install dir (e.g. `~/.claude/skills/hs-start-ticket/scripts/` or `~/.cursor/skills/hs-start-ticket/scripts/`). Prefix with that absolute path when invoking from the target repo's cwd. Standalone context comes from Jira; `hs-sdlc-autopilot` always supplies its approved local technical design.

## AUTOPILOT mode

When the parent is `hs-sdlc-autopilot` or the invoker sets **`AUTOPILOT=1`**, it supplies all values below:

```text
AUTOPILOT=1
SPEC_FILE=<absolute approved design path>
WORKTREE_PATH=<absolute new worktree path>
```

- Skip Step 1 ticket confirmation wait — the CLI ticket ID is authoritative.
- Skip Step 2 “ask for explicit user confirmation” before `create_branch.py` — create the branch immediately.
- Skip Step 4 handoff prompt that waits for the user; print the context summary and return to the parent.
- `SPEC_FILE` replaces the Jira description as the canonical spec. Jira remains read-only and may lack Acceptance Criteria.
- Require `SPEC_FILE` to exist, be absolute, and contain non-empty `## Acceptance criteria` and `## Repository impact and dependency order` sections. Stop without prompting if validation fails.
- Require `WORKTREE_PATH` to be absolute and absent. Invoke the installed script from the affected repository's base clone:

  ```bash
  python <skill-install-dir>/scripts/create_branch.py \
    "<Jira Ticket ID>" "<Jira Ticket title>" \
    --worktree "$WORKTREE_PATH"
  ```

- The script uses the existing `origin/main` or `origin/master` ref. It never switches the base clone and never fetches, pulls, reuses, or resets an existing branch/worktree.
- Return the branch and worktree path to the parent. The parent records them in central state. A resumed run reuses only the exact recorded worktree and does not invoke branch creation again.
- Run Step 3 against `SPEC_FILE`, not Jira, and include repository role/dependencies in the context summary.

Standalone `/hs-start-ticket` keeps all confirmation gates below.

## When to Use

- User says `/hs-start-ticket HSDEV-123`, `/hs-start-ticket`, "work on a ticket", or "work on PROJ-123"
- User wants to start work on an assigned Jira issue

---

## Step 1 — Resolve the ticket

### If the user provides a ticket ID (e.g. `HSDEV-123`)

1. Use Jira MCP `jira_get_issue` to fetch the ticket by ID.
2. Display the ticket info (ID, title, summary, status, assignee) for confirmation.

### If the user does NOT provide a ticket ID

1. Use Jira MCP `jira_search` with JQL `assignee = currentUser()`. Optionally filter by status (e.g. `In Progress`, `To Do`) or project.
2. Display a short list (ID, title, status) for the user to pick.
3. Once the user picks one or gives an ID, fetch full details and display them (ID, title, summary, status, assignee).

Wait for the user to confirm the chosen ticket before continuing.

---

## Step 2 — Create the branch

After the ticket is confirmed, ask for explicit user confirmation, then run (AUTOPILOT uses the worktree command above instead):

```bash
python scripts/create_branch.py "<Jira Ticket ID>" "<Jira Ticket title>"
```

This script switches to main/master, pulls latest, and creates a branch with a short slug (max 4 words). It prints the branch name on success or an error message on failure — stop and report if it exits non-zero.

---

## Step 3 — Load the spec

In standalone mode, re-use the ticket description fetched in Step 1 (or re-fetch via jira-ghe MCP `getTicketDetails` if it was discarded). In AUTOPILOT mode, read `SPEC_FILE` instead and do not require or write Jira AC.

In Jira mode only, look for these section headers in the description:

- `**Problem Statement:**`
- `**Acceptance Criteria:**`
- `**Technical Approach:**`
- `**Edge Cases:**` (optional)
- `**Out of Scope:**` (optional)

In AUTOPILOT mode, read `## Background`, `## Problem statement`, `## Acceptance criteria`, `## Technical approach`, `## Decisions and assumptions`, `## Repository impact and dependency order`, `## Test strategy`, and `## Out of scope` from `SPEC_FILE`. After the required-section validation succeeds, continue directly to Step 4; never evaluate the Jira description or enter the prompt below.

In Jira mode, if the description contains a `**Acceptance Criteria:**` section with at least one item:

- Extract and display the Problem Statement, Acceptance Criteria, and Technical Approach sections.

In Jira mode, if the description is empty, vague, or has no `**Acceptance Criteria:**` section, warn:

> "The Jira ticket has no clear spec (no Acceptance Criteria section). Recommended: run `/hs-create-spec <ticket-id>` to sharpen the ticket before starting. Continue without one? (yes/no)"

If yes, continue. If no, stop.

---

## Step 4 — Summarize context and confirm handoff

Print a concise context summary:

```
=== Context for <ticket-id> ===
Branch: <branch-name>
Worktree: <path, AUTOPILOT only>
Spec source: <Jira URL | absolute local design path>
Repository role: <primary | secondary, AUTOPILOT only>
Depends on: <repositories | none, AUTOPILOT only>

Acceptance Criteria:
  1. <AC1>
  2. <AC2>
  ...

Technical Approach:
  - <point 1>
  - <point 2>
```

Then:

> "Branch `<branch-name>` is ready. Next: trigger `/hs-create-test` to scaffold the test suite (TDD), or begin implementation directly."
