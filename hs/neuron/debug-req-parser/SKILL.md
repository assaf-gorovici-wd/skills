---
name: debug-req-parser
description: Debug req_processor locally by running it in a Docker container against a real environment. Use when the user wants to debug, test, or re-run req parsing/enrichment for a specific Requisition, or asks about running req_processor locally with Docker.
---

# Debug Req Parser Locally

Spin up the pre-built `req-service` Docker image from ECR, run the full parsing + enrichment pipeline against data exported from a real environment via **`mongodb-data-sync`** (no direct production/preprod connection), and produce **debug logging** (step-by-step JSON logs to disk).

Data is fetched with the file-based data-sync flow: the account's data is exported to S3 by the `mongodb-data-sync` Argo workflow, downloaded to `/tmp`, and restored into a **local ephemeral MongoDB** that the debug run and the in-container service code use. There is **no** `launch.json`, **no** MongoDB Atlas credentials, and **no** direct production/preprod connection anywhere.

## Required Inputs

| Input | Required | Example | Notes |
|-------|----------|---------|-------|
| Account ID | Yes | `arizona_wd` | Resolved internal account id (not the URL subdomain). |
| Req ID | Yes | `REQ-12345` or ObjectId | The requisition to debug. |
| Environment | Yes | `production`, `preprod`, `production_de` | Source environment of the export. |
| Cell | Yes | `0000`, `0001`, `0002`, `0003` | Source cell of the export. |
| Slack email | Yes | `you@workday.com` | Required by `mongodb-data-sync` for workflow notifications. |
| Dataset name | No | `req-arizona-12345` | Unique S3 dataset name for the export (auto-generate if omitted). |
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
AWS_CONTEXT_SCRIPT=~/.cursor/skills/debug-req-parser/scripts/aws_context.py
RUNTIME_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" runtime-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"
ECR_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" ecr-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"

python "$AWS_CONTEXT_SCRIPT" preflight \
  --environment "${ENVIRONMENT}" --cell "${CELL}" \
  --model-name llm-req-parser-model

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

`aws_context.py preflight` verifies the selected runtime profile resolves to the expected account and that the cell-aware req-parser endpoint is `InService`. Routing depends on environment + cell, never the customer account ID. Use `HS_DEBUG_RUNTIME_AWS_PROFILE` and `HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID` only for explicit exceptions.

If preflight returns `ExpiredToken`, refresh with `aws sso login --profile okta2aws` (or your source profile) and repeat.

Do **not** export `AWS_PROFILE=preprod` (or `production`) before `datasync_fetch.py seed` — those profiles cannot read the data-sync bucket.

### Step 3: Export the Requisition's data via mongodb-data-sync and seed a local Mongo

Follow the **`mongodb-data-sync`** skill (`~/.cursor/skills/mongodb-data-sync/SKILL.md`) to export the account's requisition data to S3. Trigger `mongo-subset-export-workflows` via the Capybara MCP with:

- `source_environment` = the env (`production` / `production_qa`), `cell_id` = the cell
- `account_id` = the resolved account id
- `action_type` = `sync_req`, `ids` = the requisition id, `include_setting_tables` = `Yes`
- `dataset_name` = a unique name, `slack_user_email` = the user's Workday email

This is **fire-and-forget**: wait for the Slack notification confirming the export wrote to `s3://hs-mongo-data-sync-us/<dataset_name>/`. It requires VPN + RBAC for the `mongo-data-sync-workflows` namespace.

Then download the export and seed a local ephemeral MongoDB:

```bash
python ~/.cursor/skills/debug-req-parser/scripts/datasync_fetch.py seed \
  --dataset-name '<dataset_name>' \
  --source-environment '<environment>' \
  --source-cell '<cell>'

export LOCAL_MONGO_URI="$(python ~/.cursor/skills/debug-req-parser/scripts/datasync_fetch.py uri \
  --dataset-name '<dataset_name>')"
```

This remaps the export's `*_local` databases to the source environment and resolves `LOCAL_MONGO_URI` from the dataset's seed manifest.

### Step 4: Pull the Image

```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/req-service:master
```

Note: the repo name is `req-service` (with a hyphen). If you need a specific version:
```bash
aws ecr describe-images --repository-name req-service --region us-east-1 \
  --query 'sort_by(imageDetails, &imagePushedAt)[-5:].{tags: imageTags, pushed: imagePushedAt}' --output json
```

### Step 5: Run the Debug Script in the Container

The script connects to the **local seeded MongoDB** (no Atlas), fetches the Requisition by `_id`, monkeypatches the HS service code onto the same local Mongo, builds the `ReqProcessor` pipeline, and runs parsing (+ optional enrichment) with debug logging.

**Critical mounts and env vars required:**
- `LOCAL_MONGO_URI` — the URI read from the dataset's seed manifest
- `--add-host host.docker.internal:host-gateway` — lets the container reach the host-published local mongo
- `~/.aws` — AWS credentials (for model download from S3 and TGI endpoint auth)
- `HSAccountSettings` — account settings YAML files (for enrichment)
- `HSConfiguration` — config loader (added to PYTHONPATH)
- `debug_req.py` + `aws_context.py` + `datasync_fetch.py` — the debug script, AWS resolver, and local data-sync helper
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
  -e HIREDSCORE_SETTINGS_PATH=/opt/HSAccountSettings \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/debug_req.py:/home/app/debug_req.py \
  -v ~/.cursor/skills/debug-req-parser/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/req-service:master \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_req.py \
    --account-id '${ACCOUNT_ID}' \
    --req-id '${REQ_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}'"
```

**Variable substitution guide:**
- `${LOCAL_MONGO_URI}` — read from the dataset's seed manifest
- `${SYSTEM_USER_NO_DOTS}` — system username with dots removed (e.g. `danielstarobinski`)
- `${ACCOUNT_ID}` — the account (e.g. `arizona_wd`)
- `${REQ_ID}` — the requisition `_id` (supports exact, ObjectId, external_id, and prefix matching)
- `${ENVIRONMENT}` / `${CELL}` — source environment/cell of the export
- `${RUNTIME_AWS_PROFILE}` — resolved by `aws_context.py` from environment + cell
- No database credentials are passed to the container — the local seeded Mongo has no auth.

### Step 6: Interpret Output

The script runs in phases:
1. **Setting environment variables** — local-Mongo placeholders, MODELS_*, SERVICES_* for HS modules
2. **Connecting to the local seeded MongoDB** — pymongo connection to the data-sync-seeded local Mongo; HS service code is monkeypatched onto the same local Mongo
3. **Fetching Requisition** — tries exact `_id`, ObjectId, `external_id`, then prefix regex
4. **Loading account settings** — from HSAccountSettings YAML files or the local seeded Mongo
5. **Patching pipeline** — `get_models_path` patched; debug logging hooks installed on LLMReqParser, ReqParsingWorkflow, ReqEnrichmentWorkflow
6. **Building pipeline** — constructs `ReqProcessor` via the same factory path as production
7. **Running pipeline** — Phase 1: Parsing (translation, LLM extraction, skills, certs, dedup) then Phase 2: Enrichment (experience, education, seniority, categories, etc.)

Look for:
- **`[OK]`** — phase succeeded
- **`[ERROR]`** — phase failed, see message
- **`[PATCHED]`** — module was monkey-patched for debug logging
- **`[WARN]`** — non-fatal issue (missing account settings, etc.)
- **`[LOCAL-DEBUG]`** — a debug log step was written to disk (see Debug Logs below)
- **Diff Summary** — before/after comparison of key parsed/enriched fields

### Step 7: Interactive Shell (Optional)

Drop the `-c "..."` part and use an interactive shell:
```bash
docker run -it --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e MODEL_MANAGER_PATH=/tmp/model_manager \
  -e HIREDSCORE_SETTINGS_PATH=/opt/HSAccountSettings \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -e AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}" \
  -e AWS_SDK_LOAD_CONFIG=true \
  -e USE_IRSA_FOR_AWS_S3_ACCESS=true \
  -e HIREDSCORE_ENVIRONMENT='${ENVIRONMENT}' \
  -e HIREDSCORE_CELL='${CELL}' \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-req-parser/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/req-service:master
```

Then run the debug script manually or use a Python REPL.

## Script Flags

| Flag | Description |
|------|-------------|
| `--account-id` | Required. Account ID in MongoDB. |
| `--req-id` | Required. Requisition `_id` to debug. Supports exact, ObjectId, external_id, and prefix matching. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. The target is always the local seeded Mongo (`LOCAL_MONGO_URI`). |
| `--username` | Deprecated/ignored. The local seeded Mongo has no auth. |
| `--collection` | Optional. MongoDB collection name (default: `req`). |
| `--skip-enrichment` | Run parsing only; skip the enrichment phase. |
| `--skip-translation` | Skip English translation step. |
| `--skip-external-services` | Disable Skills Service client (KB skills). Translation and LLM still run. |
| `--dry-run` | Fetch and display the Requisition without re-processing. |
| `--save-output FILE` | Save resulting req to a JSON file inside the container (use `-v` to mount out). |
| `--load-req FILE` | Load req data from a JSON file instead of fetching from MongoDB. |
| `--no-debug-logs` | Disable step-by-step debug logging to disk. |
| `--debug-logs-dir DIR` | Override debug log output directory (default: `/tmp/hs_debug_logs`). |

## Debug Logs

By default, the script writes structured JSON logs for every major pipeline step to `~/hs_debug_logs/req_processor/{run_id}/` on the host (via the Docker volume mount).

### Log Files

Each pipeline step produces a numbered JSON file:

| File | Content |
|------|---------|
| `01_req_fetched.json` | Requisition metadata (ID, account, environment) |
| `02_before_state.json` | Current req state before re-processing |
| `03_parsing_input.json` | Input to parsing workflow (job_listing, job_title) |
| `04_english_translation.json` | Translated job listing sentences |
| `05_llm_input.json` | Preprocessed LLM input sent to TGI |
| `06_llm_tgi_output.json` | Raw LLM streaming response |
| `07_llm_postprocessed.json` | Parsed req JSON after postprocessing |
| `08_skills_extraction.json` | Skills parsed from job listing |
| `09_parsing_result.json` | Full parsed req (end of Phase 1) |
| `10_enrichment_result.json` | Full enriched req (end of Phase 2) |
| `11_final_output.json` | Final req result |
| `_summary.json` | Index of all steps with timestamps |
| `llm_input.raw.txt` | Plain-text LLM input |
| `llm_raw_output.raw.txt` | Plain-text raw LLM output |
| `llm_output.raw.txt` | Plain-text structured LLM result |

Step numbers may vary depending on which pipeline paths execute (e.g., skip-enrichment skips enrichment steps).

### Reading Debug Logs

After a run, inspect logs on the host:
```bash
ls ~/hs_debug_logs/req_processor/
# Shows run directories like 20260216_143022/

cat ~/hs_debug_logs/req_processor/20260216_143022/_summary.json
# Shows all steps with timestamps

# View raw LLM output:
cat ~/hs_debug_logs/req_processor/20260216_143022/llm_raw_output.raw.txt
```

To disable debug logs (e.g., for faster runs), pass `--no-debug-logs`.

### LLM Attribution Analysis (Mandatory for Parsing Tickets)

After every debug run that produces debug logs, you **must** compare the raw LLM output against the post-processed output to determine whether the problematic value originated in the LLM itself or in deterministic code. Follow these steps:

1. **Read the LLM input** — `05_llm_input.json` (or `llm_input.raw.txt`). Check whether the job description text sent to the model already contained ambiguous or misleading content that could explain a bad parse.
2. **Read the raw LLM output** — `06_llm_tgi_output.json` (or `llm_raw_output.raw.txt`). Find the specific field(s) under investigation (e.g., experience requirements, education level, conditional requirements) and record what the model actually produced **before** any post-processing.
3. **Read the post-processed output** — `07_llm_postprocessed.json`. Find the same field(s) and check whether post-processing changed, dropped, or reformatted the value.
4. **Compare and attribute** — determine which stage introduced the bad value:
   - **(a) Input problem:** The job description text itself was ambiguous/wrong (e.g., translation artifacts, unusual formatting, ATS field mapping). The LLM had no chance to get it right.
   - **(b) LLM error:** The raw LLM output contains the wrong value even though the input text was clear. The model misread or hallucinated.
   - **(c) Post-processing error:** The raw LLM output was correct (or closer to correct), but deterministic post-processing code (JSON repair, field normalization, dedup, enrichment) changed it to the wrong value.
5. **Also check enrichment** — if the issue involves enrichment-phase fields (experience years, education level, seniority, etc.), compare `09_parsing_result.json` vs `10_enrichment_result.json` to see if enrichment overrode a correct parsed value.

Document the attribution with concrete evidence (field values from each log file) in the **Source Attribution** section of `solver_debug.md`.

## Data Privacy

Input data is exported and anonymized upstream by the `mongodb-data-sync` flow before it reaches this skill, so no in-script PII anonymization is performed.

## Pipeline Reference

The req_processor runs a **sequential two-phase pipeline**:

**Phase 1 — Parsing** (`ReqParsingWorkflow.parse_req`):
1. English translation (MongoDB cache)
2. LLM parsing via TGI endpoint → structured fields (experience, education, skills)
3. Multilingual dedup
4. Majors parsing
5. Job listing skills extraction
6. Workday skills extraction
7. Knowledge base skills (via Skills Service)
8. Certifications extraction
9. Sentence linking

**Phase 2 — Enrichment** (`ReqEnrichmentWorkflow.enrich`):
1. Address enrichment → 2. Experience years → 3. Education level → 4. Recent grad check → 5. Clean job title → 6. Languages → 7. Skills fields → 8. Deep experience → 9. Categories → 10. Profession features → 11. Industry → 12. Important words → 13. Skill groups → 14. Basic qualifications → 15. Non-professional features → 16. Max distance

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
| Image not found | The repo is `req-service` (hyphen, not underscore). Check tags with `aws ecr describe-images`. |
| Export workflow rejected | Check RBAC for `mongo-data-sync-workflows` (`cell_event_router_get_my_permissions`) and that VPN is connected. |
| `datasync_fetch.py seed` finds no S3 objects | The export hasn't finished (wait for the Slack notification), the `dataset_name` is wrong, or the export ran with `action_type=sync_candidate` (unimplemented in `sync_anonymized_data.py` — it syncs nothing for an application/candidate id; re-export with `sync_req` + the requisition id). |
| Local mongo unreachable from container | Ensure `--add-host host.docker.internal:host-gateway` is set and the `hs-debug-local-mongo` container is running (`docker ps`). |
| `mongorestore` finds no `.bson`/`.archive` | The export layout differs from the assumed mongodump format; adjust `restore_dump()` in `datasync_fetch.py`. |
| `get_models_path` returns None | The script patches this automatically. If running manually, set `MODEL_MANAGER_PATH=/tmp/model_manager`. |
| AWS routing or credentials error | Run `aws_context.py preflight`. Cell `0000` must use account `749425658711`; other cells must use `992382387429`. For S3 download, keep `default` (auto-selected by `datasync_fetch.py`). If `ExpiredToken`, run `aws sso login --profile okta2aws`. Mount `~/.aws` and pass the resolved `RUNTIME_AWS_PROFILE` to Docker. |
| Requisition not found | The script tries exact `_id`, ObjectId, `external_id`, prefix regex. Check the DB name printed in output. Try `--collection requisition` if default `req` doesn't work. |
| TGI model timeout | The LLM parser has a 55s timeout with retry. Check TGI endpoint availability. Use `--skip-enrichment` to isolate parsing. |
| Model download slow | Models are downloaded from S3 on first use. Subsequent runs use cached models in `/tmp/model_manager`. |
| Account settings missing | Mount `HSAccountSettings` correctly. For parsing-only (`--skip-enrichment`), account settings aren't needed. |
| Slow on Apple Silicon | Expected — the image is `linux/amd64` and runs under Rosetta emulation. |
| Translation fails | Use `--skip-translation` to bypass. Translation needs Google Translate API access via MongoDB-cached results. |
