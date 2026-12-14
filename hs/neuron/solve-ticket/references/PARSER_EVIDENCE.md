# Parser Execution and Review Gate

This gate applies when an investigation needs to establish the source of a parsed or
enriched field for a named requisition, application, or candidate. It prevents a
`SUCCESS` report based only on code inspection or an agent's unsupported claim that it
ran a debug skill.

## Required Run Artifacts

The triage agent writes `parser_evidence_contract.json` in the run directory. It selects
one pipeline and names the field or fields under investigation.

| Pipeline | Debug skill | Required stages |
|---|---|---|
| `req_parser` | `debug-req-parser` | LLM input, raw LLM output, post-processed output, parsing result, enrichment result, final output |
| `candidate_parser` | `debug-candidate-parsing` | LLM input, raw LLM output, post-processed output, ATS result, resume result, hybrid merge result, final output |
| `application_enrichment` | `debug-application-service` | Processor start, enricher DAG start, selected enricher input and result, processor completion, final output |

For `application_enrichment`, `target_enrichers` is required. The contract must name the
enricher or enrichers relevant to the reported field.

## Execution Requirements

The Debug Executor must:

1. Read the selected debug skill before use.
2. Run the full local pipeline through `scripts/capture_debug_run.py`.
3. Do not use `--dry-run`, `--no-debug-logs`, or a skip flag for a required stage.
4. Write `execution_receipt.json` through the capture script. It records only pipeline
   metadata, timestamps, exit status, and the discovered debug-log directory; it must
   never record credentials or command arguments.
5. Run `scripts/validate_parser_evidence.py` to write `evidence_manifest.json`.

For `candidate_parser`, an exit code of `2` with `[PDF_INPUT_REQUIRED]` is a user-decision
gate, not a completed execution. Return control to the main agent before validation. Resume
only after the user provides a full S3 URI (`--resume-s3-uri`) or explicitly approves
resume-text-only execution (`--allow-resume-text-fallback`). Never persist the URI in run
artifacts.

The validator checks that the debug log directory is fresh, the command succeeded, the
pipeline summary exists, and every required artifact is non-empty. The raw logs remain
in the debug skill's local log directory. Do not copy raw inputs or outputs into the run
directory.

If execution or validation fails, write a factual `MISSING_INFO` report that names the
failed stage and prerequisite. Do not continue to root-cause synthesis as `SUCCESS`.

## Evidence Review Requirements

After a passing execution manifest, an independent Evidence Reviewer reads every required
artifact and writes `evidence_review.json`. Each entry must contain:

- `stage`
- `artifact`
- `target_fields`
- `observation`
- `conclusion`

Observations must be sanitized and field-specific. Do not include credentials, connection
strings, or raw PII.

For a parser-origin claim, the review must establish the relevant transition:

```text
input → raw model output → post-processing → parsed result → enriched/final result
```

The Report Analyst may cite only observations from this ledger. It must cite the stage
names in `solver_debug.md` Source Attribution. The evaluator rejects a `SUCCESS` parsing
report unless both `evidence_manifest.json` and `evidence_review.json` pass validation.
