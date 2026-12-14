# Solve Ticket

`solve-ticket` investigates a Jira issue or pasted oncall request without changing source code
or publishing to Jira. It uses a phased workflow so that investigation plans, debug execution,
and conclusions are traceable.

## Start an Investigation

Use the command name shown by Cursor. In this workspace, the commands are:

```text
/solve_ticket HSDEV-1234
/solve_ticket Client X reports application APP-123 has an incorrect parsed skill.
/solve_oncall Client X reports application APP-123 has an incorrect parsed skill.
```

`/solve_oncall` is an alias for pasted support text. Text input never fetches or updates Jira.

The first run creates context and triage only. Review the plan, then approve and resume:

```text
/solve_ticket --resume runs/2026-07-21_HSDEV-1234 --approve
```

## Workflow

| Phase | What happens | Output |
|---|---|---|
| Context | Reads Jira or records pasted text. | `ticket_context.md` or `oncall_context.md` |
| Triage | Identifies repositories, entity IDs, debug skills, target fields, and blockers. | `triage.md`, `investigation_plan.json` |
| Approval | Stops for approval before data export or Docker debugging. | `approval.json` |
| Debug execution | Runs the approved local debug skill when required. | `execution_receipt.json`, debug logs |
| Evidence validation | Verifies a fresh, complete debug run. | `evidence_manifest.json` |
| Evidence review | Independently reviews every required pipeline stage. | `evidence_review.json` |
| Report synthesis | Produces technical and support-facing reports. | `solver_debug.md`, `solver_output.md` |
| Evaluation | Checks report quality and evidence requirements. | `eval_output.md` |

## Parser and Enrichment Evidence Gate

For a ticket about a parsed or enriched field on a named entity, a successful report requires
more than an agent saying it ran a debug skill.

The workflow captures the debug command exit status and validates a new debug-log directory. It
then requires an independent reviewer to record a field-specific observation for every stage.

| Pipeline | Required stages |
|---|---|
| Requisition parsing | LLM input, raw LLM output, post-processing, parsing result, enrichment result, final output |
| Candidate parsing | LLM input, raw LLM output, post-processing, ATS result, resume result, hybrid merge, final output |
| Application enrichment | Processor start, enricher DAG, selected enricher input/result, processor completion, final output |

If a required stage is missing, stale, skipped, failed, or not reviewed, the report must use
`MISSING_INFO`; it cannot claim `SUCCESS`.

## Run Directory Artifacts

| Artifact | Purpose |
|---|---|
| `workflow_state.json` | Stores the resumable phase and context metadata. |
| `investigation_plan.json` | The approved scope, selected pipeline, target fields, and required evidence. |
| `execution_receipt.json` | Records pipeline, timestamps, exit status, and debug-log location without command secrets. |
| `parser_evidence_contract.json` | Defines mandatory stages for the selected parser or enricher pipeline. |
| `evidence_manifest.json` | Deterministic validation result for the debug artifacts. |
| `evidence_review.json` | Field-specific observations for every validated stage. |
| `solver_debug.md` | Technical diagnosis, code context, debug actions, and proposed solution. |
| `solver_output.md` | Support-forwardable explanation without internal implementation details. |
| `eval_output.md` | Independent PASS/FAIL review of the reports and evidence. |

Raw debug logs remain in the local debug skill directories, such as `~/hs_debug_logs`. They are
referenced by the run artifacts rather than copied into the report directory.

## Outcomes

- `SUCCESS`: Required investigation and evidence gates passed.
- `MISSING_INFO`: Required evidence could not be collected, such as a failed debug step or
  unavailable log artifact. The report states the failed stage and minimum prerequisite.
- `OUT_OF_SCOPE`: The issue requires access or a change outside this read-only workflow.

An Evaluator `PASS` is possible only when both Solver reports have `SUCCESS` and meet their
required evidence and formatting checks.

## Safety Rules

- Never publish to Jira.
- Never modify source code.
- Use only the file-based `mongodb-data-sync` flow and local ephemeral MongoDB.
- Never read `.vscode/launch.json`, direct production database credentials, or connection
  strings.
- Do not expose credentials, connection strings, or raw PII in artifacts or reports.

## Reference Documents

- `SKILL.md` — activation and safety rules.
- `references/ORCHESTRATOR.md` — exact phase and resume behavior.
- `references/SOLVER.md` — agent role and reporting requirements.
- `references/PARSER_EVIDENCE.md` — parser/evidence contract.
- `references/EVAL.md` — evaluation criteria.
