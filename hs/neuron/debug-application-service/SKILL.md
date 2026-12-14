---
name: debug-application-service
description: Debug application_service locally by running it in a Docker container against a real environment. Use when the user wants to debug, test, or re-run application enrichment for a specific Application, CRM Candidate, or Employee, or asks about running application_service locally with Docker.
---

# Debug Application Service Locally

Spin up the pre-built `application-service` Docker image from ECR, run the full ApplicationProcessor enrichment pipeline (DAG-based enrichers for samurai_json, distance, companies, skills, etc.) against data exported from a real environment via **`mongodb-data-sync`** (no direct production/preprod connection).

Data is fetched with the file-based data-sync flow: the account's data is exported to S3 by the `mongodb-data-sync` Argo workflow, downloaded to `/tmp`, and restored into a **local ephemeral MongoDB** that the debug run and the in-container service code use. There is **no** `launch.json`, **no** MongoDB Atlas credentials, and **no** direct production/preprod connection anywhere.

> **Scope — parse/enrich only (not grade):** This skill reproduces the **enrichment / parse** pipeline (the `batch_application_tasks_runner` `parse_application` layer): it runs the enricher DAG and refreshes parsed/enriched fields such as `samurai_json.extracted_certifications`. It does **NOT** recompute the downstream grading cache `grade_data.*` (that is the `calc_application` / re-grade layer). So for a "wrong value persists after re-parse" symptom, the source field can look clean here while the customer-visible value (read from `grade_data.*`) stays stale. On startup the run prints a **`[STALE DERIVED FIELD]`** warning when a `grade_data.*` field holds values its `samurai_json` source no longer supports — in that case the fix is a re-grade (`calc_application`), not a re-parse. See the `solve-ticket` SOLVER.md "source layer vs derived layer" rule (attribution category (d)).

This skill consumes existing application and `resume_as_text` data; it does not fetch or parse the resume PDF. If an investigation requires PDF bytes or Poppler layout, use `debug-candidate-parsing` and follow its PDF retrieval decision gate.

## Required Inputs

| Input | Required | Example | Notes |
|-------|----------|---------|-------|
| Account ID | Yes | `arizona_wd` | Resolved internal account id. |
| Application ID | Yes | `ACNATCI-4876908-S1866476` | The application to debug. |
| Environment | Yes | `production`, `preprod`, `production_de` | Source environment of the export. |
| Cell | Yes | `0000`, `0001`, `0002`, `0003` | Source cell of the export. |
| Slack email | Yes | `you@workday.com` | Required by `mongodb-data-sync`. |
| Requisition ID | No | `REQ-12345` | Auto-detected from application. |
| Entity Type | No | `application`, `crm_candidate`, `employee` | `application`. |
| Dataset name | No | `app-arizona-4876908` | Unique S3 dataset name (auto-generate if omitted). |
| ECR Image Tag | No | `master`, or a commit SHA | Defaults to `master`. |

Region is **US only** (`mongodb-data-sync` exports to `hs-mongo-data-sync-us`).

## Workflow

### Step 1: Check Docker is Running

```bash
docker info 2>&1 | head -3
```

If not running, tell the user to start Docker Desktop.

### Step 2: Authenticate with ECR

```bash
AWS_CONTEXT_SCRIPT=~/.cursor/skills/debug-application-service/scripts/aws_context.py
RUNTIME_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" runtime-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"
ECR_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" ecr-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"

python "$AWS_CONTEXT_SCRIPT" preflight \
  --environment "${ENVIRONMENT}" --cell "${CELL}"

AWS_PROFILE="$ECR_AWS_PROFILE" AWS_DEFAULT_REGION=us-east-1 \
  aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin 749425658711.dkr.ecr.us-east-1.amazonaws.com
```

### AWS profiles (three roles — do not conflate)

| Step | Profile | Why |
|------|---------|-----|
| Host S3 download (`datasync_fetch.py seed`) | `default` (auto-selected) | `hs-mongo-data-sync-us` lives in the production-qa/tooling AWS account |
| ECR image pull | `default` | ECR registry account `749425658711` |
| Docker runtime (SageMaker, source S3, secrets) | `default` for cell `0000`; `${ENVIRONMENT}` for other cells | Legacy account `749425658711` or cell-services account `992382387429` |

`datasync_fetch.py` **automatically** uses `default` when `AWS_PROFILE` is `preprod`, `production`, or `dev-dplane`. Override with `HS_DATASYNC_AWS_PROFILE` or `--aws-profile`.

`aws_context.py preflight` verifies the selected runtime profile resolves to the expected account. For an enricher that requires SageMaker, append its model name as `--model-name <model-name>` so the endpoint is also checked before Docker. Routing depends on environment + cell, never the customer account ID. Use `HS_DEBUG_RUNTIME_AWS_PROFILE` and `HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID` only for explicit exceptions.

If preflight returns `ExpiredToken`, refresh with `aws sso login --profile okta2aws` (or your source profile) and repeat.

Do **not** export `AWS_PROFILE=preprod` (or `production`) before `datasync_fetch.py seed` — those profiles cannot read the data-sync bucket.

### Step 3: Export the Application's data via mongodb-data-sync and seed a local Mongo

Follow the **`mongodb-data-sync`** skill (`~/.cursor/skills/mongodb-data-sync/SKILL.md`) to export the account's data to S3. Trigger `mongo-subset-export-workflows` via the Capybara MCP with:

- `source_environment` = the env, `cell_id` = the cell, `account_id` = the resolved account id
- `action_type` = `sync_req`, `ids` = the **requisition id** of the application — for `<REQ>_<CANDIDATE>`-style application ids such as `AHAREQ352997_AHACAN2427837` this is the part before the `_` (`AHAREQ352997`); otherwise use the application document's `req_id` — `include_setting_tables` = `Yes`. A req export pulls the requisition **and all of its applications**, so the application you want is included; select it afterwards by id.
- `dataset_name` = a unique name, `slack_user_email` = the user's Workday email

> ⚠️ **Do not use `action_type=sync_candidate`.** The export workflow runs `sync_anonymized_data.py`, which has **no `sync_candidate` handler** — it silently falls through to a requisition lookup (`req.find_one({_id: <id>})`). An application/candidate id matches no requisition, so nothing is synced and the workflow finishes with an **empty S3 dataset** (`datasync_fetch.py seed` then reports `No objects under s3://…`). Use `sync_req` with the requisition id (or `sync_pipeline` for a full pipeline export, which ignores `ids`).

This is **fire-and-forget**: wait for the Slack notification that the export wrote to `s3://hs-mongo-data-sync-us/<dataset_name>/`. Requires VPN + RBAC for the `mongo-data-sync-workflows` namespace.

Then download the export and seed a local ephemeral MongoDB:

```bash
python ~/.cursor/skills/debug-application-service/scripts/datasync_fetch.py seed \
  --dataset-name '<dataset_name>' \
  --source-environment '<environment>' \
  --source-cell '<cell>'

export LOCAL_MONGO_URI="$(python ~/.cursor/skills/debug-application-service/scripts/datasync_fetch.py uri \
  --dataset-name '<dataset_name>')"
```

This remaps the export's `*_local` databases to the source environment and resolves `LOCAL_MONGO_URI` from the dataset's seed manifest.

### Step 4: Pull the Image

```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/application-service:master
```

To list recent tags:
```bash
aws ecr describe-images --repository-name application-service --region us-east-1 \
  --query 'sort_by(imageDetails, &imagePushedAt)[-5:].{tags: imageTags, pushed: imagePushedAt}' --output json
```

### Step 5: Run the Debug Script in the Container

The script connects to the **local seeded MongoDB** (no Atlas), fetches the Application (+ requisition + account settings), monkeypatches the HS service code onto the same local Mongo, patches the enrichment pipeline for local execution, and runs the full `ApplicationProcessor`.

**Critical mounts and env vars required:**
- `LOCAL_MONGO_URI` — the URI read from the dataset's seed manifest
- `--add-host host.docker.internal:host-gateway` — lets the container reach the host-published local mongo
- `~/.aws` — AWS credentials (for S3 access, model downloads)
- `HSAccountSettings` — account settings YAML files
- `HSConfiguration` — config loader (added to PYTHONPATH)
- `~/hiredscore_grading_data` — model data files (optional, enrichers needing models will fail gracefully without it)
- `debug_application_service.py` + `aws_context.py` + `datasync_fetch.py` — the debug script, AWS resolver, and local data-sync helper
- `local_debug_logger.py` — bundled debug logging helper
- `~/hs_debug_logs` — host directory for debug log output

```bash
docker run --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e USER='${SYSTEM_USER_NO_DOTS}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e MODEL_MANAGER_PATH=/tmp/model_manager \
  -e UNVERSIONED_MODELS_PATH=/opt/application-service/data \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/debug_application_service.py:/home/app/debug_application_service.py \
  -v ~/.cursor/skills/debug-application-service/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  -v ~/hiredscore_grading_data:/opt/application-service/data:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/application-service:master \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_application_service.py \
    --account-id '${ACCOUNT_ID}' \
    --application-id '${APPLICATION_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}'"
```

**Variable substitution guide:**
- `${LOCAL_MONGO_URI}` — read from the dataset's seed manifest
- `${SYSTEM_USER_NO_DOTS}` — system username with dots removed (e.g. `danielstarobinski`)
- `${ACCOUNT_ID}` — the account (e.g. `arizona_wd`)
- `${APPLICATION_ID}` — the application `_id` (supports exact, ObjectId, and prefix matching)
- `${ENVIRONMENT}` / `${CELL}` — source environment/cell of the export
- `${RUNTIME_AWS_PROFILE}` — resolved by `aws_context.py` from environment + cell
- No database credentials are passed to the container — the local seeded Mongo has no auth.

**Optional flags to append:**
- `--req-id 'REQ-12345'` — fetch a specific requisition
- `--no-external-services` — skip enrichers that call internal microservices (ContactInfo, EmployeeLocation)
- `--entity-type crm_candidate` or `--entity-type employee` — process as CRM candidate or employee
- `--dry-run` — fetch and display application without running enrichment
- `--save-output /tmp/result.json` — save enriched application JSON (use `-v` to mount out)
- `--enricher COMPANY` — run a single enricher in isolation (see "Debugging Individual Enrichers" below)
- `--list-enrichers` — show all available enrichers grouped by category, then exit
- `--verbose` / `-v` — enable DEBUG-level logging and per-enricher execution tracing (no code changes needed)

### Step 6: Interpret Output

The script runs in 6 phases:
1. **Setting environment variables** — local-Mongo placeholders, SERVICES_ENVIRONMENT, etc.
2. **Applying patches** — Redis (profiling disabled), REPORTER (metrics disabled), get_models_path, education brain resources (S3 stubbed when unavailable), enricher cache (DynamoDB disabled)
3. **Connecting to the local seeded MongoDB** — pymongo connection to the data-sync-seeded local Mongo; HS service code is monkeypatched onto the same local Mongo
4. **Fetching data** — Application (exact/_id/prefix), Requisition (auto-detected or explicit), Account Settings (searched in shared DB then account DB, all local)
5. **Building ApplicationProcessor** — via `application_processor_factory.build_application_service()`, wires all enricher groups (candidate, application, CRM, employee)
6. **Running enrichment** — executes the enricher DAG via `TopologyEnrichment`

Look for:
- **`[OK]`** — phase succeeded
- **`[ERROR]`** — phase failed, see message
- **`[WARN]`** — non-fatal issue (e.g. requisition not found, account settings not found)
- **`[INFO]`** — informational (e.g. running without requisition)
- **`[LOCAL-DEBUG]`** — a debug log step was written to disk (see Debug Logs below)
- **Enrichment Diff** — before/after comparison of fields, samurai_json, and enrichment-specific fields

### Step 7: Interactive Shell (Optional)

Drop the `-c "..."` part and use an interactive shell:
```bash
docker run -it --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e MODEL_MANAGER_PATH=/tmp/model_manager \
  -e UNVERSIONED_MODELS_PATH=/opt/application-service/data \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-application-service/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  -v ~/hiredscore_grading_data:/opt/application-service/data:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/application-service:master
```

Then run the debug script manually or use a Python REPL.

## Debugging Individual Enrichers

When an issue is in a specific enricher, run it in isolation to see exactly what it reads, computes, and writes.

### Step 1 — List available enrichers

Append `--list-enrichers` to the docker run command. Output shows every enricher grouped by category (`candidate`, `application`, `crm_candidate`, `employee`) with class name and DAG prerequisites.

### Step 2 — Run a single enricher

Append `--enricher <NAME>` where `<NAME>` is the enricher name (e.g. `COMPANY`, `IS_REHIRE_OR_INTERNAL`), the class name (e.g. `IsRehireOrInternalEnricher`), or a partial match (e.g. `rehire`).

The script will:
1. **prepare_data()** — show the fields the enricher extracts from the application.
2. **_enrich()** (via `enrich_application`) — run the enricher logic with timing.
3. **update_result()** — merge the result and show which application fields changed.

Example:
```bash
  ... \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_application_service.py \
    --account-id '${ACCOUNT_ID}' \
    --application-id '${APPLICATION_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}' \
    --enricher IS_REHIRE_OR_INTERNAL"
```

Combine with `--verbose` for full DEBUG-level logging from inside the enricher.

## Increasing Verbosity (No Code Changes)

The `--verbose` / `-v` flag enables DEBUG-level logging **without modifying any application-service code**. It works by:

1. Setting the Python stdlib root logger to `DEBUG` (captures all HS module logs).
2. Patching `config_loader.HS_CONFIG["default"]["log_level"]` to `"debug"` so `LoggingService.debug(...)` calls inside enrichers are printed.
3. Wrapping every enricher's `enrich_application()` method at runtime to print per-enricher timing and success/failure status.

This is useful during full pipeline runs to see which enricher is slow, failing, or producing unexpected output. Noisy libraries (urllib3, botocore, pymongo, etc.) are automatically suppressed.

## Script Flags

| Flag | Description |
|------|-------------|
| `--account-id` | Required. Account ID in MongoDB. |
| `--application-id` | Required. Application `_id` to debug. Supports exact, ObjectId, and prefix matching. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. The target is always the local seeded Mongo (`LOCAL_MONGO_URI`). |
| `--username` | Deprecated/ignored. The local seeded Mongo has no auth. |
| `--req-id` | Optional. Requisition ID. If omitted, auto-detected from application fields (`req_id`, `job_req_id`, `requisition_id`). |
| `--no-external-services` | Skip enrichers that call internal microservices (ContactInfo, EmployeeLocation). Useful when no VPC access. |
| `--entity-type` | Process as `application` (default), `crm_candidate`, or `employee`. |
| `--dry-run` | Fetch and display the Application without running enrichment. |
| `--save-output FILE` | Save enriched application JSON to a file inside the container (use `-v` to mount out). |
| `--enricher NAME` | Run a single enricher in isolation. Accepts enricher name, class name, or partial match. |
| `--list-enrichers` | List all enrichers grouped by category with prerequisites, then exit. |
| `--verbose` / `-v` | Enable DEBUG logging and per-enricher tracing. No application-service code changes needed. |
| `--no-debug-logs` | Disable step-by-step debug logging to disk. |
| `--debug-logs-dir DIR` | Override debug log output directory (default: `/tmp/hs_debug_logs`). |

## Debug Logs

By default, the script writes structured JSON logs for every major pipeline step to `~/hs_debug_logs/application_service/{run_id}/` on the host (via the Docker volume mount).

### Log Files

Each pipeline step produces a numbered JSON file. For a full enrichment run, expect files like:

| File Pattern | Content |
|------|---------|
| `01_application_fetched.json` | Application metadata (ID, account, environment) |
| `02_before_state.json` | Full application document before enrichment |
| `03_processor_start.json` | Enrichment pipeline start metadata |
| `04_topology_{category}_start.json` | Enricher list for each DAG category (candidate, application, etc.) |
| `enricher_{NAME}_prepare_data.json` | Input data extracted by each enricher's `prepare_data()` |
| `enricher_{NAME}_result.json` | Each enricher's output + execution time |
| `enricher_{NAME}_error.json` | Enricher failure details (if any) |
| `security_clearance_input.json` | Resume text sent to security clearance model |
| `security_clearance_prediction.json` | Raw model prediction output |
| `topology_{category}_done.json` | Category completion + total time |
| `processor_done.json` | Changed fields summary |
| `final_enriched_output.json` | Full enriched application document |
| `_summary.json` | Index of all steps with timestamps |

The exact step numbering depends on which enrichers run and their DAG execution order.

### Reading Debug Logs

After a run, inspect logs on the host:
```bash
ls ~/hs_debug_logs/application_service/
# Shows run directories like 20260215_143022/

cat ~/hs_debug_logs/application_service/20260215_143022/_summary.json
# Shows all steps with timestamps

# View a specific enricher's result:
cat ~/hs_debug_logs/application_service/20260215_143022/*COMPANY_result*.json | python -m json.tool

# List all enricher results with timing:
grep -l "enricher_.*_result" ~/hs_debug_logs/application_service/20260215_143022/*.json
```

To disable debug logs (e.g., for faster runs), pass `--no-debug-logs`.

## Data Privacy

Input data is exported and anonymized upstream by the `mongodb-data-sync` flow before it reaches this skill, so no in-script PII anonymization is performed.

## Important Notes

- **Enricher cache is disabled** — the script sets `HS_ENRICHER_CACHE_MGR_ENABLED=0` since DynamoDB is not available locally.
- **Profiling and metrics are disabled** — Redis (profiling) and REPORTER (DataDog metrics) are patched to no-ops.
- **Some enrichers need internal services** — ProfessionsAPI, SkillsService, CompanyDB, etc. are internal to the VPC. These enrichers will fail if you're running from outside the VPC. Use `--no-external-services` to skip the most common ones. Other enrichers may still fail; failures are caught and partial results are shown.
- **Models data** — mount `~/hiredscore_grading_data` for enrichers that need model files (Seniority, HighestDegree, etc.). If the directory doesn't exist, omit the `-v` mount line and those enrichers will fail gracefully.
- **Account settings** — loaded from `HSAccountSettings` YAML hierarchy (primary source via `hs_gimme.account_settings_manager.get_account_settings`). Falls back to MongoDB (`shared_{env}.account_settings`, `shared_{env}.accounts`, `{account_id}_{env}.account_settings`). If neither works, minimal settings are used but enrichers like COMPANY and IS_REHIRE_OR_INTERNAL will fail.

## Data-Sync Guardrails

1. **US only** — `mongodb-data-sync` exports to `hs-mongo-data-sync-us`; reject EU-region requests.
2. **Slack required** — always pass a `@workday.com` `slack_user_email`; exports are async/fire-and-forget.
3. **RBAC + VPN** — the export workflow needs the `mongo-data-sync-workflows` namespace RBAC and VPN; if a trigger is rejected, tell the user to check permissions.
4. **No credentials anywhere** — no `launch.json`, no Atlas password, no `--env-file` creds. The local seeded Mongo has no auth, and the data never leaves the user's machine after download.
5. **Ephemeral data** — the local mongo container (`hs-debug-local-mongo`) and `/tmp/hs_debug_data/<dataset_name>/` are throwaway; remove them when done.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Docker not running | Start Docker Desktop. |
| ECR login fails | Check `aws sts get-caller-identity`. May need to refresh SSO session. |
| Image not found | The repo is `application-service` (hyphen). Check tags with `aws ecr describe-images`. |
| Export workflow rejected | Check RBAC for `mongo-data-sync-workflows` (`cell_event_router_get_my_permissions`) and that VPN is connected. |
| `datasync_fetch.py seed` finds no S3 objects | The export hasn't finished (wait for the Slack notification), the `dataset_name` is wrong, or the export ran with `action_type=sync_candidate` (unimplemented in `sync_anonymized_data.py` — it syncs nothing for an application/candidate id; re-export with `sync_req` + the requisition id). |
| Local mongo unreachable from container | Ensure `--add-host host.docker.internal:host-gateway` is set and `hs-debug-local-mongo` is running (`docker ps`). |
| `get_models_path` returns None | The script patches this automatically. If running manually, set `MODEL_MANAGER_PATH=/tmp/model_manager`. |
| AWS routing or credentials error | Run `aws_context.py preflight`. Cell `0000` must use account `749425658711`; other cells must use `992382387429`. For S3 download, keep `default` (auto-selected by `datasync_fetch.py`). If `ExpiredToken`, run `aws sso login --profile okta2aws`. Mount `~/.aws` and pass the resolved `RUNTIME_AWS_PROFILE` to Docker. |
| Application not found | The script tries exact _id, ObjectId, prefix regex. Check the DB name printed in output. |
| Enricher fails with service timeout | Internal services (Professions, Skills, CompanyDB) are not reachable from outside VPC. Use `--no-external-services` or accept partial results. |
| Redis / REPORTER errors | Should be auto-patched. If not, ensure patches run before any `hs_application_processor` imports. |
| Slow on Apple Silicon | Expected — the image is `linux/amd64` and runs under Rosetta emulation. |
| Account settings not found | Check that `~/hiredscore/git/HSAccountSettings` is mounted and contains the account's YAML files. Falls back to MongoDB then minimal settings. |
| SageMaker endpoint not found | Add the enricher's model as `--model-name <model-name>` to `aws_context.py preflight`. The runtime patch excludes legacy cell `0000` and includes non-legacy cells. |
