# MongoDB Data Sync — Reference

Condensed reference from the [Confluence guide](https://confluence.workday.com/pages/viewpage.action?pageId=4327426405) and [Ephemeral MongoDB in DE plan](https://confluence.workday.com/pages/viewpage.action?pageId=4451758424).

## Workflow Templates

All workflows deploy to namespace **`mongo-data-sync-workflows`**.

| Template Name | Purpose | Source repo path |
|---|---|---|
| `data-sync-provisioning-workflows` | Create ephemeral MongoDB (US: optional empty PostgreSQL / OpenSearch via `provision_postgresql` / `provision_opensearch`) | `workflows/mongodb-data-sync/mongo-provisioning/` |
| `mongo-subset-export-workflows` | Export source data to S3 (`sync_mode=applicative` or `raw`) | `workflows/mongodb-data-sync/mongo-subset-export/` |
| `mongo-subset-import-workflows` | Import JSON from S3 into target MongoDB | `workflows/mongodb-data-sync/mongo-subset-import/` |

## S3 Buckets

| Step 1 region | Bucket | Workflow `parameters.region` |
|---|---|---|
| US | `hs-mongo-data-sync-us` | `us` |
| EU | `hs-mongo-data-sync-eu` | `eu` |

Path format: `s3://hs-mongo-data-sync-{us|eu}/<dataset_name>/`

## Credentials

| Target | Region | Secret | Notes |
|---|---|---|---|
| production_qa | US | `mongodb-production-qa-applicative` | Host, username, password from AWS Secrets Manager. No need to pass user/password. |
| ephemeral_mongo | US | `mongodb-target-credentials` (from `production-qa/0000/mongodb-atlas-dev-env`) | User `dev-env`. Do not pass user/password. |
| ephemeral_mongo | EU | `mongodb-target-credentials` (from `{env}/{cell}/mongodb-atlas-mongo-sync`) | User `mongo-sync`. Do not pass user/password. |

## Database Suffix

| Target | Default suffix | Example |
|---|---|---|
| ephemeral_mongo | `_local` | `jaipur_local` |
| production_qa | `_production_qa` | `jaipur_production_qa` |

Override with `db_suffix` parameter if needed.

## Provisioning Details

| Region | Backend | Capybara `environment` | Mongo hostname |
|---|---|---|---|
| US | dev-env API (default) or helm | `production_qa` | `mongodb-{env}.dev-env.omcomcom.com` |
| EU | helm only | `production_de` or EU dplane cell | `mongodb-{env}.de.omcomcom.com` (legacy) or `mongodb-{env}.{production\|preprod}.omcomcom.com` |

EU clusters: `services-production-de`, `production-0002`, `production-0007`, `preprod-0004`, `preprod-0006`.

## Export Details

The `mongo-subset-export-workflows` workflow:

1. Runs sync script based on **`sync_mode`**
2. Runs `mongoexport` to export each collection to JSON files
3. Uploads to `s3://hs-mongo-data-sync-{us|eu}/<dataset_name>/`

### US source environments

`production_qa`, `production`, `preprod`

### EU source environments

`production_de` (legacy, cell `0000`), `production`, `preprod` (EU dplane cells in `eu-central-1`)

### `sync_mode`

| Value | Script | Notes |
|---|---|---|
| `applicative` | `sync_anonymized_data.py` | Default; anonymized applicative data |
| `raw` | `sync_raw_adaptation_data.py` | Workday-only; raw mains + supporting collections |

### `action_type` — applicative (`sync_mode=applicative`)

| Value | Description |
|---|---|
| `sync_req` | Sync requisitions |
| `sync_user` | Sync users |
| `sync_candidate` | Sync candidates |
| `sync_pipeline` | Sync pipeline data |
| `sync_base_tables` | Sync base tables |
| `sync_recruiting_group` | Sync recruiting groups |

### `action_type` — raw (`sync_mode=raw`)

Supported by `sync_raw_adaptation_data.py` (no `sync_pipeline` / `sync_recruiting_group`):

| Value | Main raw collection |
|---|---|
| `sync_application` | `application_raw_entity` |
| `sync_req` | `req_raw_entity` |
| `sync_candidate` | `candidate_raw_entity` |
| `sync_interview` | `interview_raw_entity` |
| `sync_job_application_note` | `job_application_note_raw_entity` |
| `sync_employee` | `employee_raw_entity` |
| `sync_user` | `ats_users_raw_entity` |
| `sync_base_tables` | All Workday main raw collections |

### Optional sync flags (ephemeral mongo only)

| Parameter | Default | Description |
|---|---|---|
| `sync_shared_users` | `No` | Copy all users for `account_id` from `shared_SOURCE_ENV` into `shared_local` |
| `sync_self_service` | `No` | Copy `self_service_layer` docs into `self_service_local` |

## Import Details

- **US:** import into `production_qa` or `ephemeral_mongo` via `production_qa` cluster
- **EU:** import into `ephemeral_mongo` only, on the same EU cluster as provisioning

## Argo Workflows UI Links

| Environment | URL |
|---|---|
| services-qa | `https://argoworkflows-qa.omcomcom.com` |
| services-production-big | `https://argoworkflows-prod.omcomcom.com` |
| services-production-de | `https://argoworkflows-prod.de.omcomcom.com` |
| services-preprod (legacy, cell 0000) | `https://argoworkflows-preprod.omcomcom.com` |
| production-0002 (EU) | `https://argoworkflows-0002.production.omcomcom.com` |
| production-0007 (EU) | `https://argoworkflows-0007.production.omcomcom.com` |
| preprod-0004 (EU) | `https://argoworkflows-0004.preprod.omcomcom.com` |
| preprod-0006 (EU) | `https://argoworkflows-0006.preprod.omcomcom.com` |

## Ephemeral Mongo Connection

**US:**

```
mongosh "mongodb://dev-env:<PASSWORD>@mongodb-<ENV_NAME>.dev-env.omcomcom.com:27017/"
```

**EU (example — legacy production-DE):**

```
mongosh "mongodb://mongo-sync:<PASSWORD>@mongodb-<ENV_NAME>.de.omcomcom.com:27017/"
```

## Related Repositories

- **ops-workflows**: `workflows/mongodb-data-sync/` (workflow definitions)
- **data_sync_worker**: `scripts/sync_anonymized_data.py`, `scripts/sync_raw_adaptation_data.py`, `scripts/import_mongo_data.py`
- **gitops**: `dev-env/` (US ephemeral mongo provisioning — not deployed in EU)
