---
name: debug-candidate-parsing
description: Debug candidate_parsing locally by running it in a Docker container against a real environment. Use when the user wants to debug, test, or re-run candidate parsing for a specific Application or CRM Candidate, or asks about running candidate_parsing locally with Docker.
---

# Debug Candidate Parsing Locally

Spin up the pre-built `candidate-parsing` Docker image from ECR, run the full parsing pipeline (with Poppler PDF extraction) in **read-only mode** against data exported from a real environment via **`mongodb-data-sync`** (no direct production/preprod connection).

Data is fetched with the file-based data-sync flow: the account's data is exported to S3 by the `mongodb-data-sync` Argo workflow, downloaded to `/tmp`, and restored into a **local ephemeral MongoDB** that the debug run and the in-container service code use. There is **no** `launch.json`, **no** MongoDB Atlas credentials, and **no** direct production/preprod connection anywhere.

## Required Inputs

| Input | Required | Example | Notes |
|-------|----------|---------|-------|
| Account ID | Yes | `arizona_wd` | Resolved internal account id. |
| Application ID | Yes | `ACNATCI-4876908-S1866476` | The application/candidate to debug. |
| Environment | Yes | `production`, `preprod`, `production_de` | Source environment of the export. |
| Cell | Yes | `0000`, `0001`, `0002`, `0003` | Source cell of the export. |
| Slack email | Yes | `you@workday.com` | Required by `mongodb-data-sync`. |
| Dataset name | No | `cand-arizona-4876908` | Unique S3 dataset name (auto-generate if omitted). |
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
AWS_CONTEXT_SCRIPT=~/.cursor/skills/debug-candidate-parsing/scripts/aws_context.py
RUNTIME_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" runtime-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"
ECR_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" ecr-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"
MODEL_ENVIRONMENT="${ENVIRONMENT}"
if [ "$ENVIRONMENT" = "production_de" ]; then
  MODEL_ENVIRONMENT="${HS_RESUME_PARSER_SM_FALLBACK_ENV:-production}"
fi

python "$AWS_CONTEXT_SCRIPT" preflight \
  --environment "${ENVIRONMENT}" --cell "${CELL}" \
  --model-environment "$MODEL_ENVIRONMENT" \
  --model-name llm-resume-parser-model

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

`aws_context.py preflight` verifies the selected runtime profile resolves to the expected account and that the cell-aware resume-parser endpoint is `InService`. Routing depends on environment + cell, never the customer account ID. Use `HS_DEBUG_RUNTIME_AWS_PROFILE` and `HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID` only for explicit exceptions.

If preflight returns `ExpiredToken`, refresh with `aws sso login --profile okta2aws` (or your source profile) and repeat.

Do **not** export `AWS_PROFILE=preprod` (or `production`) before `datasync_fetch.py seed` — those profiles cannot read the data-sync bucket.

### Step 3: Export the candidate's data via mongodb-data-sync and seed a local Mongo

Follow the **`mongodb-data-sync`** skill (`~/.cursor/skills/mongodb-data-sync/SKILL.md`) to export the account's data to S3. Trigger `mongo-subset-export-workflows` via the Capybara MCP with:

- `source_environment` = the env, `cell_id` = the cell, `account_id` = the resolved account id
- `action_type` = `sync_req`, `ids` = the **requisition id** of the application — for `<REQ>_<CANDIDATE>`-style application ids such as `AHAREQ352997_AHACAN2427837` this is the part before the `_` (`AHAREQ352997`); otherwise use the application document's `req_id` — `include_setting_tables` = `Yes`. A req export pulls the requisition **and all of its applications**, so the application you want is included; you then select it below with `--application-id`.
- `dataset_name` = a unique name, `slack_user_email` = the user's Workday email

> ⚠️ **Do not use `action_type=sync_candidate`.** The export workflow runs `sync_anonymized_data.py`, which has **no `sync_candidate` handler** — it silently falls through to a requisition lookup (`req.find_one({_id: <id>})`). An application/candidate id matches no requisition, so nothing is synced and the workflow finishes with an **empty S3 dataset** (`datasync_fetch.py seed` then reports `No objects under s3://…`). Always export by `sync_req` with the requisition id.

This is **fire-and-forget**: wait for the Slack notification that the export wrote to `s3://hs-mongo-data-sync-us/<dataset_name>/`. Requires VPN + RBAC for the `mongo-data-sync-workflows` namespace.

Then download the export and seed a local ephemeral MongoDB:

```bash
python ~/.cursor/skills/debug-candidate-parsing/scripts/datasync_fetch.py seed \
  --dataset-name '<dataset_name>' \
  --source-environment '<environment>' \
  --source-cell '<cell>'

export LOCAL_MONGO_URI="$(python ~/.cursor/skills/debug-candidate-parsing/scripts/datasync_fetch.py uri \
  --dataset-name '<dataset_name>')"
```

This remaps the export's `*_local` databases to the source environment (for example, `arizona_wd_local` to `arizona_wd_production`) and resolves `LOCAL_MONGO_URI` from the dataset's seed manifest.

### Step 4: Pull the Image

```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/candidate-parsing:master
```

Note: the repo name is `candidate-parsing` (with a hyphen). If you need a specific version:
```bash
aws ecr describe-images --repository-name candidate-parsing --region us-east-1 \
  --query 'sort_by(imageDetails, &imagePushedAt)[-5:].{tags: imageTags, pushed: imagePushedAt}' --output json
```

### Step 5: Run the Debug Script in the Container

The script connects to the **local seeded MongoDB** (no Atlas), monkeypatches the HS service code onto the same local Mongo, patches the pipeline for read-only operation, and runs the full `ParseResumeHybridWorkflow`.

**Critical mounts and env vars required:**
- `LOCAL_MONGO_URI` — the URI read from the dataset's seed manifest
- `--add-host host.docker.internal:host-gateway` — lets the container reach the host-published local mongo
- `~/.aws` — AWS credentials (for S3 resume fetching and tokenizer download)
- `HSAccountSettings` — account settings YAML files
- `HSConfiguration` — config loader (added to PYTHONPATH)
- `debug_application.py` + `aws_context.py` + `datasync_fetch.py` — the debug script, AWS resolver, and local data-sync helper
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
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/debug_application.py:/home/app/debug_application.py \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/candidate-parsing:master \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_application.py \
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

### Step 6: Interpret Output

The script runs in 6 phases:
1. **Setting environment variables** — local-Mongo placeholders for HS modules
2. **Connecting to the local seeded MongoDB** — pymongo connection to the data-sync-seeded local Mongo; HS service code is monkeypatched onto the same local Mongo
3. **Fetching Application** — tries exact _id, ObjectId, then prefix regex
4. **Patching pipeline** — `get_models_path` patched, `CandidateParsingWorkflowFactory` patched for direct DB + read-only writes
5. **Building pipeline** — constructs `ParseResumeHybridWorkflow` via the factory
6. **Running pipeline** — ATS parsing + resume parsing (Poppler PDF extraction + LLM) + merge

Look for:
- **`[OK]`** — phase succeeded
- **`[ERROR]`** — phase failed, see message
- **`[PATCHED]`** — factory/write was monkey-patched
- **`[SKIPPED]`** — a MongoDB write was prevented (read-only mode)
- **`[LOCAL-DEBUG]`** — a debug log step was written to disk (see Debug Logs below)
- **`[PDF_INPUT_REQUIRED]`** — PDF retrieval failed and the run stopped for a user decision
- **`[FALLBACK]`** — S3 / resume storage failed; resume text from Mongo → LLM, then **ATS workflow + `ResumeMerger` + `apply_field_limits`** (same merge semantics as hybrid). Poppler/PDF extraction is still skipped.
- **Diff Summary** — before/after comparison of experience, education, sources

### PDF Retrieval Decision Gate

If S3 / resume storage is inaccessible (e.g., `NoCredentialsError`, `AccessDenied`, `NoSuchKey`, `ResumeStorageException`, network errors), the script exits with code `2` and prints `[PDF_INPUT_REQUIRED]`. It does **not** automatically continue with resume text.

When this marker appears, use `AskQuestion` to ask the user to choose:

1. **Provide the full S3 URI (recommended)** — preserves PDF bytes and Poppler layout. If selected, ask for the complete `s3://bucket/key` value, then rerun with `--resume-s3-uri '<s3-uri>'`.
2. **Continue with resume text only** — rerun with `--allow-resume-text-fallback`.

Do not infer or reconstruct the original URI without user confirmation. Do not write a user-provided URI to investigation reports or other persistent artifacts because its object key may contain PII.

`--resume-s3-uri` overrides the selected attachment's bucket and object key **in memory only**; it does not modify MongoDB. If that URI also fails, stop and present the same choice again.

### Resume Text Fallback Behavior

Text fallback runs only after the user explicitly chooses it and the command includes `--allow-resume-text-fallback`. The exception **chain** is inspected (e.g. `DeadEndError` wrapping `ResumeStorageException`), not only the outer exception.

Resume text is resolved in order:

1. **`application.samurai_json.resume_as_text`** — if present on the application document before re-parse.
2. **`resume` collection** — loads the document for the selected resume hash (`new_selected_resume_hash` or the active attachment hash) and uses **`samurai_json.resume_as_text`** if present.

Then the script runs **LLM parsing** (`LLMSamuraiJsonBuilder.build_samurai_json`) on that text, then **replays the hybrid merge path**: `ParseApplicationAtsDataWorkflow` → `ResumeMerger.merge_resume_data` → `apply_field_limits`, matching `ParseResumeHybridWorkflow` when both sides are valid. If merge fails, it falls back to the LLM-only `samurai_json`.

What you still do **not** get without S3: **PDF bytes, Poppler layout**, and any resume-parser behavior that depends on them. Input to the LLM is plain `resume_as_text` from Mongo (which may differ slightly from Poppler-derived text in production).

If neither the application nor the `resume` document has `resume_as_text`, the fallback cannot run—options then are: grant S3 access, or extend the debug script with a flag to pass a **local text/PDF path** (not implemented in the skill by default).

Output will indicate `[FALLBACK]` mode, the **text source**, and that **Poppler was not used**.

### Step 7: Interactive Shell (Optional)

Drop the `-c "..."` part and use an interactive shell:
```bash
docker run -it --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e MODEL_MANAGER_PATH=/tmp/model_manager \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-candidate-parsing/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/candidate-parsing:master
```

Then run the debug script manually or use a Python REPL.

## Script Flags

| Flag | Description |
|------|-------------|
| `--account-id` | Required. Account ID in MongoDB. |
| `--application-id` | Required. Application `_id` to debug. Supports exact, ObjectId, and prefix matching. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. The target is always the local seeded Mongo (`LOCAL_MONGO_URI`). |
| `--username` | Deprecated/ignored. The local seeded Mongo has no auth. |
| `--skip-resume-parsing` | Skip LLM resume parsing; only run ATS data workflow. |
| `--resume-s3-uri URI` | Override the selected resume's S3 locator in memory with a user-provided full URI. |
| `--allow-resume-text-fallback` | Explicit user approval to continue without PDF/Poppler using Mongo `resume_as_text`. |
| `--dry-run` | Fetch and display the Application without re-parsing. |
| `--trace-experience-merge` | Re-run **ATS** and **resume** workflows, then print every predicate in `ResumeMerger.choose_experience` (why ATS vs `llm_parser` won). Exits after the trace. The PDF decision gate still applies. |
| `--save-output FILE` | Save resulting samurai_json to a JSON file inside the container (use `-v` to mount out). |
| `--no-debug-logs` | Disable step-by-step debug logging to disk. |
| `--debug-logs-dir DIR` | Override debug log output directory (default: `/tmp/hs_debug_logs`). |

## Debug Logs

By default, the script writes structured JSON logs for every major pipeline step to `~/hs_debug_logs/candidate_parsing/{run_id}/` on the host (via the Docker volume mount).

### Log Files

Each pipeline step produces a numbered JSON file:

| File | Content |
|------|---------|
| `01_application_fetched.json` | Application metadata (ID, account, environment) |
| `02_before_state.json` | Current samurai_json before re-parsing |
| `03_llm_input.json` | Full resume text sent to the TGI model |
| `04_llm_raw_output.json` | Raw LLM streaming response (before JSON repair) |
| `05_llm_postprocessed.json` | Samurai JSON after postprocessing |
| `06_poppler_extraction.json` | Raw Poppler PDF layout/text structure |
| `07_ats_workflow_result.json` | ATS-extracted samurai_json |
| `08_resume_workflow_result.json` | Resume-parsed samurai_json |
| `09_hybrid_workflow_result.json` | Merge decision (path taken) + final samurai_json |
| `10_final_output.json` | Final samurai_json result |
| `_summary.json` | Index of all steps with timestamps |
| `llm_raw_output.raw.txt` | Plain-text raw LLM output (not JSON-wrapped) |
| `llm_input.raw.txt` | Plain-text resume input to LLM |
| `final_samurai_json.raw.txt` | Plain-text final samurai JSON |

Step numbers may vary depending on which pipeline paths execute (e.g., ATS-only skips LLM steps).

### Reading Debug Logs

After a run, inspect logs on the host:
```bash
ls ~/hs_debug_logs/candidate_parsing/
# Shows run directories like 20260215_143022/

cat ~/hs_debug_logs/candidate_parsing/20260215_143022/_summary.json
# Shows all steps with timestamps

# View raw LLM output:
cat ~/hs_debug_logs/candidate_parsing/20260215_143022/llm_raw_output.raw.txt
```

To disable debug logs (e.g., for faster runs), pass `--no-debug-logs`.

### LLM Attribution Analysis (Mandatory for Parsing Tickets)

After every debug run that produces debug logs, you **must** compare the raw LLM output against the post-processed output to determine whether the problematic value originated in the LLM itself or in deterministic code. Follow these steps:

1. **Read the LLM input** — `03_llm_input.json` (or `llm_input.raw.txt`). Check whether the resume text sent to the model already contained ambiguous or misleading content (e.g., unclear date ranges, unusual formatting) that could explain a bad parse.
2. **Read the raw LLM output** — `04_llm_raw_output.json` (or `llm_raw_output.raw.txt`). Find the specific field(s) under investigation (e.g., experience dates, education level, address) and record what the model actually produced **before** any post-processing.
3. **Read the post-processed output** — `05_llm_postprocessed.json`. Find the same field(s) and check whether post-processing changed, dropped, or reformatted the value.
4. **Compare and attribute** — determine which stage introduced the bad value:
   - **(a) Input problem:** The resume text itself was ambiguous/wrong (e.g., PDF extraction garbled dates, ATS data was missing). The LLM had no chance to get it right.
   - **(b) LLM error:** The raw LLM output contains the wrong value even though the input text was clear. The model misread or hallucinated.
   - **(c) Post-processing error:** The raw LLM output was correct (or closer to correct), but deterministic post-processing code (JSON repair, date normalization, field mapping, merge logic) changed it to the wrong value.
5. **Also check merge** — if the issue involves `ResumeMerger.choose_experience` or similar merge logic, note whether the merge **discarded** a correct value from one source in favor of a wrong value from another (this is a merge-policy problem, distinct from LLM error).

Document the attribution with concrete evidence (field values from each log file) in the **Source Attribution** section of `solver_debug.md`.

## Data Privacy

Input data is exported and anonymized upstream by the `mongodb-data-sync` flow before it reaches this skill, so no in-script PII anonymization is performed.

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
| Image not found | The repo is `candidate-parsing` (hyphen, not underscore). Check tags with `aws ecr describe-images`. |
| Export workflow rejected | Check RBAC for `mongo-data-sync-workflows` (`cell_event_router_get_my_permissions`) and that VPN is connected. |
| `datasync_fetch.py seed` finds no S3 objects | The export hasn't finished (wait for the Slack notification), the `dataset_name` is wrong, or the export ran with `action_type=sync_candidate` (unimplemented in `sync_anonymized_data.py` — it syncs nothing for an application/candidate id; re-export with `sync_req` + the requisition id). |
| Local mongo unreachable from container | Ensure `--add-host host.docker.internal:host-gateway` is set and `hs-debug-local-mongo` is running (`docker ps`). |
| `get_models_path` returns None | The script patches this automatically. If running manually, set `MODEL_MANAGER_PATH=/tmp/model_manager`. |
| AWS routing or credentials error | Run `aws_context.py preflight`. Cell `0000` must use account `749425658711`; other cells must use `992382387429`. For S3 download, keep `default` (auto-selected by `datasync_fetch.py`). If `ExpiredToken`, run `aws sso login --profile okta2aws`. Mount `~/.aws` and pass the resolved `RUNTIME_AWS_PROFILE` to Docker. |
| Application not found | The script tries exact _id, ObjectId, prefix regex. Check the DB name printed in output. |
| TGI model timeout | Use `--skip-resume-parsing` to test ATS-only path. Or check TGI endpoint availability. |
| SageMaker `production-de-llm-resume-parser-model` not found (ValidationError) | For `--environment production_de`, the script sets `MODELS_LLM_RESUME_PARSER_MODEL_ENVIRONMENT=production` so the client targets `production-llm-resume-parser-model` (US). Opt out: `HS_RESUME_PARSER_SM_ENV_FALLBACK=0` in the env file. Custom target: `HS_RESUME_PARSER_SM_FALLBACK_ENV`. |
| S3 / resume storage fails (NoCredentials, AccessDenied, `ResumeStorageException`, etc.) | The script stops with `[PDF_INPUT_REQUIRED]`. Ask whether the user will provide the full S3 URI (`--resume-s3-uri`) or explicitly continue with Mongo text (`--allow-resume-text-fallback`). |
| Slow on Apple Silicon | Expected — the image is `linux/amd64` and runs under Rosetta emulation. |
