# Create technical design

Internal action for `hs-sdlc-autopilot`. This is not a standalone skill and must never invoke or modify `hs-create-spec`.

## Inputs

- Read-only Jira business ticket and URL.
- Selected context-map route and verified context/code repository paths.
- Current coordinator draft when revising.
- Latest Architect findings when revising.

## Behavior

1. Read each supplied repository's agent guidance before following relevant pointers.
2. Record exact file paths and commits used as evidence, distinguishing verified facts from inferences.
3. Resolve reasonable product and technical ambiguity without asking the user. Document the chosen default, rejected alternatives, evidence, and rationale.
4. Escalate only for contradictory requirements, missing required repositories/context, unavailable verification, or no safe choice that satisfies the business outcome.
5. Write or revise `$HSCODE/.sdlc/<TICKET>/design-draft.md`. Never update Jira, modify a context/code repository, print a proposal, or wait for user approval.
6. Leave no `TBD`, `TODO`, or unresolved open question.

## Technical design template

The draft is a technical superset of the standalone `hs-create-spec` Jira structure:

```markdown
# <TICKET> Technical Design — <title>

## Source and evidence
<Jira URL, selected route, consulted files/commits, verified vs inferred facts>

## Background
<business and product context>

## Problem statement
<problem and desired outcome>

## Acceptance criteria
- [ ] <observable, testable behavior>

## Technical approach
<components and implementation direction>

## Edge cases
<boundary behavior>

## Dependencies
<systems, teams, libraries, or None>

## Out of scope
<explicit exclusions>

## Decisions and assumptions
| Decision | Choice | Alternatives | Evidence and rationale |

## Repository impact and dependency order
| Order | Repository | Role (primary/secondary) | Required changes | Depends on |

## Architecture and data flow
<components, interactions, and ownership boundaries>

## Interfaces and compatibility
<APIs, schemas, events, migrations, and compatibility constraints>

## Failure modes
<failure behavior, idempotency, and partial-delivery behavior>

## Test strategy
<repository-native scoped/full-suite and cross-repository verification>

## Rollout and rollback
<merge/deploy order, observability, and rollback boundaries>
```

Exactly one affected code repository is `primary`; it owns the canonical design and aggregate audit. List every repository that must change. Evidence-only repositories stay in Source and evidence, not the impact table.

## Architect revision loop

The Architect reviews but never edits the draft. On `revise`, consume every finding, update all affected sections, and preserve previously resolved decisions. The parent records each verdict and decides whether to review again or escalate.

## Final materialization

After approval and worktree creation, copy the approved draft unchanged to `<primary-worktree>/docs/<ticket-lower>-design.md`. Do not edit, regenerate, normalize, or copy it to secondary repositories.
