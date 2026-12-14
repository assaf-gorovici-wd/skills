# Debug {SERVICE_DISPLAY_NAME} Locally

Spin up the pre-built `{ECR_IMAGE_NAME}` Docker image from ECR, connect to a **local MongoDB seeded from a mongodb-data-sync export** (no Atlas), fetch a specific {ENTITY_DISPLAY_NAME}, and run the full processing pipeline with **debug logging**.

## Required Inputs

Collect these from the user. There are **no MongoDB credentials** — data comes from a [mongodb-data-sync](../mongodb-data-sync/SKILL.md) export seeded into a local Mongo.

| Input | Required | Example | Default |
|-------|----------|---------|---------|
| Account ID | Yes | `arizona_wd` | — |
| {ENTITY_DISPLAY_NAME} ID | Yes | `{ENTITY_ID_EXAMPLE}` | — |
| Environment (export source) | Yes | `production`, `preprod`, `production_de` | — |
| Cell | Yes | `0000`, `0001`, `0002` | — |
| Slack email (for the export) | Yes | `you@hiredscore.com` | — |
| ECR Image Tag | No | `master`, or a commit SHA | `master` |

The export workflow is async and fire-and-forget (Argo + Slack); it needs RBAC for `mongo-data-sync-workflows` + VPN.

## Workflow

### Step 1: Check Docker is Running

```bash
docker info 2>&1 | head -3
```

If not running, tell the user to start Docker Desktop.

### Step 2: Authenticate with ECR

```bash
AWS_CONTEXT_SCRIPT=~/.cursor/skills/debug-{SERVICE_NAME}/scripts/aws_context.py
RUNTIME_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" runtime-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"
ECR_AWS_PROFILE="$(python "$AWS_CONTEXT_SCRIPT" ecr-profile \
  --environment "${ENVIRONMENT}" --cell "${CELL}")"

python "$AWS_CONTEXT_SCRIPT" preflight \
  --environment "${ENVIRONMENT}" --cell "${CELL}"

AWS_PROFILE="$ECR_AWS_PROFILE" AWS_DEFAULT_REGION=us-east-1 \
  aws ecr get-login-password --region us-east-1 |
  docker login --username AWS --password-stdin 749425658711.dkr.ecr.us-east-1.amazonaws.com
```

Cell `0000` resolves to the legacy `default` runtime profile in AWS account `749425658711`. Other cells resolve to the environment profile in the cell-services account `992382387429`. Routing is based on environment + cell, never the customer account ID. Use `HS_DEBUG_RUNTIME_AWS_PROFILE` and `HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID` only for explicit exceptions.

For SageMaker services, append each required model to the preflight command:

```bash
python "$AWS_CONTEXT_SCRIPT" preflight \
  --environment "${ENVIRONMENT}" --cell "${CELL}" \
  --model-name '{SAGEMAKER_MODEL_NAME}'
```

### Step 3: Export the {ENTITY_DISPLAY_NAME}'s data via mongodb-data-sync and seed a local Mongo

Trigger a `mongo-subset-export-workflows` export for this entity, then download the dump and restore it into a local ephemeral Mongo.

1. **Export (via the mongodb-data-sync skill):** run the export for the resolved `account_id` + the matching `action_type` + the entity `ids`, with `include_setting_tables=Yes` so account settings come along. This produces `s3://hs-mongo-data-sync-us/<dataset_name>/`. A `slack_user_email` is required.
2. **Download + seed (script, on the host):**

```bash
python ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/datasync_fetch.py seed \
  --dataset-name '<dataset_name>' \
  --source-environment '<environment>' \
  --source-cell '<cell>'
```

This downloads the export to `/tmp/hs_debug_data/<dataset_name>/`, remaps `*_local` databases to the source environment, starts a local Mongo Docker container, and restores the dump. Export the URI recorded in the dataset's seed manifest for the next steps:

```bash
export LOCAL_MONGO_URI="$(python ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/datasync_fetch.py uri \
  --dataset-name '<dataset_name>')"
```

### Step 4: Pull the Image

```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/{ECR_IMAGE_NAME}:master
```

To list recent tags:
```bash
aws ecr describe-images --repository-name {ECR_IMAGE_NAME} --region us-east-1 \
  --query 'sort_by(imageDetails, &imagePushedAt)[-5:].{tags: imageTags, pushed: imagePushedAt}' --output json
```

### Step 5: Run the Debug Script in the Container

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
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/debug_{SERVICE_NAME}.py:/home/app/debug_{SERVICE_NAME}.py \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  {SERVICE_SPECIFIC_MOUNTS} \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/{ECR_IMAGE_NAME}:master \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_{SERVICE_NAME}.py \
    --account-id '${ACCOUNT_ID}' \
    --{ENTITY_ID_ARG} '${ENTITY_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}'"
```

**Variable substitution guide:**
- `${SYSTEM_USER_NO_DOTS}` — system username with dots removed (e.g. `danielstarobinski`)
- `${ACCOUNT_ID}` — the account (e.g. `arizona_wd`)
- `${ENTITY_ID}` — the entity `_id`
- `${ENVIRONMENT}` — the export source environment name
- `${CELL}` — cell ID
- `${LOCAL_MONGO_URI}` — read from the dataset's seed manifest (e.g. `mongodb://host.docker.internal:47017/?directConnection=true`)
- `${RUNTIME_AWS_PROFILE}` — resolved by `aws_context.py` from environment + cell

<!-- === SERVICE-SPECIFIC: MOUNTS ===
Add any service-specific volume mounts here. Examples:
  -v ~/hiredscore_grading_data:/opt/{SERVICE_NAME}/data:ro
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/custom_script.py:/home/app/custom_script.py:ro
=== END SERVICE-SPECIFIC === -->

### Step 6: Interpret Output

The script runs in numbered phases:
1. **Setting environment variables** — `LOCAL_MONGO_URI` + service-specific vars
2. **Applying patches** — monkey-patches for local execution (incl. redirecting HS Mongo client factories to the local seeded instance)
3. **Connecting to MongoDB** — pymongo connection to the local seeded Mongo (`host.docker.internal`)
4. **Fetching data** — entity lookup (exact/_id/prefix)
5. **Building pipeline** — via the service's factory
6. **Running pipeline** — full processing with debug logging

Look for:
- **`[OK]`** — phase succeeded
- **`[ERROR]`** — phase failed, see message
- **`[WARN]`** — non-fatal issue
- **`[INFO]`** — informational
- **`[LOCAL-DEBUG]`** — a debug log step was written to disk
- **Diff Summary** — before/after comparison of key fields

### Step 7: Interactive Shell (Optional)

Drop the `-c "..."` part and add `-it` for an interactive shell:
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
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/aws_context.py:/home/app/aws_context.py:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/{ECR_IMAGE_NAME}:master
```

Then run the debug script manually or use a Python REPL.

### Running User-Provided Scripts

To run a supplemental script instead of the main pipeline:
```bash
  ... \
  -v ~/.cursor/skills/debug-{SERVICE_NAME}/scripts/my_script.py:/home/app/my_script.py:ro \
  ... \
  -c "mkdir -p /tmp/model_manager && python /home/app/debug_{SERVICE_NAME}.py \
    --account-id '${ACCOUNT_ID}' \
    --{ENTITY_ID_ARG} '${ENTITY_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}' \
    --run-script my_script.py"
```

The script receives `db`, `entity`, `args`, `debug_logger`, `environment`, `cell`, `password`, and `json_serializer` as globals.

<!-- === SERVICE-SPECIFIC: USER SCRIPTS ===
Document each user-provided script:
| Script | Purpose | Usage |
|--------|---------|-------|
| `my_script.py` | Description | `--run-script my_script.py` |
=== END SERVICE-SPECIFIC === -->

## Script Flags

| Flag | Description |
|------|-------------|
| `--account-id` | Required. Account ID in MongoDB. |
| `--{ENTITY_ID_ARG}` | Required. Entity `_id` to debug. Supports exact, ObjectId, and prefix matching. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. Connection targets the local seeded Mongo (`LOCAL_MONGO_URI`). |
| `--username` | Deprecated/ignored. The local seeded Mongo has no auth. |
| `--collection` | Optional. MongoDB collection name (default: `{COLLECTION_NAME}`). |
| `--dry-run` | Fetch and display entity without processing. |
| `--save-output FILE` | Save result JSON to a file inside the container (use `-v` to mount out). |
| `--verbose` / `-v` | Enable DEBUG-level logging. |
| `--run-script NAME` | Run a supplemental user script instead of the main pipeline. |
| `--no-debug-logs` | Disable step-by-step debug logging to disk. |
| `--debug-logs-dir DIR` | Override debug log output directory (default: `/tmp/hs_debug_logs`). |

<!-- === SERVICE-SPECIFIC: FLAGS ===
Add service-specific flags:
| `--skip-enrichment` | Description. |
=== END SERVICE-SPECIFIC === -->

## Debug Logs

By default, the script writes structured JSON logs for every major pipeline step to `~/hs_debug_logs/{SERVICE_NAME}/{run_id}/` on the host (via the Docker volume mount).

### Log Files

Each pipeline step produces a numbered JSON file:

| File Pattern | Content |
|------|---------|
| `01_entity_fetched.json` | Entity metadata (ID, account, environment) |
| `02_before_state.json` | Full entity document before processing |
| `*_result.json` | Pipeline step outputs + execution time |
| `*_error.json` | Step failure details (if any) |
| `final_output.json` | Full processed entity document |
| `_summary.json` | Index of all steps with timestamps |

<!-- === SERVICE-SPECIFIC: LOG FILES ===
Add service-specific log file descriptions.
=== END SERVICE-SPECIFIC === -->

### Reading Debug Logs

After a run, inspect logs on the host:
```bash
ls ~/hs_debug_logs/{SERVICE_NAME}/
cat ~/hs_debug_logs/{SERVICE_NAME}/<run_id>/_summary.json
```

To disable debug logs (e.g., for faster runs), pass `--no-debug-logs`.

## Data Privacy

Input data is exported and anonymized upstream by the `mongodb-data-sync` flow before it reaches this skill, so no in-script PII anonymization is performed.

## Data-Sync Guardrails

1. Data comes only from the file-based mongodb-data-sync flow: export to S3 (`mongo-subset-export-workflows`, requires a `slack_user_email`), download to `/tmp`, restore into a local ephemeral MongoDB via `datasync_fetch.py seed`.
2. The agent must **NEVER connect to production/preprod MongoDB Atlas directly**, and **NEVER read `.vscode/launch.json`** or `/tmp/.hs_mongo_creds.env`. There are no DB credentials to read.
3. **US only** — exports land in `hs-mongo-data-sync-us`.
4. The local seeded Mongo is **ephemeral** and has no auth; the service connects via `LOCAL_MONGO_URI` (`host.docker.internal`).
5. PII is already anonymized upstream by the `mongodb-data-sync` export, so the debug skill performs no in-script anonymization.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Docker not running | Start Docker Desktop. |
| ECR login fails | Check `aws sts get-caller-identity`. May need to refresh SSO session. |
| Image not found | Check the ECR repo name. Use `aws ecr describe-images` to verify. |
| `datasync_fetch.py seed` fails to download | Check VPN + AWS SSO session (`aws sts get-caller-identity`); confirm the export workflow finished and `s3://hs-mongo-data-sync-us/<dataset_name>/` exists. |
| Container cannot reach local Mongo | Ensure `--add-host host.docker.internal:host-gateway` and `-e LOCAL_MONGO_URI` are set; confirm the seed container is running (`docker ps`). |
| Collection empty / entity not found | Re-run the export with the right `action_type` + `ids` and `include_setting_tables=Yes`; confirm the DB name `{account}_{environment}` matches the seeded namespace. |
| `get_models_path` returns None | The script patches this automatically. If running manually, set `MODEL_MANAGER_PATH=/tmp/model_manager`. |
| AWS routing or credentials error | Run `aws_context.py preflight` first. Cell `0000` must resolve to account `749425658711`; other cells must resolve to `992382387429`. Mount `~/.aws` into `/home/app/.aws`, pass the resolved `AWS_PROFILE`, and set `AWS_DEFAULT_REGION=us-east-1`. |
| Entity not found | The script tries exact _id, ObjectId, prefix regex. Check DB name in output. |
| Slow on Apple Silicon | Expected — the image is `linux/amd64` and runs under Rosetta emulation. |

<!-- === SERVICE-SPECIFIC: TROUBLESHOOTING ===
Add service-specific troubleshooting entries.
=== END SERVICE-SPECIFIC === -->
