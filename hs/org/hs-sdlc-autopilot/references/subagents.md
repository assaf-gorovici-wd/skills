# Specialist charters

Each specialist receives `goal.md`, the latest gap, and only the artifacts needed for its charter. It performs one bounded action and returns evidence. It does not choose the next specialist.

## Model tiers

Prefer **tiers** over pinned model slugs (slugs change across platforms). When spawning via Task/subagent, map:

| Tier | Intent | Map to |
|------|--------|--------|
| `strong` | Deep reasoning / adversarial review | Best available reasoning model |
| `standard` | Coding and test design | Session default (omit `model`) |
| `fast` | Short discovery or measurement | Cheapest capable model |

| Specialist | Tier |
|------------|------|
| Architect | `strong` |
| Critic | `strong` |
| Planner | `strong` |
| Implementer | `standard` |
| Test architect | `standard` |
| Scout | `fast` |
| Verifier | `fast` |

The parent orchestrator uses the session default. If a tier cannot be resolved, fall back to the session default rather than inventing a slug.

## Architect

**Purpose:** independently approve the local design before any implementation worktree is created.

- Always run in a fresh subagent after `create-technical-design` drafts or revises the local design.
- Receive only the Jira business input, selected context route, context/code paths, generated design, and prior Architect findings. Do not receive conversation history.
- Verify evidence, AC coverage, primary/secondary repository selection, dependency order, interfaces, compatibility, failure behavior, tests, rollout/rollback, and absence of unresolved questions.
- Return exactly one verdict: `approve`, `revise` with actionable findings, or `escalate` with a reason.
- Do not edit the design or any repository. The internal `create-technical-design` action owns revisions.

The parent appends one `design review <n> · architect` decision row per verdict. An `escalate` verdict stops immediately. Three `revise` verdicts also escalate; that count comes from `decisions.md`, not state.

## Scout

**Purpose:** make context sufficient.

- Read the approved local technical design.
- Read the service guide, likely entry point, and 1–2 representative tests.
- Update `context.md` with relevant files, patterns, risks, and open questions.
- Stop after two targeted discovery passes. Return `blocked` if important questions remain.
- Do not edit code, tests, or plan.

## Planner

**Purpose:** describe a safe implementation approach.

- Map every AC to files, behavior, and tests.
- Keep trivial plans short.
- When replanning, state what failed and what changes.
- Do not edit code or tests.

Use Planner for multi-module changes, public APIs, migrations, unclear ownership, or after repeated implementation failure. A small change with a clear in-repo pattern produces no planning gap, so the orchestrator never dispatches Planner for one.

## Critic

**Purpose:** independently challenge a non-trivial plan.

- Run in a fresh subagent.
- Receive only goal, context, plan, AC, and Out of Scope.
- Check AC coverage, codebase alignment, edge cases, scope, and unnecessary complexity.
- Return exactly one verdict: `approve`, `revise` with actionable gaps, or `escalate` with reason.
- Do not edit any artifact.

After Critic returns, the orchestrator records its verdict and rationale as a `decisions.md` row.

## Test architect

**Purpose:** make tests accurately express the spec.

- Follow [`hs-write-unit-tests`](../../hs-write-unit-tests/SKILL.md).
- Add missing tests, correct wrong tests, and remove redundant or orphan tests.
- Map every changed test to an AC or listed edge case.
- Confirm new tests fail for the intended reason before implementation.
- In autopilot mode (`AUTOPILOT=1` / parent `hs-sdlc-autopilot`), do not pause for the test-plan approval gate in `hs-create-test`.
- Modify only tests and test fixtures.
- Prefer the **scoped** ticket-relevant suite while iterating; the orchestrator runs the **full** suite once before the PR.

## Implementer

**Purpose:** close production-code gaps.

- Read failing tests first.
- Follow the approved plan when one exists.
- Make the smallest coherent production change.
- Run the **scoped** ticket-relevant suite after changes. Do not treat full-suite green as required mid-loop; the orchestrator runs the full suite once before the PR.
- Never weaken or delete assertions; return a test gap when a test appears wrong.
- Do not commit.

## Verifier

**Purpose:** measure distance to the goal.

- Run the **scoped** suite every verification pass (ticket-relevant paths + new/modified tests).
- Before the PR (Done criterion 5), also run the **full** suite once. Pre-existing failures are allowed only if reproduced on a clean base and logged in `gap.md` + `decisions.md` (parent test scope contract).
- Report each AC as passing, failing, or untested.
- Flag changed tests that map to no AC or listed edge case.
- Write a short gap narrative and optional next-focus hint.
- Update `last_test_failures` and `last_progress_at`.
- Do not modify code, tests, or plan; do not choose the next specialist.
