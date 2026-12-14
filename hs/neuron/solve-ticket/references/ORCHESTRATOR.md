# Orchestrator: Evidence-Gated Investigation Pipeline

This rule defines the end-to-end pipeline for investigating an issue through explicit,
resumable phase gates. It passes files between narrowly scoped agents in a timestamped run
directory.

The pipeline runs in one of two **context modes**. They differ only in how the issue context is
acquired before the shared triage and evidence phases:

- **`jira`** — input is a Jira ticket ID; the main agent fetches the ticket via the Jira MCP.
- **`text`** — input is pasted free-text (an oncall / Slack support request); there is no Jira
  fetch and the context comes straight from the text.

**Critical: NO Jira publishing. All output goes to files and screen only.**

---

## Pipeline Steps

### Step 0: Parse Arguments, Resume, and Detect Mode

Parse the user input to extract optional flags and determine the context mode.

1. If `--eval` is present anywhere in the input, set `EVAL_MODE=true` and remove all `--eval`
   tokens. Otherwise `EVAL_MODE=false`.
2. If `--resume <RUN_DIR>` is present, set `RESUME_RUN_DIR` to the supplied path and remove both
   tokens. `--resume` requires `--approve`; otherwise stop and ask for explicit approval.
3. If `--approve` is present, set `APPROVED=true` and remove the token. Otherwise
   `APPROVED=false`.
4. If `RESUME_RUN_DIR` is set:
   - Read `<RESUME_RUN_DIR>/workflow_state.json`, `<RESUME_RUN_DIR>/investigation_plan.json`,
     and the context file named by the state.
   - Verify that the state phase is `awaiting_approval`.
   - Write `<RESUME_RUN_DIR>/approval.json` with the approval timestamp and the plan path.
   - Set `RUN_DIR`, `CONTEXT_FILE`, `CONTEXT_LABEL`, and `EVAL_MODE` from the state, then
     continue at Step 3.
   - Do not fetch Jira or create a new run directory.
5. Otherwise, trim the remaining input. Determine `MODE`:
   - If the **first non-flag token** matches the Jira-ID regex `^[A-Z][A-Z0-9]+-\d+$`
     (e.g. `HSDEV-1234`) **and** the input has no additional multi-line free-text body →
     `MODE=jira`, and `JIRA_TICKET_ID` = that token.
   - Otherwise → `MODE=text`, and `RAW_TEXT` = the remaining trimmed input (may span multiple lines).
3. If `MODE=text` and `RAW_TEXT` is empty, stop immediately and ask the user to paste the full
   request (client, environment, IDs, symptom).

Example inputs:
- `HSDEV-1234` → mode=jira, ticket=`HSDEV-1234`, eval_mode=false
- `HSDEV-1234 --eval` → mode=jira, ticket=`HSDEV-1234`, eval_mode=true
- `--eval HSDEV-1234` → mode=jira, ticket=`HSDEV-1234`, eval_mode=true
- `Client X on preprod: application AFT143295_AFTCANDIDATE-6-1462179 shows no grade…` → mode=text

**If `MODE=text`, derive `ONCALL_SLUG` (filesystem-safe, for the run directory):**

1. Search `RAW_TEXT` for a candidate **application-style ID**: a token matching the regex
   `\b([A-Z]{2,}\d+_[A-Za-z0-9][A-Za-z0-9_.-]*)\b`
   (examples: `AFT143295_AFTCANDIDATE-6-1462179`, `ACBR349680_SOMETHING`). Use the **first**
   match as `ONCALL_SLUG`, replacing any character that is unsafe in paths
   (`/`, `\`, `:`, `*`, `?`, `"`, `<`, `>`, `|`) with `_`.
2. If no match: use the **first** match of `\b([A-Z]{2,}\d{5,})\b` (e.g. requisition-style `ACBR349680`).
3. If still no match: take the **first line** of `RAW_TEXT`, trim to 60 characters, replace runs
   of non-alphanumeric characters with a single `_`, strip leading/trailing `_`, and use that
   (lowercase). If the result is empty, use `oncall`.
4. If `ONCALL_SLUG` is still longer than 80 characters, truncate to 80 characters.

**Note:** `EVAL_MODE` only changes which fields are hidden in `MODE=jira` (Jira status/comments).
In `MODE=text` there is no Jira status/comments, so the written context is the same in normal
and eval mode.

### Step 1: Acquire Context

Acquire the issue context according to `MODE`, then set the shared variables `RUN_DIR`,
`CONTEXT_FILE`, and `CONTEXT_LABEL` used by Steps 2–4.

#### Mode `jira` — Fetch Jira Context

You (the main agent) have MCP access. Use it to retrieve the ticket data.

1. Call `jira_get_issue` with `JIRA_TICKET_ID` to retrieve the issue.
   - Extract: **title**, **description**, **status**, **priority**, **labels**, **comments**.
2. Create the run directory: `runs/<YYYY-MM-DD>_<TICKET_ID>/` (today's date and the ticket ID,
   e.g. `runs/2026-02-23_HSDEV-1234/`).
3. Write `ticket_context.md` inside the run directory.

**If `EVAL_MODE` is false** (normal mode):
```markdown
# Jira Ticket: <TICKET_ID>

**Title:** <title>
**Status:** <status>
**Priority:** <priority>
**Labels:** <labels>

## Description
<full description text>

## Comments
<each comment, prefixed with author and timestamp>
```

**If `EVAL_MODE` is true** (blind evaluation mode):
```markdown
# Jira Ticket: <TICKET_ID>

**Mode:** Eval (blind — status and comments withheld)

**Title:** <title>
**Priority:** <priority>
**Labels:** <labels>

## Description
<full description text>
```
Note: In eval mode, the `**Status:**` line and the entire `## Comments` section are **omitted**.

Then set: `RUN_DIR=runs/<YYYY-MM-DD>_<TICKET_ID>/`, `CONTEXT_FILE=ticket_context.md`,
`CONTEXT_LABEL=Jira ticket <TICKET_ID>`.

#### Mode `text` — Build Context From Pasted Text (No Jira)

There is **no** Jira fetch in this mode.

1. Create the run directory: `runs/<YYYY-MM-DD>_oncall_<ONCALL_SLUG>/`
   (e.g. `runs/2026-03-22_oncall_AFT143295_AFTCANDIDATE-6-1462179/`).
2. Write `oncall_context.md` inside the run directory with this structure:

```markdown
# Oncall request: <ONCALL_SLUG>

**Mode:** <"Eval" if EVAL_MODE else "Normal">

## Parsed summary (fill when obvious from the raw text)
- **Client / account (if stated):** …
- **Environment:** …
- **Application / candidate / requisition IDs:** …
- **Reported behavior:** …
- **Expected behavior:** …

## Raw request
<verbatim RAW_TEXT>
```

Fill the **Parsed summary** bullets from `RAW_TEXT` when the information is clearly present; use
`…` or omit a line if unknown.

Then set: `RUN_DIR=runs/<YYYY-MM-DD>_oncall_<ONCALL_SLUG>/`, `CONTEXT_FILE=oncall_context.md`,
`CONTEXT_LABEL=Oncall request <ONCALL_SLUG>`.

### Step 2: Triage and Approval Gate

Spawn a **generalPurpose** Triager with the full contents of `SOLVER.md`, `PARSER_EVIDENCE.md`,
and `<CONTEXT_FILE>`.

The Triager may inspect documentation and code, but must not export data, invoke a debug skill,
or write reports. It writes:

1. `<RUN_DIR>/triage.md` — relevant repos, suspected pipeline, target fields, and blockers.
2. `<RUN_DIR>/investigation_plan.json` — a machine-readable plan with:
   - `requires_parser_evidence` (`true` or `false`)
   - `pipeline` (`req_parser`, `candidate_parser`, `application_enrichment`, or `null`)
   - `target_fields`
   - `target_enrichers` when the pipeline is `application_enrichment`
   - required documentation, debug skill, entity IDs, and planned evidence.
3. `<RUN_DIR>/workflow_state.json` — `schema_version`, `phase: "awaiting_approval"`,
   `context_file`, `context_label`, `eval_mode`, and the plan path.

Read and display `triage.md`. Stop and ask the user to approve it. Do not export data or
continue automatically. Resume with:

```text
/solve-ticket --resume <RUN_DIR> --approve
```

### Step 3: Debug Execution and Evidence Validation

Read `investigation_plan.json`.

If `requires_parser_evidence` is `true`:

1. Spawn a **generalPurpose** Debug Executor with the full `SOLVER.md`,
   `PARSER_EVIDENCE.md`, context, and approved plan.
2. The Debug Executor reads the selected debug skill and runs the full pipeline via:

```text
python ~/.cursor/skills/solve-ticket/scripts/capture_debug_run.py \
  --receipt <RUN_DIR>/execution_receipt.json \
  --pipeline <pipeline> \
  --debug-log-root <skill-specific-log-root> \
  -- <debug command>
```

3. The Debug Executor writes `<RUN_DIR>/parser_evidence_contract.json` before execution. It must
   contain the selected `pipeline`, non-empty `target_fields`, and `target_enrichers` when
   applicable. It must not write reports.
4. If the `candidate_parser` command exits with code `2` and prints `[PDF_INPUT_REQUIRED]`, do
   not validate evidence and do not allow the Debug Executor to choose a fallback. The main
   agent uses `AskQuestion` to offer:
   - **Provide the full S3 URI (recommended)** — after the user supplies it, rerun the captured
     debug command with `--resume-s3-uri '<s3-uri>'`.
   - **Continue with resume text only** — rerun with `--allow-resume-text-fallback`.
   Do not write the URI to `runs/` artifacts or include it in subagent prompts because its key
   may contain PII. If a supplied URI also fails, repeat this gate.
5. The orchestrator runs:

```text
python ~/.cursor/skills/solve-ticket/scripts/validate_parser_evidence.py \
  --receipt <RUN_DIR>/execution_receipt.json \
  --contract <RUN_DIR>/parser_evidence_contract.json \
  --manifest <RUN_DIR>/evidence_manifest.json
```

If the validator fails, preserve its manifest and skip to Step 5. The Report Analyst must write
`MISSING_INFO` reports; it must not claim a successful reproduction.

If `requires_parser_evidence` is `false`, the Report Analyst may perform the approved
investigation directly, following the active-debugging requirements in `SOLVER.md`.

### Step 4: Independent Evidence Review

Run this step only when `evidence_manifest.json` passed validation.

Spawn a **generalPurpose** Evidence Reviewer with `PARSER_EVIDENCE.md`, the approved plan,
execution receipt, evidence manifest, and access to the referenced local debug-log directory.
The reviewer reads every required artifact and writes `<RUN_DIR>/evidence_review.json` with a
sanitized, field-specific entry for each stage. It does not write either Solver report.

The orchestrator validates the ledger:

```text
python ~/.cursor/skills/solve-ticket/scripts/validate_parser_evidence.py \
  --receipt <RUN_DIR>/execution_receipt.json \
  --contract <RUN_DIR>/parser_evidence_contract.json \
  --manifest <RUN_DIR>/evidence_manifest.json \
  --review-ledger <RUN_DIR>/evidence_review.json
```

If this validation fails, preserve the manifest and continue to Step 5 with a required
`MISSING_INFO` outcome.

### Step 5: Report Synthesis

Spawn a **generalPurpose** Report Analyst with `SOLVER.md`, the context, triage, approved plan,
and all available evidence artifacts. For parsing and enrichment investigations, the analyst may
make claims only from the validated `evidence_review.json` entries and must cite the relevant
stage names in Source Attribution.

The analyst writes:

1. `<RUN_DIR>/solver_debug.md`
2. `<RUN_DIR>/solver_output.md`

If parser evidence execution or review validation failed, both reports must use
`Status: MISSING_INFO`, name the failed stage, and state the minimum prerequisite needed to
continue.

### Step 6: Run Evaluator Subagent

Spawn a **generalPurpose** Evaluator with the full `EVAL.md`, context, both Solver reports, and
the evidence manifest and review ledger when present. The evaluator writes
`<RUN_DIR>/eval_output.md`.

For parsing/enrichment tickets, the Evaluator must reject a `SUCCESS` report unless the manifest
and review ledger are valid and the diagnosis cites the reviewed stages.

### Step 7: Print Results

After the reports and evaluation are written:

1. Read `triage.md`, `solver_debug.md`, `solver_output.md`, and `eval_output.md`.
2. Print the results to the screen in this format:

```
═══════════════════════════════════════════════════════
  PIPELINE COMPLETE: <CONTEXT_LABEL>
  Run directory: <RUN_DIR>
  Mode: <"Eval (blind)" if EVAL_MODE else "Normal">
═══════════════════════════════════════════════════════

--- SOLVER DEBUG REPORT ---
<contents of solver_debug.md>

--- SOLVER SUPPORT REPORT ---
<contents of solver_output.md>

--- EVALUATOR REVIEW ---
<contents of eval_output.md>

═══════════════════════════════════════════════════════
  FINAL DECISION: <PASS or FAIL, extracted from eval>
═══════════════════════════════════════════════════════
```

---

## Error Handling

- **Mode `jira`:** if the Jira ticket cannot be fetched (invalid ID, permissions), stop immediately and report the error.
- **Mode `text`:** if `RAW_TEXT` is empty, stop immediately and ask the user to paste the full request.
- If the Triager fails or does not write a complete plan, stop before any debug action.
- If the Debug Executor fails, preserve `execution_receipt.json` and create `MISSING_INFO`
  reports through Step 5.
- If the Evidence Reviewer fails or writes an incomplete ledger, create `MISSING_INFO` reports
  through Step 5.
- If the Report Analyst fails or returns empty output, skip the Evaluator and report the failure.
- If the Evaluator fails, report the failure but preserve the triage and Solver artifacts.
