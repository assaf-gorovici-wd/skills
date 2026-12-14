---
name: tic-ut-testing
description: Run the Workday Unit Testing checklist (SOAP Web Service calls, RaaS custom reports, WQL) against a client's live Workday tenant, classify each check PASS/FAIL/N-A, print results in-thread, and always export a "Workday Technical Prerequisites Checklist" .xlsx with placeholder Result/Date Validated/Note cells cleanly overwritten with a real value and a brief one-line note -- writing into an existing checklist when `--xlsx` is given, or auto-exporting a uniquely named `{account}_{environment}_{YYYY-MM-DD}.xlsx` from a bundled blank template otherwise. Row matching tolerates Unit Test ID drift between templates via description fallback. Prompts for account name and environment. Never runs write/mutating Workday operations (Send Grade, Send Link, Change Step/Status) or anything requiring a live UI/SSO session -- those rows are always N/A. Use when running go-live technical validation for a Workday integration, verifying Workday API access ahead of a client go-live, or filling in a UT checklist for TIC sign-off.
---

## Invocation format

```
/tic-ut-testing <account> <environment> [--cell-id ID] [--xlsx PATH] [--out-dir DIR] [--sheet NAME] [--tested-by NAME]
```

- `<account>` — required. The account_id as it appears in HSAccountSettings (e.g. `fortra`)
- `<environment>` — required. `preprod`, `staging`, `production`, or `production_de`
- `--cell-id` — optional. Overrides the cell_id lookup from HSAccountSettings
- `--xlsx` — optional. Path to an existing "Workday Technical Prerequisites Checklist" .xlsx (e.g. found in the user's Downloads folder) to write Tenant/Account/Date/Tested-by header cells and Result/Date Validated/Note rows back into. Both checklist shapes in use are supported (see **xlsx write-back** below): the single-sheet-per-run template (one `Sheet1`, reused for any environment) and the legacy multi-sheet-per-environment template (`Unit Test IMPL ` / `Unit Test Staging` / `UT Prod`). **If omitted**, a new checklist is auto-exported from the bundled blank template (see **Auto-export** below) — every run always produces an .xlsx, not just runs that point at an existing file
- `--out-dir` — optional. Directory for the auto-exported checklist when `--xlsx` is not given. Default: `~/Downloads`
- `--sheet` — optional. Overrides the target sheet name. Default: the workbook's only sheet if it has exactly one (the newer single-sheet template), otherwise the legacy environment → sheet-name mapping (`preprod` → `Unit Test IMPL `, `staging` → `Unit Test Staging`, `production`/`production_de` → `UT Prod`)
- `--tested-by` — optional. Name written to the checklist's "Tested by" header cell. Default: OS full name (falls back to the OS username)

**Examples:**
```
/tic-ut-testing fortra preprod
/tic-ut-testing fortra production
/tic-ut-testing fortra production --xlsx "~/Downloads/FORTRA- Workday Technical Prerequisites Checklist  .xlsx"
/tic-ut-testing anglicare production --out-dir ~/Desktop
```

If the account/environment aren't given, ask the user for them before running anything.

## When to use

Use this skill when a TIC needs to validate Workday technical prerequisites ahead of (or during) a client go-live:
- Running the standard Unit Testing checklist against a client's preprod or production Workday tenant
- Re-validating a checklist that has stale or template-default results before a go-live sign-off
- Confirming Workday API/RaaS/WQL access works end-to-end after an integration_config change

## How to run

```bash
/opt/homebrew/bin/python3.13 ~/.cursor/skills/tic-ut-testing/scripts/run_ut_tests.py <account> <environment> [--xlsx PATH] [--out-dir DIR]
```

(Claude Code synced copy: `~/.claude/skills/tic-ut-testing/scripts/run_ut_tests.py`)

Use `/opt/homebrew/bin/python3.13` explicitly — the project's default `python3` (via asdf) may have no version set, and this script requires 3.13+ stdlib features (no openpyxl/pandas/requests needed or used).

## What it does

1. Looks up `cell_id` from `account_settings/<environment>/<account>/config.yml` in a local `HSAccountSettings` checkout (checks `~/hiredscore/git/HSAccountSettings` then `~/git/HSAccountSettings`)
2. Fetches ATS + HCM + CRM integration config from the account-settings service (secrets already resolved — this skill only *consumes* what the service returns, it never assumes Secrets Manager is unprovisioned)
3. Merges `reports_api_config` across ATS/HCM/CRM, preferring whichever source has a **populated `report_name`** for a given key — a naive shallow merge can let an incomplete ATS-domain stub (e.g. `internal_candidate_details` with only `id_type`) shadow a working HCM report definition sharing the same key
4. Authenticates via OAuth2 refresh-token grant (same pattern as `hs-get-workday-test-data`)
5. Pulls one sample candidate ID, requisition ID, and application reference from `application_updates` (widening the date window like `hs-get-workday-test-data` does), then a worker WID from `req_association` for the sample requisition
6. Runs the **read-only** Workday SOAP Web Service battery: `Get_Integration_Systems`, `Get_Organizations`, `Get_Job_Profiles`, `Get_Locations`, `Get_Candidate_Attachments`, `Get_Positions`, `Get_Job_Postings`, `Get_Job_Application_Additional_Data`, `Get_Job_Requisitions`, `Get_Evergreen_Requisitions`, `Get_Recruiting_Agencies`, `Get_References`, `Get_Candidates` (+ subfield checks: `Resume_Data`, `Resume_Attachment_Data`, `Questionnaire_Response_Data`, `Personal_Information_Data`, `Ethnicity_Reference`, `Gender_Reference`, `Veterans_Status_Reference`, `Disability_Status_Reference`), `Get_Assess_Candidate`, `Get_Workers` — service path and API version per operation come from the config's `operations_with_specific_api_version_workday` map, request bodies are modeled on `http-requests-collections` → `bruno_collections/Workday API/SOAP`
7. Runs the RaaS custom reports: `req_association`, `candidate_history`, `application_questions`, `application_status_events` ("Business Steps", via `Execute_Report` SOAP POST), `worker_by_id` ("Users"), `application_recovery_report` ("Application Monitoring"), `application_updates`, `requisition_updates` (SOAP POST), `internal_candidate_details` (SOAP POST), `internal_candidate_job_history` — modeled on the `raas` / `raas wsdl` templates in the same repo
8. Runs a WQL query against `/ccx/api/wql/v1/{tenant}/data` to validate prospect consent field access
9. Classifies every check `PASS` / `FAIL` (with the HTTP status, SOAP fault string, or missing-config reason) — a demographic subfield absent on the one sampled candidate is reported `FAIL` with a note suggesting a re-run against a different candidate, since a single sample can't tell data-absence apart from an access issue
10. Marks rows that require a write operation, live UI session, or browser SSO flow as `N/A` and **never executes them** — Send Grade, Send Link, Change Step/Status, UI Configuration/permissions, Studio Project Notifications, and SSO validation
11. Always fills in the header (Tenant/Account/Date Executed/Tested by) and patches the Result / Date Validated / Note columns in the matching sheet — either directly in the `--xlsx` file given, or in a freshly auto-exported checklist (see **Auto-export** and **xlsx write-back** below)

## Auto-export

When `--xlsx` is not given, the script copies the blank checklist template bundled at `assets/templateforUTtestingSkill.xlsx` to `--out-dir` (default `~/Downloads`) as `{account}_{environment}_{YYYY-MM-DD}.xlsx`, then runs the same header/row write-back against that new file. This means every run always produces a checklist report to hand off or attach to a go-live ticket — you don't need to already have a checklist file on hand. Re-running the same account/environment/day overwrites that day's auto-exported file (the filename is only unique per account+environment+date, not per run).

## xlsx write-back

`scripts/xlsx_writer.py` edits the target sheet's XML **inside the .xlsx zip directly** — `openpyxl`/`pandas` are not assumed to be available. It:
- Resolves the sheet to patch via `_resolve_sheet_name`: an explicit `--sheet` always wins; otherwise a workbook with exactly one sheet is used as-is (the single-sheet-per-run template), and a multi-sheet workbook falls back to the legacy environment → tab-name mapping
- Finds each row primarily by **Unit Test ID (column A) + a description substring (column C)** — several IDs repeat across different tests in the standard template (e.g. `HS-US-04`/`HS-US-05` are reused for both UI Configuration and WebService API rows), so the description substring disambiguates. When no row has that exact ID *and* description, falls back to the first row whose description matches regardless of ID — real client checklists' Unit Test ID numbering can drift from what this script assumes (e.g. a legacy template's RaaS section numbered `HS-US-21`..`28` instead of the newer template's `HS-US-22`..`29` for the exact same eight report rows); without the fallback, every result for a shifted section is silently dropped as "not found" instead of being written under the row's actual ID
- Reuses the workbook's **existing** shared-string index for `PASS`/`FAIL`/`N/A` when one already exists, and **appends a new one** (updating `sharedStrings.xml`'s `count`/`uniqueCount`) when it doesn't — a genuinely blank template (e.g. one whose Result column only shows instructional placeholder text like `PASS/FAIL/ NA` rather than a real filled-in example) has no pre-existing standalone `PASS`/`FAIL`/`N/A` string to reuse
- `patch_header()` fills the title block (Tenant/Account/Date Executed/Tested by, cells B2–B5) using the same sheet-resolution logic
- Writes new Date Validated / Note text as `inlineStr` cells so `sharedStrings.xml` is only touched when a genuinely new Result value must be added
- Cell matching/replacement (`_cell_pattern`) is attribute-order-agnostic — it doesn't assume `s="..."` immediately precedes the closing tag, so re-patching an already-patched cell (or one that starts with pre-filled example text) overwrites it in place instead of leaving a duplicate cell reference (invalid OOXML that forces an Excel repair prompt)
- Rewrites the zip preserving every other file byte-for-byte (only the target sheet's XML, and `sharedStrings.xml` when new strings were added, change)

The standard checklist template reserves `HS-US-20` for a single `Personal_Information_Data` row — not one row per demographic subfield — so `run_ut_tests.py`'s `build_xlsx_updates()` merges the five HS-US-20 console-level checks (`Personal_Information_Data`, `Ethnicity_Reference`, `Gender_Reference`, `Veterans_Status_Reference`, `Disability_Status_Reference`) into one update targeting that row. The merged **Result is `FAIL` if any subfield failed**, not just whichever field is treated as primary — reporting the row `PASS` whenever `Personal_Information_Data` itself passed would hide a genuine per-subfield gap behind an all-clear result. The merged **Note is a compact `field: result` list** (e.g. `Personal_Information_Data: PASS; Ethnicity_Reference: FAIL; ...`), with a single one-line caveat appended only when at least one subfield failed — not each subfield's full explanatory sentence concatenated together.
Rows whose (ID, description) pair can't be found are skipped with a warning in the summary rather than aborting the whole write. This is **expected and not an error** when running against the newer single-sheet template, which only includes automatable checks — it has no rows at all for Send Grade/Send Link/Change Step/UI Configuration/UI permissions/Reference IDs/SSO validation, so those always show up as "not found" there. **Review the diff / open the file after running** regardless — both template shapes have been validated (a hidden `Unit Test IMPL ` sheet plus visible `Unit Test Staging` and `UT Prod` sheets; and a single `Sheet1` reused per run), but a differently-structured checklist may not match any rows.

## Safety

This skill is **read-only against Workday** by construction:
- Every SOAP/RaaS/WQL call it makes is a `Get_*` / report / query operation
- It never calls `Send_Grade`, any status/step change operation, or any other Workday write
- The xlsx write-back only ever touches Result/Date Validated/Note cells in one sheet of a file the user explicitly points it at (`--xlsx`) or a fresh copy of the bundled blank template it creates itself (auto-export) — it never touches the source Workday tenant, and never edits any other file on disk

Sample data (candidate names, application content) is real production/preprod PII once account_id + environment resolve to a live tenant — this skill only ever prints/stores **IDs** (candidate ID, req ID, WID), never full names or other PII, in its output.

## Troubleshooting

**"Could not find cell_id"** — pass `--cell-id` explicitly, or check that `account_settings/<environment>/<account>/config.yml` exists in your `HSAccountSettings` checkout.

**"OAuth2 credentials missing from ATS config"** — Secrets Manager hasn't been provisioned for this account/environment yet (common right after an `account_settings` PR merges but before the secrets exist). Check with platform-cloud / whoever owns account provisioning.

**"ATS config ... has no 'base_url'/'tenant'"** — the account-settings service returned a config for this account/environment/cell, but it's missing the Workday connection details entirely (not just secrets) — the integration hasn't been fully configured yet, e.g. an account whose `account_settings` entry exists but hasn't been connected to a live tenant for this environment. Confirm with whoever owns account-settings before re-running; this is not a bug in the script.

**A report FAILs with "Report not found=urn:com.workday.report/..."** — the report isn't deployed under that `report_user` in this environment (a real integration gap, not a bug in this skill — seen for `HiredScore_Candidate_History` in at least one preprod tenant).

**Demographic subfield rows (Ethnicity/Gender/Veteran/Disability) FAIL** — the sampled candidate may simply not have that self-ID on file. Re-run against a different candidate (or extend the script to sample several) before concluding it's an access/config issue.

**"bundled blank template not found"** — the skill's `assets/templateforUTtestingSkill.xlsx` is missing from the installed copy; re-sync the skill from hs-ai-knowledge, or pass `--xlsx` to point at an existing checklist instead.

**xlsx write-back reports rows "not found"** — if it's one of the write/UI/SSO checks and the target file is the single-sheet-per-run template, this is expected (that template doesn't include those rows at all). Otherwise, the checklist's Unit Test ID / description text doesn't match what this skill expects; open the sheet and compare column A/C against the IDs/`match` strings in `run_ut_tests.py`.

## Requirements

- Python 3.13+ (use `/opt/homebrew/bin/python3.13` explicitly)
- No external dependencies (stdlib only)
- Must be on VPN or internal network to reach account-settings and the client's Workday tenant
- A local `HSAccountSettings` checkout (for the `cell_id` lookup)
