---
name: hs-create-test
description: SDLC step 3 — scaffold failing TDD tests from the approved spec.
disable-model-invocation: true
---

# hs-create-test

Scaffold the test suite from the approved spec. This is **Step 3** of the SDLC lifecycle — run after `hs-start-ticket`, before writing any implementation code.

## AUTOPILOT mode

When the parent is `hs-sdlc-autopilot` or the invoker sets **`AUTOPILOT=1`**:

- Skip Step 3 “Confirm with the developer” / iterate-until-approved. Build the test plan table for the record, then **immediately** generate tests (Step 4).
- Still require non-empty `**Acceptance Criteria:**` (same hard stop as Step 1).
- Prefer ticket-scoped test paths; full-suite timing is owned by the parent test scope contract.

Standalone `/hs-create-test` keeps the approval gate.

## When to Use

- User says `/hs-create-test` or "scaffold tests for this ticket"
- Branch is created, ticket description contains an approved spec (Acceptance Criteria section)
- No implementation code has been written yet (TDD)

---

## Step 1 — Read the spec from Jira

1. Derive the ticket ID from the current branch (e.g. `hsdev-123-foo` → `HSDEV-123`). If the branch name has no `HSDEV-` prefix, ask the user.
2. Fetch the ticket description via the **jira-ghe MCP** (`getTicketDetails`).
3. Locate the `**Acceptance Criteria:**` section in the description.

**Stop here if the description has no `**Acceptance Criteria:**` section or it's empty** — this skill requires an approved spec. Tell the user:

> "No Acceptance Criteria found on `<ticket-id>`. Run `/hs-create-spec <ticket-id>` first to sharpen the ticket."

From the description, extract:
- **Acceptance Criteria** — each criterion becomes one or more test cases
- **Edge Cases** — each edge case becomes a dedicated test
- **Technical Approach** — informs which modules/functions to target

---

## Step 2 — Explore existing test patterns

Before generating any test code, run:

```bash
find tests/ -name "*.py" | head -10
```

Read 2–3 representative test files to understand:
- Test file naming convention (e.g., `test_<module>.py`)
- Fixture patterns (pytest fixtures, factory helpers)
- Import style and test class structure (or flat functions)
- Mocking patterns (`unittest.mock`, `pytest-mock`)

**Prerequisite:** Invoke the `unit-testing-guidelines` skill before generating tests. It is the canonical source of truth for test structure, parametrization, mocking, and fixtures. Follow it exactly for every test you generate.

---

## Step 3 — Map criteria to test cases

Before writing code, create a test plan table in chat:

| Acceptance Criterion | Test function name | Test type | Notes |
|---------------------|--------------------|-----------|-------|
| AC1: <text> | `test_<ac1_description>` | unit | |
| AC2: <text> | `test_<ac2_description>` | unit | |
| Edge: <text> | `test_<edge_description>` | unit | |

Confirm with the developer: "Does this test coverage look right? Any missing scenarios?"

Iterate until approved.

---

## Step 4 — Generate the test files

Create the test files using the naming convention from Step 2. Each test must:

1. **Assert the right thing** — test behavior described in the AC, not implementation details.
2. **Fail initially** — don't write implementation-aware assertions that would pass without code.
3. **Have a clear failure message** — use descriptive assertion messages.
4. Follow all rules from `unit-testing-guidelines`.

Example structure (adapt to repo patterns):

```python
import pytest
# import the module under test — it doesn't exist yet, so this will fail at import


def test_ac1_happy_path():
    """AC1: <criterion text>"""
    # Arrange
    ...
    # Act
    result = function_under_test(input)
    # Assert
    assert result == expected_value


def test_ac2_condition():
    """AC2: <criterion text>"""
    ...


@pytest.mark.parametrize(
    "input,expected",
    [
        (..., ...),
        (..., ...),
    ],
)
def test_edge_case(input, expected):
    """Edge: <edge case text>"""
    ...
```

---

## Step 5 — Run the tests to confirm they fail

```bash
pytest tests/path/to/test_feature.py -v 2>&1 | head -40
```

Expected: `ImportError` or `ModuleNotFoundError` (the module doesn't exist yet) or `FAILED`. Any `PASSED` tests at this stage are a red flag — the test is not testing the right thing if it passes before implementation.

Report the failure output to the developer as confirmation that the test suite is ready.

---

## Step 6 — Confirm handoff

> "Test suite scaffolded at `tests/path/to/test_feature.py`. All tests fail as expected — they define the acceptance criteria as executable targets. Next: implement the feature with your coding agent to make these tests pass, then run `/hs-validate-impl`."
