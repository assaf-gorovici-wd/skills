# HiredScore design document — full template (reference)

This file is the **complete section-by-section skeleton** agents should follow when drafting a design doc. It aligns with the [HS Infrastructure Design Template](https://confluence.workday.com/display/HSINFRA/Design+Template).

Copy and adapt: replace `N`, section counts, and placeholders to match the feature. Skip sections that do not apply; **preserve numbering** where the template says to.

---

# Design: [Working Title]

## Summary

- What is being designed (2-3 sentences)
- Key constraint (e.g., "up to 10,000 items per request")
- Scope: what this covers and what it does NOT cover

### Owner

Who is responsible for coordinating this document.

### Collaborators

Who makes the decision (team/person). Who needs to be notified.

---

## Table of Contents

(auto-generated numbered links to all sections)

---

## 1. Background

### Terminology

Abbreviations and domain-specific terms (if relevant).

### Description (Current State)

- Describe the ecosystem and current workflow step by step
- List what the service does NOT do (gaps that motivate this design)

### Existing downstream services

- Describe each external dependency, its interface, and what it accepts

### Motivation

- Describe the problem and why this change is needed
- Link to the tech spec or other requirements

---

## 2. Target Architecture (High Level Design)

- High-level ASCII diagram showing the end-to-end flow
- One paragraph explaining how the solution integrates with the current architecture

---

## 3. Gap Analysis

| # | Gap | Current | Required | Proposed Solution |
|---|-----|---------|----------|-------------------|
| G1 | ... | ... | ... | Brief solution + link to deeper section |

- Each gap gets a unique ID (G1, G2, ...)
- "Proposed Solution" references the section where details live

---

## 4. Data Model Updates

### Updated document structure

Show the full document as an annotated Python dict or JSON:

- Separate existing fields from new fields with comments
- Include the status enum with state flow diagram

### New enums / types

Show as Python code with the state transition described in text.

---

## 5-N. Solution Steps (Design)

One section per major step (e.g., "Step 1: Purge Execution", "Step 2: Re-Export"). Each section includes:

- Interface / client code snippet
- The problem being solved
- Options (if multiple valid approaches exist)
- Batching / chunking strategy
- Completion tracking approach

---

## N+1. End-to-End Orchestration

- ASCII sequence diagram showing all actors and message flow
- Label each message with the function/API call name

---

## N+2. Execution Strategy Options (Design Decisions)

- Present at least two strategies (e.g., sync vs async, Celery vs Argo Workflow)
- Use a comparison table or prose with Pros/Cons
- State which is recommended and why

---

## N+3. Error Handling & Retries

- Table or list of error scenarios per stage
- Retry strategy (backoff, max attempts, timeout)
- Idempotency approach
- Status update pattern (pseudocode for the update function)

---

## N+4. Scalability / Performance

- Bottleneck analysis per stage
- Parallelism strategy (batch sizes, concurrency limits)
- Rate limiting for external calls
- Estimated throughput / timing for max-scale input
- Impact on internal resources (memory, DB, CPU) and external systems

---

## N+5. API & Client Interactions (Affected Components)

- Whether existing API contracts change (usually they should not)
- New internal clients needed (table: Client | Source | Purpose)
- List affected components with brief description of changes (3-4 bullets each)
- Future endpoints to consider (out of scope but noted)

---

## N+6. Tradeoffs

Present each tradeoff as a named comparison table:

| | Option A: ... | Option B: ... |
|---|---|---|
| **Implementation** | ... | ... |
| **Scope of changes** | ... | ... |
| **Risk** | ... | ... |
| **Complexity** | ... | ... |
| **Recommendation** | Selected / Not selected | ... |

- Name tradeoffs T1, T2, ...
- Always include a Recommendation row

---

## N+7. Open Questions

| # | Question | Impact | Proposed Default |
|---|----------|--------|------------------|
| Q1 | ... | ... | ... |

- Each question gets a unique ID (Q1, Q2, ...)
- "Proposed Default" is what to assume if no decision is made

---

## N+8. Testing Strategy

- General testing suite required (integration tests, unit tests)
- Don't get too technical with use cases at this stage

---

## N+9. Quality Assurance

- Local and production verifications
- How does the solution work across different accounts / configurations?
- Any migration needed?

---

## N+10. Monitoring and Logging

- What metrics should be added or monitored
- When would we want to rollback (based on which metrics / logs?)

---

## N+11. Rollout / Deployment Plan

- Deployment steps, environment order, gradual rollout
- Impact on developer experience or local environment

---

## N+12. Rollback Plan

- How to rollback this change
- Will there be downtime?

---

## Related Documents

| Document | Link |
|----------|------|
| ... | [Confluence](...) |

---

## Implementation Plan (append after decisions)

Add **only after** open questions are resolved and option decisions are finalized. Do **not** include in the initial draft unless the user explicitly wants a placeholder.

### Prerequisites

- List all decisions that were made (reference resolved Open Questions)
- State which options were selected

### Task Dependency Graph

- ASCII diagram showing task dependencies

### Task Details

For each task:

**Task N: [Task title]**

- **Repo**: Which repository this task belongs to
- **Goal**: One sentence
- **Scope**: Bullet list of what to implement
- **Files**: New or modified files
- **Tests**: What to test and how
- **Estimated effort**: In working hours (4.5h increments: 4.5h, 9h, 13.5h, 18h, ...)
- **Depends on**: Task IDs or "—"

### Summary Table

| Task | Repo | Description | Effort | Depends On | Parallelizable |
|------|------|-------------|--------|------------|----------------|
| 1 | ... | ... | ~Xh | — | Yes/No |

Include totals. Tasks from all repos should be in a single unified table with sequential numbering.
