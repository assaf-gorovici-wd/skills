# Artifacts

Local state for one cwd-independent, multi-repository autopilot run:

```text
$HSCODE/.sdlc/<TICKET>/
  goal.md       # Done criteria from the approved local technical design
  context.md    # route evidence, relevant files, patterns, and risks
  design-draft.md # internal create-technical-design output and revision target
  gap.md        # current global largest gap, rewritten each measure step
  decisions.md  # append-only cross-repository decision log
  state.json    # coordinator and repository map
  plan.md       # only when a Planner ran
  retro.md
```

After Architect approval, the exact approved design is materialized at `docs/<ticket-lower>-design.md` in the primary repository worktree. No secondary or context repository receives a copy.

## Hygiene

- Never stage, commit, push, or include `.sdlc/` in a PR.
- Never add `.sdlc/` to the repo's `.gitignore`. Keeping it out of commits is the orchestrator's job, not a repo change bundled into the ticket's PR.
- Before opening or updating a PR, confirm no `.sdlc/` path appears in the staged list, the tracked list, or the PR's changed files. If it was staged, unstage it; if it was tracked, remove it from the index.
- Keep the directory on interruption, escalation, and success. It is removed only by the user, with `rm -rf .sdlc/<TICKET>`.
- Before every commit/PR, verify repository-local `.sdlc/` paths and the central `$HSCODE/.sdlc/<TICKET>/` coordinator are absent from staged, tracked, and PR file lists.
- Context repositories are always read-only. Code changes occur only inside worktrees recorded in central state.

## `state.json`

Use overall design fields plus a `repositories` object:

| Field | Meaning |
|-------|---------|
| `hscode`, `context_route`, `context_repo`, `context_commit` | Cwd-independent context resolution evidence |
| `design_draft`, `design_path`, `design_verdict` | Draft/final design paths and Architect result |
| `primary_repo` | The one repository that owns the canonical design and aggregate audit |
| `repositories.<name>.checkout`, `remote`, `role`, `dependencies` | Verified repository graph |
| `repositories.<name>.worktree`, `base`, `branch` | Fresh delivery location and branch identity |
| `repositories.<name>.scoped_test`, `full_test` | Evidence objects containing `command`, `result`, and `completed_at` |
| `repositories.<name>.last_test_failures` | Failure ids from the most recent measured test run |
| `repositories.<name>.pr_url`, `ci_state`, `janus_requested_at`, `comments_handled_at`, `audit_posted_at`, `completed_at` | Per-PR delivery milestones |
| `aggregate_audit_posted_at`, `retro_printed_at`, `completed_at` | Ticket-level completion milestones |
| `last_closer`, `gap_summary`, `last_progress_at`, `escalated`, `escalation_reason` | Global loop and escalation state |

Initialize collections to empty and optional values to null. Do not store iteration, no-progress, or design-review counters. On re-run, resume only when every recorded worktree still exists on its recorded branch and remote; otherwise escalate without creating replacements. Before measuring Done on any resumed run, clear every repository's stored scoped/full test result and completion time and rerun the required tests.

`state.json` holds no counters. Iteration, no-progress, and design-review counts come from `decisions.md`.

### Test evidence freshness

Record the command, result, and completion time for each test run. A passing result remains current only until the repository changes. After any worktree mutation, rebase, or dependent interface change, clear the affected result and completion time and rerun the required tests. Test commands are discovered from each repository's guidance, build files, and CI configuration rather than supplied to `hs-submit-pr` as parameters.

Set each milestone at the moment the thing actually happened. Do not backfill one milestone from another at the end of the run — a timestamp that was inferred rather than observed makes the record useless.

## `decisions.md`

Create it before the first dispatch. Append a row as each choice happens:

```text
<stage> | <decision> | <rationale> | <result>
```

Log at least:

- test additions, corrections, and removals;
- scoped and full suite results, and any pre-existing failure waiver;
- implementation tradeoffs and scope choices;
- retry, replan, and fallback choices;
- every PR comment accepted or rejected, with reviewer and rationale;
- anything done to a file outside the ticket's scope, and why.

Routine file reads and command execution are not decisions.

For a repository-scoped dispatch row, use `repo:<name> · iteration <n> · <closer>` (for example, `repo:purging_service · iteration 4 · implementer`). A shared dispatch uses `iteration <n> · <closer>`. Design routing/review rows use `context route` and `design review <n> · architect`. The newest aggregate audit reproduces every row; repository-scoped audits filter to shared design rows plus that repository's rows.

The audit comment's Decisions table must reproduce **every** row. An empty or placeholder table is a failed run.

### Dispatch rows drive the stop rule

Every dispatch appends exactly one row whose stage matches `[repo:<name> · ]iteration <n> · <closer>` and whose result ends with a compact evidence snapshot — AC coverage, failing test count, CI state, open review threads:

```text
repo:purging_service · iteration 7 · implementer | Narrow the cell filter to numeric ids | Test asserts shape, not value | AC 4/5, 1 failing, CI red, 0 threads
```

Both limits are then read from the log rather than from memory:

- **Total iterations** — the highest `<n>` present. Escalate at 25.
- **No progress** — the last three dispatch rows carrying identical evidence snapshots. Escalate on the third.

This is why the counters were removed. A stored counter is a cache of something the log already records, and an orchestrator that loses context mid-run will keep appending rows correctly — appending is tied to doing the work — while silently failing to increment a number that lives somewhere else.

### Recovery

`decisions.md` doubles as the run's recovery map, and it is the artifact most likely to outlive the orchestrator's memory of writing it. After compaction or an interrupted run, reconstruct position from this file plus `git log` rather than from recollection: a gap whose closing row is present is closed, and its commits exist in git whether or not you remember making them.

Every row must therefore be specific enough to act on months later — name the file, the failure id, the reviewer, or the commit, not just the shape of the choice.

### Dispatch subscription

When dispatching a closer, include the `decisions.md` rows that constrain its work alongside the gap and the artifact paths. A closer with a fresh context window cannot see what has already been settled, and will otherwise re-decide it differently. Pass paths rather than pasted file contents, and never pass the run's accumulated history.

## Test scope contract

| When | What to run |
|------|-------------|
| Every measure step | **Scoped suite** — ticket-relevant tests only: paths from `context.md` and `plan.md`, plus tests added or modified on the branch |
| Once, immediately before the PR (Done criterion 5) | **Full suite** — the repository-native command discovered from guidance/build/CI context |

Apply this contract independently to every changed repository. The design records the discovered commands. Record each pass with its command, result, and completion time. Run the full suite after the final repository change and immediately before creating or updating its PR. If that repository changes afterward, rerun the full suite. A cross-repository interface change also requires every dependent repository to rerun its scoped suite before measuring Done.

Pre-existing full-suite failures are acceptable only when all three hold:

1. They reproduce on a clean base branch (`origin/main` or `origin/master`) without this change.
2. They are recorded in `gap.md` and in a `decisions.md` row — failure ids, "pre-existing on base", and the evidence command.
3. This branch introduced no new failures.

Otherwise a full-suite failure is a real gap. Scoped green is never sufficient on its own.

## PR audit comment

Posted once per run, after final CI is green, as a PR-level issue comment.

A re-run that closes new review comments posts a **fresh** comment carrying every `decisions.md` row, including the earlier ones. Do not edit the previous comment and do not post a partial table — the newest comment is always the complete record.

```markdown
## SDLC Autopilot Report

### Outcome
<delivered scope, PR/CI status>

### High-level steps
1. <context and plan>
2. <tests and implementation>
3. <verification and PR>
4. <review handling>

### Decisions
| Stage | Decision | Rationale | Result |
|-------|----------|-----------|--------|
<every decisions.md row, including every accepted or rejected review comment>

### Verification
- Tests: scoped <command + result>; full <command + result>; pre-existing waivers if any
- CI: <checks/result>
- Review: <handled counts>
```

Set `audit_posted_at` only after the post succeeds **with** a non-empty Decisions table. If posting fails, preserve state and escalate.

### Coordinated PR audits

Post one scoped report on every affected PR containing shared design decisions, that repository's implementation/review decisions, its tests, CI, and dependencies. After all scoped reports succeed, post an aggregate report on the primary PR containing the complete decision log, all PR URLs/states, merge order, per-repository verification, and review outcomes. Never infer aggregate completion from the primary PR alone.

## `retro.md`

Written after the audit comment succeeds, then printed in the chat handoff. Set `retro_printed_at`.

Inputs are read-only: `goal.md`, `decisions.md`, `gap.md`, `state.json`, `context.md`, `plan.md`, the audit comment, and what slowed or nearly stopped the run. Do not ask the user questions and do not change production code in this step.

**Never post or attach the retrospective to GitHub, the PR, or Jira.** It is a chat-only artifact.

```markdown
## SDLC Autopilot Retrospective

**Ticket:** <TICKET> · **PR:** <url> · **Outcome:** <success | escalated | missing-inputs>

### What went well
- <1–3 bullets>

### Friction
- <concrete moments: stops, revises, waivers, tool failures, long dispatches>

### 1. Autopilot improvements
| Priority | Suggestion | Evidence from this run |
|----------|------------|------------------------|
| P1/P2/P3 | <actionable skill change> | <decision / gap / failure> |

### 2. Repo / Jira improvements
| Priority | Suggestion | Evidence from this run |
|----------|------------|------------------------|
| P1/P2/P3 | <actionable repo or Jira change> | <decision / gap / failure> |

### Do not
- Re-litigate accepted or rejected review comments unless they reveal a systemic gap.
- Propose rewriting the shipped feature.
```

At most 5 rows per table. Prefer specific, implementable items over general advice.
