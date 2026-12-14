---
name: hs-create-design-document
description: >-
  Create technical design documents with consistent structure, gap analysis,
  tradeoff tables, and implementation plans. Use when the user asks to write a
  design document, technical design, architecture design, solution design, or
  design doc for a feature or system change.
---

# Create Design Document

## Phase 1: Discovery

Before writing, gather from the user:

1. **Goal** — what is being designed (new feature, extension, migration, etc.)
2. **Current state** — which service(s) exist, what they do today, what they do NOT do
3. **Constraints** — scale (max items per request), latency requirements, compatibility
4. **Relevant repos/services** — which codebases are involved, downstream dependencies
5. **Existing documentation** — Confluence pages, tech specs, API contracts
6. **Scope boundaries** — what is explicitly out of scope

Use the AskQuestion tool when available; otherwise ask conversationally. Limit to 2-3 questions at a time.

## Phase 2: Codebase Exploration

Before drafting, explore the codebase to understand:

- **Entry points** — API controllers, route handlers
- **Service layer** — business logic, orchestration
- **Data models** — MongoDB collections, schemas, enums
- **External clients** — downstream service calls, SDK usage
- **Existing tests** — testing patterns, integration test setup

Use parallel explore subagents to cover multiple repos or areas simultaneously. Document findings as bullet points before writing.

## Phase 3: Write the Design Document

Place the document at `docs/design-<feature-name>.md` in the primary service repo.

### Canonical template

The full numbered section skeleton (Background through Rollback, Related Documents, and the optional **Implementation Plan** appendix) is maintained in **[references/hiredscore-design-template.md](references/hiredscore-design-template.md)**. It follows the [HS Infrastructure Design Template](https://confluence.workday.com/display/HSINFRA/Design+Template).

**Before drafting:** Read that reference file and produce the design doc using its section order and table formats. Skip sections that do not apply; preserve numbering where the template requires it.

### Implementation plan timing

The **Implementation Plan** block in the reference file must be appended **after** open questions are resolved and execution-strategy options are chosen — not in the first draft unless the user explicitly wants a placeholder.

## Formatting Rules

### Options

When multiple valid approaches exist for a decision:

- Name them **Option A**, **Option B** (starting from A)
- Present each option with: Flow, Pros, Cons, Required changes
- Carry the same option names consistently through ALL sections: gap analysis, solution steps, tradeoffs, implementation plan, and open questions
- Never introduce an option in one section and forget it in another

### Gap Analysis Table

- ID format: G1, G2, G3, ...
- Always include "Proposed Solution" column that references the section with details
- Add notes below the table for important context (e.g., batch independence)

### Tradeoff Tables

- ID format: T1, T2, T3, ...
- Columns = one per option
- Rows = comparison dimensions + a **Recommendation** row
- Bold the recommended option

### Open Questions Table

- ID format: Q1, Q2, Q3, ...
- Always include "Proposed Default" — never leave a question without a fallback
- Remove questions that get resolved during iteration

### Implementation Tasks (added later, after decisions are finalized)

- Only add the implementation plan after all open questions are resolved and options are selected
- Effort in 4.5h increments (half-day units): 4.5h, 9h, 13.5h, 18h, 22.5h, ...
- Each task must be independently testable
- Cross-repo tasks should be unified into a single sequential task list
- Summary table must include all tasks with a Repo column and totals

## Iterative Refinement Guidelines

Design documents evolve through conversation. Follow these principles:

1. **Validate assumptions early** — before writing, confirm:
   - ID formats (are they pre-resolved? what format?)
   - Uniqueness constraints (is `request_id` unique per document?)
   - Batch semantics (independent processing vs. aggregation?)
   - Input structure (mutually exclusive fields? max sizes?)

2. **Start simple, defer complexity** — for the first version:
   - Skip partial-success statuses
   - Skip circuit breakers and deduplication
   - Skip per-phase timestamps and error arrays
   - Note these as future enhancements, not v1 requirements

3. **Separate "what exists" from "what's needed"** — the Current State section should only describe today; the Gap Analysis bridges to the Target Architecture

4. **When the user corrects an assumption**:
   - Update ALL sections that reference the corrected assumption
   - Search the entire document for the old assumption before confirming done
   - Pay special attention to: pseudocode variable names, function signatures, gap analysis descriptions, tradeoff table entries, implementation task scopes

5. **Pseudocode conventions**:
   - Use Python-style pseudocode
   - Include type hints
   - Show realistic variable names (not `x`, `y`)
   - Match field names exactly as they appear in the data model

## Anti-Patterns

Avoid these common mistakes:

- **Inconsistent option naming** — renaming Option B to Option A midway without updating all references
- **Premature complexity** — adding deduplication, circuit breakers, or partial statuses before the basic flow works
- **Assuming ID formats** — always verify whether IDs are pre-resolved, what format they use, and whether conversion is needed
- **Forgetting cross-section consistency** — an option mentioned in gap analysis must appear in tradeoffs, implementation plan, and open questions
- **Hardcoding batch semantics** — confirm whether batches are independent or need aggregation before designing orchestration
- **Mixing update granularity** — confirm whether `update_one` or `update_many` is correct by checking document uniqueness constraints
- **Orphaned sections** — if a section becomes irrelevant after a correction, remove it entirely rather than leaving stale content
