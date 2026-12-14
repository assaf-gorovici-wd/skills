---
name: debug-location
description: Debug application and requisition location/geocoding issues by comparing cached vs fresh HERE API results. Use when the user reports incorrect geographic location insights, wrong distance calculations, bad geocoding results, or location-related bugs for applications or requisitions.
---

# Debug Location Issues

Diagnose geocoding and distance calculation bugs for applications and requisitions against data exported from a real environment via **`mongodb-data-sync`** (no direct production/preprod connection). The script connects to a **local ephemeral MongoDB** seeded from the export, fetches the entity, reconstructs the address string, and performs a **dual lookup** -- showing both the cached geocoding result and a fresh HERE API call side by side -- so the user can immediately classify the root cause.

## Required Inputs

| Input | Required | Example | Notes |
|-------|----------|---------|-------|
| Mode | Yes | `application` or `req` | — |
| Account ID | Yes | `lbg_preprod` | Resolved internal account id. |
| Application ID | Yes (app mode) | `AFT143307_AFTCANDIDATE-6-1462191` | — |
| Req ID | Yes (req mode) | `AFT143307` | — |
| HERE API Key | No | *(passed via `--here-api-key` / `HERE_API_KEY`)* | Provide directly; not from `launch.json`. |
| Environment | Yes | `production`, `preprod`, `production_de` | Source environment of the export. |
| Cell | Yes | `0000`, `0001`, `0002` | Source cell of the export. |
| Slack email | Yes | `you@workday.com` | Required by `mongodb-data-sync`. |
| Dataset name | No | `loc-lbg-143307` | Unique S3 dataset name (auto-generate if omitted). |

Region is **US only** (`mongodb-data-sync` exports to `hs-mongo-data-sync-us`).

To reproduce the **cached** geocoding result, the export must include the shared `address_info` collection (use a `mongo-subset-export-workflows` `action_type` that includes base/shared tables, e.g. `sync_base_tables`, in addition to the entity export). If the cache is not exported, the cached side of the dual lookup will simply show a cache miss.

## Workflow

### Step 1: Check Docker is Running

```bash
docker info 2>&1 | head -3
```

If not running, tell the user to start Docker Desktop.

### Step 2: Authenticate with ECR

```bash
aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin 749425658711.dkr.ecr.us-east-1.amazonaws.com
```

### Step 3: Export the entity's data via mongodb-data-sync and seed a local Mongo

Follow the **`mongodb-data-sync`** skill (`~/.cursor/skills/mongodb-data-sync/SKILL.md`) to export the account's data to S3. Trigger `mongo-subset-export-workflows` via the Capybara MCP with:

- `source_environment` = the env, `cell_id` = the cell, `account_id` = the resolved account id
- `action_type` = `sync_req`, `ids` = the **requisition id** — in app mode use the application's `req_id` (for `<REQ>_<CANDIDATE>`-style ids, the part before the `_`); in req mode use the requisition id directly. A req export includes the requisition and all of its applications.
- include the shared `address_info` cache (`sync_base_tables`) if you want the cached-vs-fresh comparison
- `dataset_name` = a unique name, `slack_user_email` = the user's Workday email

> ⚠️ **Do not use `action_type=sync_candidate`.** The export workflow runs `sync_anonymized_data.py`, which has **no `sync_candidate` handler** — it silently falls through to a requisition lookup (`req.find_one({_id: <id>})`). An application/candidate id matches no requisition, so nothing is synced and the workflow finishes with an **empty S3 dataset** (`datasync_fetch.py seed` then reports `No objects under s3://…`). Export by `sync_req` with the requisition id.

This is **fire-and-forget**: wait for the Slack notification that the export wrote to `s3://hs-mongo-data-sync-us/<dataset_name>/`. Requires VPN + RBAC for the `mongo-data-sync-workflows` namespace.

Then download the export and seed a local ephemeral MongoDB:

```bash
python ~/.cursor/skills/debug-location/scripts/datasync_fetch.py seed \
  --dataset-name '<dataset_name>' \
  --source-environment '<environment>' \
  --source-cell '<cell>'

export LOCAL_MONGO_URI="$(python ~/.cursor/skills/debug-location/scripts/datasync_fetch.py uri \
  --dataset-name '<dataset_name>')"
```

This remaps the export's `*_local` databases to the source environment and resolves `LOCAL_MONGO_URI` from the dataset's seed manifest. The HERE API key for the fresh lookup is provided directly via `--here-api-key` or the `HERE_API_KEY` env var (it is not a database credential).

### Step 4: Pull the Image

**For application location issues** (has hs_application_processor + hs_gimme):
```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/application-service:master
```

**For req location issues** (has hs_req_processor + hs_gimme):
```bash
docker pull --platform linux/amd64 749425658711.dkr.ecr.us-east-1.amazonaws.com/req-service:master
```

### Step 5: Run the Debug Script

**Application mode** (using application-service image):

```bash
docker run --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e HERE_API_KEY='${HERE_API_KEY}' \
  -e USER='${SYSTEM_USER_NO_DOTS}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-location/scripts/debug_location.py:/home/app/debug_location.py \
  -v ~/.cursor/skills/debug-location/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-location/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/application-service:master \
  -c "python /home/app/debug_location.py \
    --mode application \
    --account-id '${ACCOUNT_ID}' \
    --application-id '${APPLICATION_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}'"
```

**Req mode** (using req-service image):

```bash
docker run --rm --platform linux/amd64 \
  --entrypoint /bin/bash \
  --add-host host.docker.internal:host-gateway \
  -e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}' \
  -e HERE_API_KEY='${HERE_API_KEY}' \
  -e USER='${SYSTEM_USER_NO_DOTS}' \
  -e PYTHONPATH=/opt/HSConfiguration \
  -e AWS_DEFAULT_REGION=us-east-1 \
  -v ~/.aws:/home/app/.aws:ro \
  -v ~/.cursor/skills/debug-location/scripts/debug_location.py:/home/app/debug_location.py \
  -v ~/.cursor/skills/debug-location/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro \
  -v ~/.cursor/skills/debug-location/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro \
  -v ~/hs_debug_logs:/tmp/hs_debug_logs \
  -v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro \
  -v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro \
  749425658711.dkr.ecr.us-east-1.amazonaws.com/req-service:master \
  -c "python /home/app/debug_location.py \
    --mode req \
    --account-id '${ACCOUNT_ID}' \
    --req-id '${REQ_ID}' \
    --environment '${ENVIRONMENT}' \
    --cell '${CELL}'"
```

**Variable substitution guide:**
- `${LOCAL_MONGO_URI}` -- read from the dataset's seed manifest
- `${HERE_API_KEY}` -- HERE API key for the fresh geocoding lookup (user-provided)
- `${SYSTEM_USER_NO_DOTS}` -- system username with dots removed (e.g. `danielstarobinski`)
- `${ACCOUNT_ID}` -- the account (e.g. `lbg_preprod`)
- `${APPLICATION_ID}` -- the application `_id`
- `${REQ_ID}` -- the requisition `_id`
- `${ENVIRONMENT}` / `${CELL}` -- source environment/cell of the export
- No database credentials are passed to the container -- the local seeded Mongo has no auth.

### Step 6: Interpret Output

The script runs in phases:
1. **Connect** -- local seeded MongoDB connection; HS service code is monkeypatched onto the same local Mongo
2. **Fetch** -- Application and/or Req from the local account database
3. **Current state** -- Shows postal_address, contact_info.location, enrichment fields (app mode) or raw_location/req_addresses (req mode)
4. **Address reconstruction** -- Reproduces `location_info_line()` (app mode) or req address builder (req mode)
5. **Dual geocoding lookup** -- Cached result from `shared_{env}.address_info` AND fresh HERE API call
6. **Distance comparison** -- Haversine distances using both coordinate sets
7. **Bug classification** -- Auto-diagnosis based on cached vs fresh comparison
8. **Suggestions** -- Actionable next steps

Look for:
- **`[OK]`** -- phase succeeded
- **`[ERROR]`** -- phase failed
- **`[CACHED]`** -- result from geocoding cache
- **`[FRESH]`** -- result from live HERE API call
- **COMPARISON table** -- side-by-side cached vs fresh results
- **DIAGNOSIS** -- auto-classified bug type

### Bug Classification

| Cached vs Fresh | Diagnosis |
|-----------------|-----------|
| Different coords | **Stale/bad cache entry** -- delete cache entry, re-process entity |
| Same wrong coords | **Bad address string** -- fix address construction logic |
| Both correct but stored location wrong | **Enrichment bug** -- debug with debug-application-service skill |
| Fresh also wrong | **HERE API limitation** -- try address_override or alternate construction |
| No cache entry, fresh correct | **Cache miss** -- re-process entity to populate cache |

## Script Flags

| Flag | Description |
|------|-------------|
| `--mode` | `application` or `req` (required) |
| `--application-id` | Application `_id` (required for application mode) |
| `--req-id` | Requisition `_id` (required for req mode, optional in app mode for explicit req) |
| `--account-id` | Required. Account ID. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. The target is always the local seeded Mongo (`LOCAL_MONGO_URI`). |
| `--username` | Deprecated/ignored. The local seeded Mongo has no auth. |
| `--here-api-key` | HERE API key for fresh geocoding. Can also use `HERE_API_KEY` env var. |
| `--address-override` | Manually specify an address string to geocode. |
| `--cache-only` | Skip the fresh HERE API call; only show cached data. |
| `--dry-run` | Show current state without running geocoding lookups. |
| `--no-debug-logs` | Disable step-by-step debug logging to disk. |

## Debug Logs

By default, the script writes structured JSON logs to `~/hs_debug_logs/location/{run_id}/` on the host:

| File | Content |
|------|---------|
| `01_entity_fetched.json` | Entity metadata (ID, account, environment) |
| `02_current_state.json` | Current location fields from DB |
| `03_address_reconstruction.json` | How the address string was built |
| `04_cached_geocode.json` | Cached result from address_info collection |
| `05_fresh_geocode.json` | Fresh result from HERE API |
| `06_comparison.json` | Side-by-side comparison + diagnosis |
| `_summary.json` | Index of all steps with timestamps |

## Data Privacy

Input data is exported and anonymized upstream by the `mongodb-data-sync` flow before it reaches this skill, so no in-script PII anonymization is performed.

## Data-Sync Guardrails

1. **US only** — `mongodb-data-sync` exports to `hs-mongo-data-sync-us`; reject EU-region requests.
2. **Slack required** — always pass a `@workday.com` `slack_user_email`; exports are async/fire-and-forget.
3. **RBAC + VPN** — the export workflow needs the `mongo-data-sync-workflows` namespace RBAC and VPN; if a trigger is rejected, tell the user to check permissions.
4. **No DB credentials anywhere** — no `launch.json`, no Atlas password. The local seeded Mongo has no auth. The HERE API key is user-provided and only used for the live geocoding lookup.
5. **Ephemeral data** — the local mongo container (`hs-debug-local-mongo`) and `/tmp/hs_debug_data/<dataset_name>/` are throwaway; remove them when done.

## Troubleshooting

| Problem | Solution |
|---------|----------|
| Docker not running | Start Docker Desktop. |
| ECR login fails | Check `aws sts get-caller-identity`. May need to refresh SSO session. |
| Export workflow rejected | Check RBAC for `mongo-data-sync-workflows` (`cell_event_router_get_my_permissions`) and that VPN is connected. |
| `datasync_fetch.py seed` finds no S3 objects | The export hasn't finished (wait for the Slack notification), the `dataset_name` is wrong, or the export ran with `action_type=sync_candidate` (unimplemented in `sync_anonymized_data.py` — it syncs nothing for an application/candidate id; re-export with `sync_req` + the requisition id). |
| HERE API returns empty | Provide a valid `--here-api-key` / `HERE_API_KEY`. Try `--address-override` with a known address. |
| No cache entry found | Address was never geocoded or uses a different normalization. Check `address_name` field in the script output. |
| `location_info_line` not available | Only available in application-service image. In req mode, the script uses its own address reconstruction. |
| Slow on Apple Silicon | Expected -- the image is `linux/amd64` and runs under Rosetta emulation. |
