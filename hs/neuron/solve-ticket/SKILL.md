---
name: solve-ticket
description: Investigate a Jira ticket or oncall request through a phased, evidence-gated workflow using data-sync debug skills and read-only reports under runs/. Use when the user asks to solve, investigate, or triage a Jira ticket (e.g. HSDEV-1234) or an oncall/Slack support request.
---

# Solve Ticket — Evidence-Gated Investigation Pipeline

Coordinate a read-only, phased investigation of a HiredScore Jira ticket or oncall request. The workflow creates context and a triage plan, waits for user approval, then uses separate Debug Executor, Evidence Reviewer, Report Analyst, and Evaluator roles. Candidate parsing may require an additional user decision if the exported resume locator cannot retrieve the PDF. Nothing is published to Jira and no source code is modified.

All data access uses the **file-based `mongodb-data-sync` flow** seeded into a local ephemeral MongoDB (via the `debug-*` skills). There is **no** `mongo-connection`, **no** `launch.json`, and **no** direct production/preprod database connection anywhere in this pipeline.

## When to use

- The user asks to solve / investigate / triage a Jira ticket (e.g. `HSDEV-1234`).
- The user pastes an oncall / Slack support request and wants it investigated.

## How to run

This skill is the source of truth for the pipeline. Both the `/solve-ticket` and `/solve_oncall` commands simply load this skill and run the **single** [`references/ORCHESTRATOR.md`](references/ORCHESTRATOR.md); the only thing that differs is **how the issue context is acquired**, which the orchestrator detects from the input:

1. **Jira context** (`/solve-ticket <TICKET_ID>`): the input is a Jira ticket ID, so the main agent fetches ticket context via the Jira MCP, writes `ticket_context.md`, and outputs under `runs/<YYYY-MM-DD>_<TICKET_ID>/`.
2. **Text context** (`/solve-ticket <request text>` or `/solve_oncall <request text>`): the input is pasted oncall / Slack text, so there is **no Jira fetch** — the context is taken from the text into `oncall_context.md`, and output goes under `runs/<YYYY-MM-DD>_oncall_<slug>/`.

In both modes, [`references/ORCHESTRATOR.md`](references/ORCHESTRATOR.md) controls the same phase gates. The orchestrator embeds these rule books verbatim:

- [`README.md`](README.md) — operator-facing usage, phases, and run artifacts.
- [`references/SOLVER.md`](references/SOLVER.md) — role rules for triage, execution, evidence review, and report synthesis.
- [`references/EVAL.md`](references/EVAL.md) — the Evaluator subagent's PASS/FAIL criteria.
- [`references/PARSER_EVIDENCE.md`](references/PARSER_EVIDENCE.md) — mandatory execution and review proof for parsing and enrichment tickets.

Resolved on-disk paths after sync: `~/.cursor/skills/solve-ticket/references/<FILE>.md`.

## Data access (replaces mongo-connection)

When the Solver needs to inspect data or reproduce a bug, it uses the converted `debug-*` skills, which:

1. Export the entity's data to S3 via the **`mongodb-data-sync`** skill (`mongo-subset-export-workflows`, with a `slack_user_email`).
2. Download the export to `/tmp` and restore it into a **local ephemeral MongoDB** (`datasync_fetch.py seed`), then resolve the recorded connection with `datasync_fetch.py uri --dataset-name <dataset_name>`. The script auto-uses the `default` AWS profile for S3 — **do not** set `AWS_PROFILE` to the source environment (`preprod`/`production`) before seeding.
3. Run the service in Docker against the local seeded Mongo.

Available debug skills (read each `SKILL.md` before use): `debug-req-parser`, `debug-application-service`, `debug-candidate-parsing`, and `debug-location`. PII is already anonymized upstream by the `mongodb-data-sync` export, so no in-skill anonymization is needed.

### Candidate PDF retrieval gate

If `debug-candidate-parsing` exits with `[PDF_INPUT_REQUIRED]`, stop the investigation and use `AskQuestion` to offer:

1. Provide the full S3 URI (recommended), then rerun with `--resume-s3-uri '<s3-uri>'`.
2. Continue with resume text only, then rerun with `--allow-resume-text-fallback`.

Never choose text fallback automatically. Do not persist the user-provided URI in `runs/` artifacts because its object key may contain PII.

## Hard constraints

- **Never** publish to Jira (no `jira_add_comment` / `jira_update_issue`).
- **Never** modify, create, or delete source code files.
- Write investigation artifacts only under `runs/`, except for the local `/tmp` data and `~/hs_debug_logs` output created by the prescribed debug skills.
- **Never** expose credentials, connection strings, or raw PII in output.
- **US only** for `mongodb-data-sync` exports (`hs-mongo-data-sync-us`).
