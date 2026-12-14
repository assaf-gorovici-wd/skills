---
name: task-planner
description: Plans and breaks down Jira tickets into actionable subtasks. Fetches a Jira ticket by ID, analyzes the codebase for context, creates an implementation plan, updates the ticket description, and creates sub-tasks with descriptions and definitions of done. Optionally creates a Design Review Confluence page. Use when the user asks to plan a task, break down a ticket, create subtasks, or mentions task planning with a Jira ticket ID.
---

# Task Planner

Plans Jira tickets by analyzing the codebase, breaking work into subtasks, creating sub-tasks in Jira, and optionally publishing a Design Review Confluence page.

## Workflow

Track progress with this checklist:

```
Task Planning Progress:
- [ ] Step 1: Fetch the Jira ticket
- [ ] Step 2: Analyze the codebase
- [ ] Step 3: Create implementation plan
- [ ] Step 4: Present plan for approval
- [ ] Step 5: Update ticket and create subtasks
- [ ] Step 6: Create Design Review Confluence page (optional)
```

### Step 1: Fetch the Jira Ticket

1. Use the `getAccessibleAtlassianResources` tool to get the cloud ID
2. Use the `getJiraIssue` tool with the ticket ID to fetch:
   - Summary
   - Description
   - Project key
   - Issue type
   - Current status
   - Any existing subtasks
3. If the ticket has linked Confluence pages (check remote links with `getJiraIssueRemoteIssueLinks`), fetch those for additional context using `getConfluencePage`

### Step 2: Analyze the Codebase

Use the explore subagent or search tools to understand:

1. **Relevant code areas** - Which services, providers, or modules are involved
2. **Existing patterns** - How similar features are implemented
3. **Dependencies** - What the change touches (APIs, queues, DB, LLM providers)
4. **Test coverage** - Where tests exist for affected areas
5. **LLM involvement** - Whether the feature involves LLM calls (determines if evaluation strategy is needed)
6. **Logging & observability** - Existing log statements in affected files; identify gaps in observability

Focus the exploration on areas mentioned in the ticket description. Reference the project's `AGENTS.md` for architecture context.

### Step 3: Create Implementation Plan

Structure the plan as sequential, independently mergeable subtasks. The plan must cover **all** of the following dimensions:

#### 3a. Subtask Breakdown

For each subtask define:

1. **Title** - Clear, concise action (e.g., "Add validation layer for X")
2. **Description** - What needs to be done, key implementation details, files likely affected
3. **Definition of Done** - Specific, testable acceptance criteria

Guidelines for subtask breakdown:
- Each subtask should be independently mergeable when possible
- Order subtasks by dependency (foundations first)
- Keep subtasks small enough for a single PR (roughly 1-3 files changed)
- Include a test subtask if the feature needs new test coverage
- Align with existing project conventions (see `AGENTS.md`)

#### 3b. Testing Strategy

Plan test coverage for all changed code:
- **Unit tests** - Which new or updated unit tests are needed; what they validate
- **Integration tests** - Any integration-level scenarios to cover
- **API tests** - If endpoints are added or changed
- **Evaluation tests** - If LLMs are involved (see 3c below)
- Reference existing test files in `app/tests/` that should be extended

#### 3c. Evaluation Strategy (LLMs only)

If the feature involves LLM calls, plan:
- **What to evaluate** - Which outputs/behaviors need LLM-quality benchmarking
- **Dataset** - Where evaluation data lives or must be created (`app/evaluations/datasets/`)
- **Metrics** - Accuracy, latency, cost, hallucination rate, or custom metrics
- **Baseline** - Current performance baseline to compare against
- **Pass/fail thresholds** - At what point is the evaluation considered a pass

If no LLMs are involved, mark this section "N/A".

#### 3d. Monitoring & Observability Strategy

Plan what observability must be in place before the feature ships:

**Logging (DataDog)**
- Which new `logger.bind(...).info/warning/error(...)` statements are needed and in which files
- Which existing log statements need to be updated or enriched with new structured fields
- Ensure all error paths call `logger.opt(exception=ex).error(...)` — never log PII

**DataDog Monitors**
- Which new monitors to create (metric, log-based, or APM)
- Alert thresholds (e.g., error rate > 1%, p99 latency > 2s, queue depth > 100)
- Severity level (critical / warning) and notification targets
- Any dashboards to add or update

### Step 4: Present Plan for Approval

Present the full plan to the user in this format:

```
## Implementation Plan: [Ticket Summary]
**Ticket**: [TICKET-ID]

### Updated Description
[Short, refined description - 2-3 sentences max]

### Subtasks

#### 1. [Subtask Title]
**Description**: [What and how]
**Files affected**: [List of files]
**Definition of Done**:
- [ ] Criterion 1
- [ ] Criterion 2

#### 2. [Subtask Title]
...

---

### Testing Strategy
[Unit / integration / API / evaluation tests planned]

### Evaluation Strategy
[LLM quality plan, or "N/A"]

### Monitoring & Observability Strategy
**Logs to add/update:**
- [file.py]: [what to log and when]

**DataDog Monitors:**
- [Monitor name]: [metric/condition, threshold, severity]
```

**Wait for user approval before proceeding.** The user may request changes to the plan.

### Step 5: Update Ticket and Create Subtasks

After approval:

1. **Update the parent ticket description** using `editJiraIssue`:
   - Set the description to the SHORT refined description (2-3 sentences)
   - Do NOT put the full plan in the ticket description

2. **Get the project's issue types** using `getJiraProjectIssueTypesMetadata` to find the Sub-task type ID

3. **Create each subtask** using `createJiraIssue`:
   - `issueTypeName`: "Sub-task"
   - `projectKey`: Same as parent ticket
   - `parent`: Parent ticket key
   - `summary`: Subtask title
   - `description`: Include both the description and definition of done in markdown format

   Format each subtask description as:

   ```markdown
   ## Description
   [What needs to be done and key implementation details]

   **Files likely affected:**
   - file1.py
   - file2.py

   ## Definition of Done
   - [ ] Criterion 1
   - [ ] Criterion 2
   - [ ] Criterion 3
   ```

4. Report back the created subtask IDs and links

### Step 6: Create Design Review Confluence Page (Optional)

After subtasks are created, ask the user:

> "Would you like me to create a Design Review Confluence page for this feature? If yes, which Confluence Space should I publish it to?"

If the user skips, finish here. If they provide a space:

1. **List available spaces** using `getConfluenceSpaces` and confirm the target space key with the user if ambiguous.

2. **Page title**: `Design Review - <feature_name> <TICKET-ID>`
   - Derive `<feature_name>` from the Jira ticket summary (title-cased, concise)
   - Example: `Design Review - Candidate Scoring Refactor IL-1234`

3. **Compose the page content** using the template below, populated from the implementation plan created in Step 3.

4. **Publish** using `createConfluencePage`:
   - `spaceKey`: confirmed space key
   - `title`: as above
   - `body`: full page content in Confluence storage format (or wiki markup)

#### Design Review Page Template

```
# Design Review — <feature_name> (<TICKET-ID>)

## High-Level Explanation
[2-4 paragraphs: what the feature does, why it's being built, key decisions made]

## Implementation Flow Breakdown
[Step-by-step narrative of how the feature works end-to-end, referencing specific
files and functions. Use numbered steps.]

### Key Code References
[Highlight the most important files and classes involved, with short explanations
of each role]

## Architecture & Data Flow
[Use Mermaid diagrams to visualize:]

### Class / Component Structure
```mermaid
classDiagram
  ...
```

### Data Flow
```mermaid
sequenceDiagram
  ...
```

## Evaluation Strategy
[If LLMs are involved: what is being evaluated, dataset location, metrics, pass/fail
thresholds. Otherwise: "No LLM evaluation required for this feature."]

## Testing Strategy
| Layer | What is tested | File |
|-------|---------------|------|
| Unit  | ...           | ...  |
| Integration | ...   | ...  |
| API   | ...           | ...  |

## Monitoring & Observability Strategy

### Logs
| File | Log level | Message / structured fields | Trigger condition |
|------|-----------|----------------------------|-------------------|
| ...  | INFO      | ...                        | ...               |

### DataDog Monitors
| Monitor name | Type | Metric / condition | Threshold | Severity |
|--------------|------|--------------------|-----------|----------|
| ...          | ...  | ...                | ...       | ...      |

## Definition of Done
- [ ] All subtasks merged and passing CI
- [ ] Unit/integration tests green
- [ ] Evaluation score meets threshold (if applicable)
- [ ] DataDog monitors configured
- [ ] Design Review reviewed by at least one team member
- [ ] [Any feature-specific criteria from the subtasks]
```

## Important Notes

- Always wait for user approval before modifying Jira or Confluence
- Keep the parent ticket description SHORT (2-3 sentences) — details go in subtasks
- Subtasks should be ordered by implementation sequence
- Each subtask's definition of done should be specific and verifiable
- If the ticket already has subtasks, ask the user how to handle them before creating new ones
- The Design Review Confluence page is optional — always ask before creating it
- Use Mermaid diagrams in the Confluence page wherever a diagram communicates structure or flow more clearly than prose
