# Design review checklist (HS template)

Use when reviewing a technical design document. Skip sections that do not apply; note intentional omissions.

## Metadata

- [ ] Summary states what is designed, key constraints, and explicit out-of-scope
- [ ] Owner and collaborators identified
- [ ] Table of contents matches actual sections

## 1. Background

- [ ] Terminology defined where non-obvious
- [ ] Current state is **descriptive only** (no solution leakage)
- [ ] Clear list of what the system does **not** do today
- [ ] Downstream dependencies listed with interfaces
- [ ] Motivation links to problem / ticket / spec

## 2. Target architecture

- [ ] High-level diagram (ASCII acceptable)
- [ ] Integration with existing architecture explained in prose

## 3. Gap analysis

- [ ] Table with IDs G1, G2, …
- [ ] Columns: gap, current, required, proposed solution (with section refs)
- [ ] Every gap addressed later in the doc or marked deferred with rationale

## 4. Data model

- [ ] New/changed fields shown explicitly (existing vs new)
- [ ] Enums / state machines documented with transitions

## 5+. Solution steps

- [ ] Each major step has interface sketch, problem statement, batching, completion tracking
- [ ] Options named consistently (Option A / B) if multiple approaches exist

## Orchestration

- [ ] End-to-end sequence diagram with named API/function calls

## Execution strategy

- [ ] At least two strategies compared (sync/async, Celery/Argo, etc.)
- [ ] Recommendation stated with rationale

## Error handling & retries

- [ ] Failure modes per stage
- [ ] Retry, timeout, idempotency, status-update pattern

## Scalability / performance

- [ ] Bottlenecks and parallelism limits
- [ ] Rough throughput or timing at max scale

## API & affected components

- [ ] External API contract changes called out (prefer none)
- [ ] Affected services/components listed with concrete change bullets

## Tradeoffs

- [ ] Tables T1, T2, … with Recommendation row
- [ ] Same options as gap analysis / solution sections

## Open questions

- [ ] Q1, Q2, … with Impact and **Proposed Default** for each
- [ ] No blocking questions left without a default assumption

## Testing & QA

- [ ] Test types (unit, integration) and account/config coverage
- [ ] Local vs prod verification steps

## Monitoring & logging

- [ ] Metrics/logs to add; rollback triggers tied to observability

## Rollout & rollback

- [ ] Deployment order and gradual rollout if relevant
- [ ] Rollback steps and downtime expectations

## Related documents

- [ ] Links to Confluence, specs, runbooks

## Implementation plan (if present)

- [ ] Appears **after** decisions — not in first draft unless user requested placeholder
- [ ] Tasks in 4.5h increments, repo column, dependencies, independently testable

## Cross-cutting consistency checks

- [ ] Option A/B names identical in gaps, tradeoffs, orchestration, and open questions
- [ ] Field names match between data model and pseudocode
- [ ] No premature complexity (circuit breakers, partial success) before v1 need is stated
- [ ] Assumptions (ID format, batch independence, uniqueness) validated or marked as open questions
