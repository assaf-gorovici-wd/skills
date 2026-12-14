---
name: hs-validate-impl
description: SDLC step 4 — run the test suite and check the implementation against the spec.
disable-model-invocation: true
---

# hs-validate-impl

Validate the implementation against the spec. This is **Step 4** of the SDLC lifecycle — run after the implementation phase, before creating the PR.

## When to Use

- User says `/hs-validate-impl` or "validate my implementation"
- Implementation is in a state the developer wants to check
- Tests from `hs-create-test` exist and the developer has been iterating on the code

---

## Step 1 — Identify the ticket and spec

1. Derive the ticket ID from the current branch (e.g. `hsdev-123-foo` → `HSDEV-123`). If the branch name has no `HSDEV-` prefix, ask the user.
2. Fetch the ticket description via the **jira-ghe MCP** (`getTicketDetails`).
3. Locate the `**Acceptance Criteria:**` section and extract the AC list.

If the description has no `**Acceptance Criteria:**` section, warn:

> "No Acceptance Criteria on `<ticket-id>` — validation will be limited to test results only."

…and continue.

---

## Step 2 — Run the test suite

```bash
make test 2>&1
```

If `make test` is not available:

```bash
pytest --tb=short -q 2>&1
```

Capture:
- Total tests: passed / failed / error count
- List of failing test names and their error messages

---

## Step 3 — Check spec compliance

For each Acceptance Criterion in the spec, determine whether it is covered:

- **Covered by a passing test** → ✅
- **Covered by a failing test** → ❌ (implementation gap)
- **No test exists** → ⚠️ (coverage gap — decide with developer whether to add a test or accept the risk)

Present a compliance table:

```
=== Validation Report: <ticket-id> ===

Test results: X passed, Y failed, Z errors

Spec Compliance:
  ✅ AC1: <text>  [test_ac1_happy_path]
  ❌ AC2: <text>  [test_ac2_condition — AssertionError: ...]
  ⚠️  AC3: <text>  [no test found]

Gaps: <N> failing, <M> untested
```

---

## Step 4 — Iterate on failures

For each failing test:

1. Show the full failure traceback.
2. Ask: "Should I fix this in the implementation or adjust the test? (fix/adjust/skip)"
3. If **fix**: suggest the minimal code change to make the test pass. Apply it, re-run the relevant test:
   ```bash
   pytest tests/path/test_feature.py::test_name -v
   ```
4. If **adjust**: edit the test, then re-run.
5. If **skip**: note it in the report and move on.

Repeat until the developer is satisfied.

---

## Step 5 — Final run and confirm

Run the full suite one more time to confirm all intended tests pass:

```bash
make test 2>&1 | tail -20
```

Report:
> "Validation complete: X/Y tests pass. Spec compliance: N/M criteria covered. Ready for PR — trigger `/hs-submit-pr`."
