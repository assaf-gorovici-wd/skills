---
name: hs-sdlc-autopilot
description: SDLC orchestrator — turn a business-language Jira ticket into an Architect-approved local technical design and autonomously deliver coordinated PRs across every affected repository.
disable-model-invocation: true
---

# hs-sdlc-autopilot

```text
/hs-sdlc-autopilot HSDEV-123
```

Normalize the only argument to a ticket id (`HSDEV-48407-enforce-login` → `HSDEV-48407`). Reject options and extra arguments. The invocation directory is irrelevant: repository resolution starts from `$HSCODE` and [references/context-map.md](references/context-map.md).

One loop runs the whole delivery: name the largest gap to done, dispatch exactly one closer, measure, repeat. There is one global gap across all repositories and exactly one closer per iteration. Gaps **inside the code** are closed by subagents ([§3](#3-subagents-expertise)). Technical-design gaps are closed by the internal [`create-technical-design`](#create-technical-design) action. Delivery-pipeline gaps are closed by sub-skills ([§4](#4-internal-action-and-sub-skills)). There is no alternate single-repository or Jira-spec behavior.

## 1. Goal

### Required inputs

The fail-closed preflight in [§5](#5-workflow) is the only input gate. Jira may contain business/product language only and may lack Acceptance Criteria. Jira and context repositories remain read-only throughout the run.

### Done

1. An Architect-approved canonical design exists in the primary repository and matches the approved coordinator draft.
2. A ticket worktree and branch exist for every affected repository.
3. Every design AC has a meaningful passing test.
4. No changed test is unrelated to an AC or a listed edge case.
5. Scoped and full suites are green in every changed repository, with any pre-existing failures documented.
6. One cross-linked PR per changed repository is open, CI is green, and dependency/merge order is stated.
7. Janus review was requested on every PR, and every actionable comment was accepted or rejected with a reply posted—established from each PR's unresolved-thread list.
8. Every PR has a repository-scoped audit; the primary PR also has the complete cross-repository audit.
9. One aggregate retrospective is written to central `retro.md` and printed in chat.

Measure every criterion from tool output — test results, CI checks, the PR's thread list. A closer's report that it finished is a claim to verify, never a result to record.

### Authority

Invoking `/hs-sdlc-autopilot` is standing authorization, for every affected ticket worktree, to create branches, write the canonical design, commit, push, open and update PRs, request Janus, accept or reject review comments, reply on PRs, and post audit comments.

Never ask for approval on any of those. Record the choice as a `decisions.md` row instead. This standing authorization replaces confirmation gates defined by the invoked SDLC skills, but it never overrides system, developer, or repository instructions. When a governing instruction forbids a required remote mutation, preserve state and hand off exact commands as an external-action blocker.

Stop only for missing required inputs, the [stop rule](#stop-rule), contradictory requirements, or missing evidence needed to make a safe autonomous design decision.

## 2. Loop process

One iteration:

1. **Measure** — run the scoped suite, compare the result against Done, and write `gap.md`.
2. **Name** the single largest remaining gap in one sentence.
3. **Dispatch** exactly one closer whose charter matches that gap.
4. **Record** — append a `decisions.md` row and update `state.json`.
5. Repeat.

The orchestrator names gaps and picks closers. Closers never pick the next closer.

Keep steps 2 and 3 in separate turns. Write the gap to `gap.md` in plain prose and stop there — do not draft the dispatch in the same turn that diagnoses. Then build the dispatch payload by reading back what you wrote. One turn asked to both diagnose and draft splits its attention and does neither well; separating them improves both, even though the same model performs both.

### Gap → closer

| Gap | Closer |
|-----|--------|
| Local technical design missing or needs revision | `create-technical-design` |
| Local design not independently approved | Architect |
| Context insufficient | Scout |
| Approach unclear or crosses meaningful boundaries | Planner |
| Non-trivial plan not independently reviewed | Critic |
| Tests missing, wrong, or redundant | Test architect |
| Production behavior missing or incorrect | Implementer |
| Evidence stale | Verifier |
| Affected repository has no ticket branch/worktree | `hs-start-ticket` |
| Affected repository has no PR, or CI is not green | `hs-submit-pr` |
| Affected repository has unresolved actionable review comments | `hs-handle-comments` |

### Non-deterministic loops

These four cannot terminate on a step count. Each ends on a signal, not a schedule.

| Loop | Waits on | Ends when | Give up after |
|------|----------|-----------|---------------|
| Gap loop | its own dispatches | every Done criterion holds | the stop rule below |
| CI | the remote runner for the active repository | all required checks conclude | 30 minutes per PR |
| Janus review | `janus-review-agent-hirescore-wd` | **that reviewer** submits a review or posts a terminal summary | 30 minutes per PR |
| Review threads | any reviewer on the active PR | no unresolved actionable thread on two consecutive polls 5 minutes apart | 10 minutes after that PR's last thread change |

Poll every 60 seconds. The stop rule counts iterations, and a blocking wait is not an iteration — so each external wait carries its own bound, or a hung runner would stall the loop forever without any iteration completing. Reaching a bound is an escalation, never a pass: the Done criterion it was waiting on stays open.

Two signals are routinely mistaken for terminal ones and are not:

- A progress checklist, an “in progress” comment, or a queued/running check is **not** a terminal Janus signal.
- A comment from anyone other than the Janus reviewer is **not** a Janus signal. It is an unresolved actionable thread — a separate gap, closed by `hs-handle-comments`.

Never report review as handled on the strength of a bot summary alone while an unresolved actionable thread is open.

### When a dispatch does not close its gap

Never re-dispatch the same closer on the same gap unchanged. A repeat attempt succeeds far less often than the first one did, and identical retries are how a loop burns its whole budget without moving. Change exactly one thing first: supply the context that was missing, narrow the gap, or hand it to a different closer. When none of those apply, escalate rather than trying again.

### Stop rule

One rule governs every loop above. Read both limits from the dispatch rows in `decisions.md` rather than from a stored counter — every dispatch appends a row carrying its iteration number and evidence snapshot, so the log answers both questions and cannot drift out of sync the way a counter does. Escalate when any holds:

- The last three dispatch rows carry the same evidence — no change in AC coverage, test failures, CI state, review state, or changed files.
- The highest iteration number in the log reaches 25.
- Closing the gap would require changing an approved AC.

On escalation: set `escalated` and `escalation_reason`, keep `$HSCODE/.sdlc/<TICKET>/`, and print what to fix.

## 3. Subagents expertise

| Subagent | Expertise |
|----------|-----------|
| Architect | Independently approving or rejecting a generated local design before implementation |
| Scout | Locating the relevant files, patterns, and risks; making context sufficient |
| Planner | Mapping every AC to files, behavior, and tests before code is written |
| Critic | Independently challenging a plan from goal, context, and AC alone |
| Test architect | Making tests express the spec, and fail for the intended reason first |
| Implementer | The smallest coherent production change that turns failing tests green |
| Verifier | Measuring distance to Done and reporting each AC as passing, failing, or untested |

Charters and model tiers: [`references/subagents.md`](references/subagents.md).

Each subagent starts with a fresh context window and sees nothing of this session. Construct its prompt from four things and nothing else: `goal.md`, the named gap, the artifact paths its charter needs, and **the `decisions.md` rows that constrain its work**. Passing the decisions matters as much as passing the task — a subagent that does not know which tradeoffs are already settled will re-make them differently, and two closers acting on conflicting assumptions is the main cost of keeping them isolated.

Hand artifacts over as paths, not pasted text, and never paste the run's accumulated history into a dispatch.

Dispatch a subagent only when its expertise matches the named gap. A small, well-patterned change reaches green through Scout, Test architect, Implementer, and Verifier without ever producing a planning gap — so Planner and Critic simply never run. The Critic always runs in a fresh subagent.

## 4. Internal action and sub-skills

### `create-technical-design`

This is an internal autopilot action, not a separate skill and not `hs-create-spec`. Read and follow its full drafting, revision, template, and materialization contract in [references/create-technical-design.md](references/create-technical-design.md) whenever it is the selected closer.

### Sub-skills

| Sub-skill | Gap it closes | Owns end-to-end |
|-----------|---------------|-----------------|
| [`hs-start-ticket`](../hs-start-ticket/SKILL.md) | No ticket branch/worktree | Branch/worktree creation and approved technical-design context load |
| [`hs-submit-pr`](../hs-submit-pr/SKILL.md) | No PR, or CI not green | Per-repository commit grouping, repository-native tests, push, PR create/update, CI repair, and **all Janus request mechanics** |
| [`hs-handle-comments`](../hs-handle-comments/SKILL.md) | Unresolved actionable review comments | Triage, accept/reject, fixes, and replies |

Invoke every sub-skill with **`AUTOPILOT=1`**. Each one defines what it skips in that mode. Under `AUTOPILOT=1`, `hs-handle-comments` has exactly two outcomes per actionable comment: **accept** or **reject**, never `skip`.

Not steps in this workflow:

- [`hs-create-spec`](../hs-create-spec/SKILL.md) — this remains the interactive Jira-writing workflow and is never invoked by autopilot.
- [`hs-create-test`](../hs-create-test/SKILL.md) — reached through the Test architect.
- [`hs-write-unit-tests`](../hs-write-unit-tests/SKILL.md) — the testing standard the Test architect follows.

## 5. Workflow

Jira may contain only business/product language and may lack AC. Jira is read-only for the entire run.

### Fail-closed preflight

Before writing state or creating a worktree:

1. Require Jira MCP, `git`, `gh`, and an absolute existing `$HSCODE`.
2. Fetch the ticket and capture its full metadata, summary, description, parent links, and ownership fields.
3. Read [references/context-map.md](references/context-map.md). Select one credible route using Jira metadata first and ticket language second. Log all credible candidates and the autonomous choice.
4. Verify the mapped context checkout and origin. Do not clone, fetch, pull, switch, or write it.
5. Follow its agent guidance and relevant system pointers. Verify every pointed-to code repository already exists below `$HSCODE`; list all missing/ambiguous clones and stop together.
6. Require at least one candidate code repository with discoverable automated verification from its agent guidance, README, build files, or CI configuration. The approved design may add affected repositories, but every added repo must pass the same checks before worktrees are created.

Missing any prerequisite: print the complete list, write nothing, and stop. Do not ask the user or silently use the invocation directory.

### Coordinator and design review

Use `$HSCODE/.sdlc/<TICKET>/` for all local run state. On a fresh run, fail if that directory, any planned `$HSCODE/.worktrees/<TICKET>/<repo>` path, or any planned local/remote ticket branch already exists. On re-run, resume only the exact state/worktrees already recorded; never adopt an unrecorded branch.

1. Create `decisions.md`, `context.md`, and initial `state.json`; record route evidence and context commit.
2. Run the internal `create-technical-design` action against the ticket and verified context roots.
3. Dispatch a fresh strong-tier Architect using [references/subagents.md](references/subagents.md). Append its exact verdict as `design review <n> · architect`.
4. On `revise`, run `create-technical-design` with the findings and review again. Three `revise` verdict rows escalate. On `escalate`, stop immediately regardless of review count.
5. On `approve`, verify the draft names exactly one primary repository, every affected repository, a dependency order, and repository-native verification. Verify all repositories/remotes before continuing.

Business and technical ambiguities are decisions, not prompts: choose the safest option that satisfies the business outcome and document alternatives/evidence. Conflicting requirements or missing evidence needed for a safe choice are escalation conditions.

### Fresh worktrees and canonical design

For every affected repository, invoke `hs-start-ticket` from its base clone with `AUTOPILOT=1`, the approved draft as `SPEC_FILE`, and `WORKTREE_PATH=$HSCODE/.worktrees/<TICKET>/<repo>`.

Each invocation creates a new `<TICKET>-<slug>` branch from the existing `origin/main` or `origin/master`. It never changes the base clone and never fetches/pulls. Record checkout, remote, role, dependencies, base, branch, and worktree before the next repo.

After all worktrees exist, run `create-technical-design` in final-materialization mode to copy the approved coordinator draft unchanged to `<primary-worktree>/docs/<ticket-lower>-design.md`. Do not edit or regenerate the design during materialization. Delete no draft/state; secondary repos receive no design copy.

Build `goal.md` from the local design AC. From this point, `SPEC_FILE` means the canonical primary-repo design path.

### Global implementation loop

Maintain one repository dependency graph and one largest-gap loop:

- Measure scoped tests, changed files, CI, and review state per repository. Record each test command, result, and completion time; clear the result and rerun after any relevant mutation.
- Name one global largest gap, including its repository, in `gap.md`; dispatch exactly one matching closer.
- Prefix decision stages with `repo:<name>`. Pass the canonical design plus only that repo's relevant artifacts and constraining decisions.
- Respect dependency order for incompatible interface changes. An interface change invalidates evidence in every dependent repository; reopen their verification gaps.
- Run each changed repository's full suite once immediately before its PR. A failure is waivable only when reproduced on that repository's clean base and logged.
- The stop rule remains global. Evidence snapshots include per-repository AC/test/CI/thread state, so unchanged work in another repo cannot masquerade as progress.

### Coordinated submission, review, and audit

Invoke `hs-submit-pr` once from each affected worktree with `AUTOPILOT=1`, canonical `SPEC_FILE`, and central `COORDINATOR_STATE`. The sub-skill discovers and runs the repository's native tests from repository context.

1. Open/update all PRs and record URLs. PR bodies name the primary design, all affected repos, and dependency/merge order.
2. Refresh every PR body after all URLs exist; no `pending` link may remain.
3. Monitor CI and request Janus independently per PR. One green PR never satisfies another.
4. Poll and handle actionable comments per PR. If a fix changes a cross-repo interface, reopen dependent test/CI gaps before replying that delivery is complete.
5. Post a repository-scoped audit on every PR. Then post the complete decision log, all PR/CI/review states, verification, and merge order as an aggregate audit on the primary PR.
6. Write one aggregate retrospective to central `retro.md` and print it in chat. Never post it to Jira or any PR.

Partial failure preserves central state, worktrees, branches, and already-open PRs. Never close PRs or roll back other repositories automatically. Re-running the same command resumes from measured state.

## Artifacts

Use `$HSCODE/.sdlc/<TICKET>/` and the recorded per-repository worktrees. Layout, state contracts, test scope, and audit/retro templates: [`references/artifacts.md`](references/artifacts.md).

Create `decisions.md` before the first dispatch and append to it as choices happen. The audit comment's Decisions table must reproduce every row; an empty one is a failed run.

`decisions.md` is also the recovery map. Conversation memory does not survive compaction, so after any context loss read it and `git log` and trust them over your own recollection — work they record is done, and re-dispatching a closer for a gap already closed is the most expensive mistake available here.

The central `.sdlc/` directory is local state. Never stage, commit, or include it in a PR, and never add it to `.gitignore`. If state already exists for the ticket, resume only the worktrees and branches recorded there; the loop is idempotent.

State is retained after success. Remove it only when it is no longer needed.

## Handoff

Success names every PR and merge order, identifies the primary canonical design, reports retained coordinator/worktrees, and prints the aggregate retrospective. If new review comments arrive, re-run `/hs-sdlc-autopilot <TICKET>`; the same global loop resumes and reopens the relevant repository gap.

Escalation:

> Autopilot stopped at iteration N: `<reason>`. Local state and all worktrees/PRs were preserved. Fix the blocker and re-run `/hs-sdlc-autopilot <TICKET>`.

Missing inputs:

> Autopilot cannot start `<TICKET>`: `<missing inputs>`. Nothing was written. Restore the required local context/repository/tooling, then re-run.
