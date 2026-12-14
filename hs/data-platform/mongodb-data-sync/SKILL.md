---
name: mongodb-data-sync
description: >-
  Sync MongoDB data from production, preprod, production-QA (US), or production-DE legacy / EU cells (EU) to ephemeral
  mongo or production-QA via Capybara MCP. Triggers Argo workflows (mongo-provisioning, mongo-subset-export,
  mongo-subset-import-workflows) individually or as a full flow. Export supports sync_mode applicative
  (sync_anonymized_data) or raw (sync_raw_adaptation_data, Workday-only). Step 1 asks US vs EU region, then the same
  step-by-step flow as before. Use when the user wants to import mongo data, sync mongo data, export mongo data to S3,
  provision ephemeral MongoDB for local usage, raw re-adapt subset export, or import from S3 into production-QA or
  ephemeral mongo.
---
# MongoDB Data Sync

Sync MongoDB data from a **source environment** (`production`, `preprod`, or `production_qa`) into **ephemeral mongo** or **production_qa** using three Argo workflows triggered via the **Capybara MCP**.

**Terminology:** **Ephemeral mongo** is the provisioned remote MongoDB used for local development. Pass `target_environment: ephemeral_mongo` on import triggers and `dev_env_mongodb_url` for the connection host from provisioning — use "ephemeral mongo" in user-facing labels and prose.

## Prerequisites

- **Capybara MCP** configured in Cursor (see [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md) for setup)
- User has RBAC permissions for the `mongo-data-sync-workflows` namespace (check with `cell_event_router_get_my_permissions`)
- **RBAC access must be requested in advance.** Before triggering any Argo workflow, the user must request permission from the **Cloud team** to run workflows in the `mongo-data-sync-workflows` namespace. Without this, all triggers will be rejected with a permission error.
- **Cell ID lookup (export from `production` / `preprod`):** local clones of **`gimme`** and **`HSAccountSettings`** under `$HSCODE` enable automatic `cell_id` resolution. If repos are missing, the skill asks whether to clone them or enter `cell_id` manually. **`production_qa` source always uses `cell_id: "0000"`** — no repo check needed.

## Regions

| Step 1 choice | S3 bucket | Workflow `parameters.region` | Capybara AWS `region` | Provisioning |
|---|---|---|---|---|
| **US** | `hs-mongo-data-sync-us` | `us` | `us-east-1` (when needed) | `production_qa` — dev-env API (default) |
| **EU** | `hs-mongo-data-sync-eu` | `eu` | `eu-central-1` (when needed) | Same EU cluster as export source — **helm only** |

EU deploys to legacy **`services-production-de`** (production-DE accounts, cell `0000`) and EU dplane cells (`production-0002`, `production-0007`, `preprod-0004`, `preprod-0006`). See `ops-workflows/workflows/mongodb-data-sync/`.

---

## Overview

```
Source Environment ──► S3 (hs-mongo-data-sync-{us|eu}) ──► Target Environment
   (export)                                                  (import)
```

Three workflows, all in namespace **`mongo-data-sync-workflows`**:

| Workflow Template | Purpose |
|---|---|
| `data-sync-provisioning-workflows` | Provision ephemeral MongoDB for local usage (US: optionally empty PostgreSQL / OpenSearch too) |
| `mongo-subset-export-workflows` | Export source data to S3 |
| `mongo-subset-import-workflows` | Import from S3 into target |

Export and import are **MongoDB only**. PostgreSQL and OpenSearch are provisioned empty — see **Optional PostgreSQL / OpenSearch (US only)**.

Each workflow can be triggered **independently** or as part of a **full flow**.

---

## Interactive flow (required — start here)

When the user invokes this skill (`/mongodb-data-sync` or similar), collect parameters **step by step** using **`AskQuestion`** — **one question per step**. Do **not** dump options in prose or ask the user to type enum values. Do **not** skip ahead to export/import triggers until the intent path is clear.

If the user's first message already states region or intent unambiguously (e.g. "EU import from S3"), map it and continue from the next required step only.

### Step 1 — data region (always first)

**AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `us` | **US** — `hs-mongo-data-sync-us`, US cells, production-QA provisioning |
| `eu` | **EU** — `hs-mongo-data-sync-eu`, production-DE legacy + EU cells, helm provisioning |

Store as **`data_region`** for the rest of the session. All S3 paths, workflow `parameters.region`, and Capybara routing derive from this choice.

If the user says "DE", "Germany", "EU", or "production-DE" → `eu`. If they say "US", "QA", or "production-QA" without EU context → `us`. When unclear, always **AskQuestion**.

### Step 2 — workflow intent

**AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `full_sync` | **Full sync** — provision ephemeral mongo, export from source, import into ephemeral mongo |
| `export_only` | **Export only** — export MongoDB data from source to S3 |
| `import_only` | **Import only** — import from S3 into production_qa or ephemeral mongo |
| `provision_only` | **Provision only** — create ephemeral MongoDB for local dev |

**Routing after Step 2:**

| Choice | Next steps |
|---|---|
| `full_sync` | Step 3 (`sync_mode`) → export parameter collection (Steps 4+) with **`target_environment` fixed to `ephemeral_mongo` (ephemeral mongo)** → provision → export trigger → import trigger (see **Full Flow — Use Case B**) |
| `export_only` | Step 3 (`sync_mode`) → export parameter collection (Steps 4+) |
| `import_only` | Skip to **Import Data from S3** section — collect import parameters step by step (no `sync_mode`) |
| `provision_only` | Skip to **Provision Ephemeral MongoDB** section — collect provisioning parameters step by step (no `sync_mode`) |

### Step 3 — `sync_mode` (export paths only)

Ask **only** when Step 2 is `full_sync` or `export_only`. **Skip** for `import_only` and `provision_only`.

**AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `applicative` | **Applicative sync** — `sync_anonymized_data.py` (default; anonymized applicative data) |
| `raw` | **Raw sync** — `sync_raw_adaptation_data.py` (Workday re-adapt; raw cluster + supporting collections) |

If the user already said "raw sync" / "raw re-adapt" in the same turn as invoking the skill, you may select `raw` without re-asking — otherwise always use **AskQuestion**.

---

## Detect User Intent (natural language)

| User says | Step |
|---|---|
| "EU", "DE", "Germany", "production-DE", "eu-central-1" | Step 1 → `eu` |
| "US", "production-QA", "services-qa" (without EU context) | Step 1 → `us` |
| "sync mongo data", "full mongo sync", "end to end sync" | Step 2 → `full_sync` |
| "export mongo data", "export to S3" | Step 2 → `export_only` |
| "raw sync", "raw re-adapt", "export raw adaptation data" | Step 2 → `export_only` (then Step 3 → `raw`) |
| "import from S3", "import mongo data from S3" | Step 2 → `import_only` |
| "provision ephemeral mongo", "provision remote mongo", "create mongo for local" | Step 2 → `provision_only` |

### Common parameters

Collect **`email`** once before the **first** workflow trigger in the session (export, import, or provision). **Never ask for `user_email` and `slack_user_email` separately** — they are always the same address. Reuse the collected value for:

| Workflow field | Maps from collected `email` |
|---|---|
| `parameters.user_email` | export / import |
| `parameters.email` | provisioning |
| `slack_user_email` | all workflows (top-level) |

| Parameter | Required | Notes |
|---|---|---|
| `email` | Yes | Workday email (`@workday.com`). Used for Slack notifications and as requester on all workflows. Ask **once**; skip on later steps if already collected. |

---

## Provision Ephemeral MongoDB (`data-sync-provisioning-workflows`)

Creates an ephemeral MongoDB instance for local development. **Only needed when the target is ephemeral mongo** (`target_environment: ephemeral_mongo`).

MongoDB is always provisioned. In **US** the same workflow can also create an empty PostgreSQL (appdb) and OpenSearch with external access — see **Optional PostgreSQL / OpenSearch (US only)** below.

| `data_region` | Backend | Capybara `environment` | Mongo hostname | Credentials SM |
|---|---|---|---|---|
| **US** | dev-env API (default on `services-qa`) | `production_qa` | `mongodb-<env_name>.dev-env.omcomcom.com` | `production-qa/0000/mongodb-atlas-dev-env` |
| **EU** | helm only (Bitnami + NLB) | See **EU cluster routing** below | `mongodb-<env_name>.<domain>` | `{env}/{cell}/mongodb-atlas-mongo-sync` |

EU MongoDB username is **`mongo-sync`** (not `dev-env`). VPN required for connectivity.

### Collect parameters

When reached from Step 2 **`provision_only`**, collect **one parameter per AskQuestion step** (or free text where noted):

1. **`env_name`** — free text (lowercase alphanumeric, optional hyphens, e.g. `dev-test`)
2. **`email`** — free text (`@workday.com`) **only if not already collected** (see Common parameters)
3. **`ttl`** — **AskQuestion**: `8h` | `12h` | `24h` (default `8h`)
4. **US only — `provision_postgresql`** — **AskQuestion**: `Yes` | `No` (default `No`). See **Optional PostgreSQL / OpenSearch (US only)**.
5. **US only — `provision_opensearch`** — **AskQuestion**: `Yes` | `No` (default `No`). Same section.
6. **EU only — `provision_cluster`** (Step 2 `provision_only` with no export source yet) — **AskQuestion** (single choice):

| Option id | Label | Capybara routing |
|---|---|---|
| `production_de` | **production-DE legacy** (`services-production-de`) | `environment: "production"`, `region: "eu-central-1"`, `cell: "0000"` |
| `production_0002` | **production-0002** | `environment: "production"`, `region: "eu-central-1"`, `cell: "0002"` |
| `production_0007` | **production-0007** | `environment: "production"`, `region: "eu-central-1"`, `cell: "0007"` |
| `preprod_0004` | **preprod-0004** | `environment: "preprod"`, `region: "eu-central-1"`, `cell: "0004"` |
| `preprod_0006` | **preprod-0006** | `environment: "preprod"`, `region: "eu-central-1"`, `cell: "0006"` |

For **`full_sync`** in EU, **skip** this question — derive `provision_cluster` from export `source_environment` + `cell_id` (see **EU cluster routing**).

### Optional PostgreSQL / OpenSearch (US only)

Ask both questions **only when `data_region` is `us`** (any provisioning path, including `full_sync`). **Skip entirely for EU** — helm mode is MongoDB only and the workflow fails validation if either flag is `true`.

| Parameter | Question | Trigger value |
|---|---|---|
| `provision_postgresql` | "Also provision an empty PostgreSQL (appdb) with external access?" | `"true"` / `"false"` (default `"false"`) |
| `provision_opensearch` | "Also provision an empty OpenSearch (Elastic) with external access?" | `"true"` / `"false"` (default `"false"`) |

Tell the user before they choose:

- Both datastores are created **empty**. This skill's export and import steps cover **MongoDB only** — they do not populate PostgreSQL or OpenSearch.
- Loading data into them is a separate manual flow (run from `data_sync_worker` after Mongo is loaded) — see **References**.
- OpenSearch has **no authentication**; it is reachable only over VPN / Zscaler on `omcomcom.com`.

### Trigger — US (`data_region: us`)

```json
{
  "event_type": "argo_workflow",
  "name": "data-sync-provisioning-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production_qa",
  "parameters": {
    "env_name": "<env_name>",
    "email": "<email>",
    "ttl": "<ttl>",
    "provision_postgresql": "<true_or_false>",
    "provision_opensearch": "<true_or_false>"
  },
  "slack_user_email": "<email>"
}
```

Pass the flags as the strings `"true"` / `"false"` (never booleans). Omit them when the user declined both — the workflow defaults to `"false"`.

### Trigger — EU legacy production-DE (`provision_cluster: production_de`)

```json
{
  "event_type": "argo_workflow",
  "name": "data-sync-provisioning-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "eu-central-1",
  "cell": "0000",
  "parameters": {
    "env_name": "<env_name>",
    "email": "<email>",
    "ttl": "<ttl>",
    "provision_mode": "helm"
  },
  "slack_user_email": "<email>"
}
```

Account-based alternative: omit `region` and `cell`; set `"environment": "production"` and `"hs_tenant_id": "<account_id>"`. For **`source_environment: production_de`**, prefer explicit routing above instead.

### Trigger — EU dplane cell (example: `production-0002`)

```json
{
  "event_type": "argo_workflow",
  "name": "data-sync-provisioning-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "eu-central-1",
  "cell": "0002",
  "parameters": {
    "env_name": "<env_name>",
    "email": "<email>",
    "ttl": "<ttl>",
    "provision_mode": "helm"
  },
  "slack_user_email": "<email>"
}
```

Use `environment: "preprod"` and the matching `cell` for preprod EU clusters. Cluster overlays default `provision_mode: helm` — still pass it explicitly on EU triggers.

Call `cell_event_router_trigger_event` on the **Capybara MCP** (`user-capybara`) with the above.

### After triggering

Tell the user:

1. Wait for the **Slack notification** — it contains the MongoDB URL and credentials secret name.
2. MongoDB URL format:
   - **US:** `mongodb-<env_name>.dev-env.omcomcom.com`
   - **EU legacy production-DE:** `mongodb-<env_name>.de.omcomcom.com`
   - **EU production cell:** `mongodb-<env_name>.production.omcomcom.com`
   - **EU preprod cell:** `mongodb-<env_name>.preprod.omcomcom.com`
3. Credentials are in AWS Secrets Manager:
   - **US:** `production-qa/0000/mongodb-atlas-dev-env`
   - **EU:** `{environment}/{cell}/mongodb-atlas-mongo-sync` (e.g. `production-de/0000/...` or `production/0002/...`)
4. **Save the MongoDB URL** — it is needed for the import step (`dev_env_mongodb_url` workflow parameter).
5. **The import can only be triggered after ephemeral mongo is accessible** (typically ~10 minutes after provisioning). Verify connectivity before proceeding:
   ```
   mongosh "mongodb://<USER>:<PASSWORD>@mongodb-<env_name>.<domain>:27017"
   ```
   **US:** `<USER>` is `dev-env`. **EU:** `<USER>` is `mongo-sync`. If the connection fails, wait a few more minutes and retry.

**When `provision_postgresql` or `provision_opensearch` was `true`** (US only), also tell the user:

| Store | External endpoint | Access |
|---|---|---|
| PostgreSQL | `postgres-<env_name>.dev-env.omcomcom.com:5432` | database `app_db`, user `datapipeline`; password from K8s secret `postgresql` in namespace `<env_name>` |
| OpenSearch | `http://elastic-<env_name>.dev-env.omcomcom.com:9200` | no authentication (VPN / Zscaler only) |

The Slack notification carries both URLs. Both stores start **empty** — the import step below loads MongoDB only.

---

## Export Data to S3 (`mongo-subset-export-workflows`)

Exports MongoDB data from a source environment to `s3://hs-mongo-data-sync-<us|eu>/<dataset_name>/` (bucket suffix from Step 1 `data_region`).

The workflow runs **`sync_mode=applicative`** (`sync_anonymized_data.py`) or **`sync_mode=raw`** (`sync_raw_adaptation_data.py`, Workday accounts only), then `mongoexport` and S3 upload.

### Interactive parameter collection (required)

After Step 2 (`export_only` or `full_sync`) and Step 3 (`sync_mode`), continue collecting export parameters **step by step** using **`AskQuestion`** — **one question per step**. Do **not** dump a parameter table and ask the user to reply in prose.

**Mode discipline (code wins):** after `sync_mode` is chosen, collect and trigger **only parameters that script uses**. Do **not** ask about or mention irrelevant parameters.

| Parameter | Applicative (`sync_anonymized_data.py`) | Raw (`sync_raw_adaptation_data.py`) |
|---|---|---|
| `target_environment` | Yes | Yes |
| `sync_mode` | Yes | Yes |
| `source_environment`, `account_id` | Yes | Yes (Workday only) |
| `cell_id` | Auto from HSAccountSettings (Step 6b) or manual fallback (Step 6c) | Same |
| `sync_shared_users`, `sync_self_service` | Yes — **only** for ephemeral mongo (`target_environment: ephemeral_mongo`) | Yes — **only** for ephemeral mongo (`target_environment: ephemeral_mongo`) |
| `action_type` | Applicative list | Raw list (different) |
| `ids` | Yes (required) | Yes (required), except `sync_base_tables` |
| `dataset_name`, `user_email`, `region` | Yes | Yes |
| `include_closed_req` | Yes — **only** when `action_type` is `sync_req` or `sync_user` | **Do not ask** — not passed to script |
| `include_setting_tables` | Yes | **Do not ask** — not passed to script |
| `supporting_collections` | **Do not ask** — not passed to script | Yes |

Only free-text fields: `account_id`, `cell_id` (manual fallback only), `dataset_name`, `ids` (required when applicable), and `email` (if not already collected).

---

### Step 4 — `target_environment` (export only; skip for `full_sync` or EU)

Collect `target_environment` — it determines whether optional shared-user / self-service export flags are offered.

**If Step 2 was `full_sync`:** set `target_environment` to **`ephemeral_mongo`** and **skip this question**.

**If `data_region` is `eu`:** set `target_environment` to **`ephemeral_mongo`** and **skip this question** — EU import supports ephemeral mongo only (no production-QA import).

**If Step 2 was `export_only` and `data_region` is `us`:** **AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `production_qa` | **production_qa** — import target is production-QA |
| `ephemeral_mongo` | **Ephemeral mongo** — provisioned remote MongoDB for local dev (enables optional `sync_shared_users` / `sync_self_service`) |

---

### Common steps (both sync modes)

#### Step 5 — `source_environment`

**If `data_region` is `us` — AskQuestion** (single choice): `production_qa` | `production` | `preprod`

**If `data_region` is `eu` — AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `production_de` | **production_de** — legacy production-DE cluster (`services-production-de`, cell `0000`) |
| `production` | **production** — EU production dplane cell |
| `preprod` | **preprod** — EU preprod dplane cell |

#### Step 6 — `account_id`

Ask for account/tenant id (free text). **Raw mode:** must be **Workday** — script rejects other ATS types.

#### Step 6a — `cell_id` setup (after `account_id`)

Run **immediately after** the user provides `account_id`.

**If `source_environment` is `production_qa` (US):** set `cell_id` to **`0000`** and skip to Step 7 — no repo check or lookup needed.

**If `source_environment` is `production_de` (EU):** set `cell_id` to **`0000`** and skip to Step 7 — no repo check or lookup needed.

**If `source_environment` is `production` or `preprod`:**

1. Run the repo check:

```bash
cd "${HS_AI_KNOWLEDGE_ROOT:-~/hiredscore/git/hs-ai-knowledge}" && \
uv run python skills/data-platform/mongodb-data-sync/scripts/check_cell_id_prerequisites.py
```

2. If `"ready": true`, continue to **Step 6b** (automatic lookup).

3. If `"ready": false`, tell the user which repos are missing (`missing` list + expected paths), then **AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `clone_repos` | **Clone repos** — clone `gimme` + `HSAccountSettings` and resolve `cell_id` automatically (recommended) |
| `manual_cell_id` | **Enter cell ID manually** — skip cloning; I will provide the cell ID |

**If `clone_repos`:**

- Give the exact **`clone_instructions`** from the script output (one command per line).
- Ask the user to run them (including `pip install -e .` / `uv pip install -e .` in `gimme`), then confirm when done.
- Re-run `check_cell_id_prerequisites.py`. If still not ready, repeat instructions; if ready, continue to **Step 6b**.

**If `manual_cell_id`:**

- Continue to **Step 6c** — do **not** run Step 6b.

Override paths with env vars when needed: `HSCODE`, `GIMME_ROOT`, `HIREDSCORE_SETTINGS_PATH`.

#### Step 6b — resolve `cell_id` automatically (do not ask the user)

Run only when Step 6a repo check passed (`"ready": true`) or the user chose **`clone_repos`** and repos are now on disk. **Do not** run this step if the user chose **`manual_cell_id`**.

After `account_id` and `source_environment` are known, **resolve `cell_id` yourself** via gimme's `get_account_cell_id`.

1. Run the helper script from this skill (wraps gimme account settings utils):

```bash
cd "${HS_AI_KNOWLEDGE_ROOT:-~/hiredscore/git/hs-ai-knowledge}" && \
uv run python skills/data-platform/mongodb-data-sync/scripts/resolve_cell_id.py \
  --account-id "<account_id>" \
  --source-environment "<source_environment>" \
  --data-region "<data_region>"
```

Use `production` or `preprod` as `--source-environment` (not `production_de` — that path always uses cell `0000`).

2. The script delegates to `hs_gimme.account_settings_manager.get_account_cell_id` and `get_account_region` — same logic used across HiredScore services.
3. Parse the JSON stdout. Use the returned `cell_id` for Capybara routing and workflow parameters.
4. Tell the user which `cell_id` was resolved (briefly).
5. If the script exits non-zero, reports a **region mismatch** (account AWS region vs Step 1 `data_region`), or the JSON includes **`region_warning`** (account has no region in HSAccountSettings), stop and surface the warning to the user — do not proceed with workflow triggers until they confirm the Step 1 `data_region` is correct.

#### Step 6c — `cell_id` manual fallback

Run only when the user chose **`manual_cell_id`** in Step 6a (repos missing and user declined to clone).

Collect `cell_id` for Capybara routing and workflow parameters:

- Prefer **AskQuestion** (single choice) using `cells_metadata_list_environments` to list valid cells for the source environment and Step 1 `data_region` when unsure.
- Legacy US: `services-preprod` / `services-production-big` use **`0000`**. Legacy EU production-DE uses **`0000`**.
- Per-cell Argo UIs use that cell only (e.g. `preprod-0004` → `0004`, `production-0002` → `0002`).
- If cell list is unavailable, ask the user for the cell ID as free text (four-digit string, e.g. `0002`).

Warn the user that **`cell_id` must match the account's cell in HSAccountSettings** — wrong cell causes export/workflow failures.

Then continue to Step 7.

#### Step 7 — `action_type` (lists differ by mode — see below)

#### Step 8 — `ids` (required)

**Do not offer a “full sync” / empty-`ids` option** for applicative or raw mode.

- **Skip this step** when `action_type` is `sync_base_tables` (script syncs full tables without an id filter).
- **Otherwise**, ask the user to paste **space-separated** Mongo `_id` values (**required**, 1–50 ids).

Remind them: Workday ids must be **exact ASCII** from MongoDB (e.g. `JOB_APPLICATION-3-999291`). Do not accept empty `ids` in the trigger payload.

#### Step 9 — `dataset_name`

Ask for a unique dataset name (free text). Export fails if `s3://hs-mongo-data-sync-<us|eu>/<dataset_name>/` already exists (use Step 1 `data_region` for the bucket suffix).

#### Step 10 — `email`

Ask for **`email`** (`@workday.com`) **once** if not already collected. Pass the same value as `parameters.user_email` and top-level `slack_user_email` on export triggers.

---

### Ephemeral-mongo-only steps (`target_environment=ephemeral_mongo`)

Run these **after** common steps. **Skip entirely when `target_environment` is `production_qa`.**

#### Step 11a — `sync_shared_users`

**AskQuestion**: `Yes` | `No` (default `No`). Copy all users for `account_id` from multi-tenant `shared_SOURCE_ENV` into the exported `shared_local` DB. Independent of `action_type`.

#### Step 11b — `sync_self_service`

**AskQuestion**: `Yes` | `No` (default `No`). Copy `self_service_layer` docs for `account_id` from `self_service_SOURCE_ENV` into `self_service_local` (rewrites env/account paths). Independent of `action_type`.

---

### Applicative-only steps (`sync_mode=applicative`)

Run these **after** common Step 7 `action_type` is chosen. **Skip entirely for raw mode.**

#### Step 7a — `action_type`

**AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `sync_req` | Requisitions |
| `sync_user` | Users |
| `sync_candidate` | Candidates |
| `sync_pipeline` | Pipeline |
| `sync_base_tables` | Base tables |
| `sync_recruiting_group` | Recruiting groups |

#### Step 7b — `include_closed_req` (only if `action_type` is `sync_req` or `sync_user`)

**AskQuestion**: `Yes` | `No` (default `No`). **Skip this step** for `sync_candidate`, `sync_pipeline`, `sync_base_tables`, `sync_recruiting_group`.

#### Step 7c — `include_setting_tables`

**AskQuestion**: `Yes` | `No` (default `No`). Syncs setting tables (`ats_data`, `sources`, `organization`, `motive_domains`) before the main action.

---

### Raw-only steps (`sync_mode=raw`)

Run these **after** common steps. **Skip applicative-only steps entirely.**

#### Step 7a — `action_type`

**AskQuestion** (single choice). **Code wins** — only types in `sync_raw_adaptation_data.py`:

| Option id | Label |
|---|---|
| `sync_application` | Applications (`application_raw_entity`) |
| `sync_req` | Requisitions (`req_raw_entity`) |
| `sync_candidate` | CRM candidates (`candidate_raw_entity`) |
| `sync_interview` | Interviews (`interview_raw_entity`) |
| `sync_job_application_note` | Job application notes (`job_application_note_raw_entity`) |
| `sync_employee` | Employees (`employee_raw_entity`) |
| `sync_user` | ATS users (`ats_users_raw_entity`) |
| `sync_base_tables` | All Workday main raw collections |

Do **not** offer `sync_pipeline` or `sync_recruiting_group`.

#### Step 7d — `supporting_collections`

**AskQuestion** (single choice):

| Option id | Label |
|---|---|
| `all` | **All** supporting collections — enricher rules + adapt-time collections (recommended) |
| `none` | **None** — main raw entities only |
| `adapt_time_subset` | **Pick adapt-time collections** only |

If **`adapt_time_subset`**, **AskQuestion** with **`allow_multiple: true`**:

| Option id | Label |
|---|---|
| `status_history_raw_entity` | Status history |
| `agencies_raw_entity` | Agencies |
| `job_family_groups_raw_entity` | Job family groups |
| `hirevue_assessments_raw_entity` | HireVue assessments |

Pass as a **space-separated** string (e.g. `agencies_raw_entity hirevue_assessments_raw_entity`). For `all` or `none`, pass that literal string.

> For a custom enricher subset beyond adapt-time collections, use `all` or inspect `available_supporting_collections()` in `sync_raw_adaptation_data.py` after `account_id` is known.

---

### Routing

Use Step 1 **`data_region`** for the workflow `parameters.region` value (`us` or `eu`) and AWS `region` when required.

**Capybara accepts only** `production`, `preprod`, and `production_qa` as top-level `environment` — **not** `production_de`. Legacy production-DE (`services-production-de`) uses workflow `source_environment: production_de` but Capybara routing is always:

```json
"environment": "production",
"region": "eu-central-1",
"cell": "0000"
```

Or account-based (recommended when `account_id` is known): `environment: "production"`, `hs_tenant_id: "<account_id>"` — do **not** pass `region` or `cell`.

Capybara rewrites legacy cell `0000` to `environment: legacy`, `region: us-east-1` on the EventBridge event and injects `legacy_env: production_de` for the consumer. **Slack may show `legacy / us-east-1`** — that is expected; the consumer targets `services-production-de`.

**When triggering legacy production-DE**, always pass **all three** Capybara routing fields explicitly (do **not** omit `region` or `cell`, and do **not** use `environment: "production_de"`):

```json
"environment": "production",
"region": "eu-central-1",
"cell": "0000"
```

Account-based routing (`hs_tenant_id` only) also works for legacy accounts but **prefer explicit routing above** when `source_environment` is `production_de`.

#### US export (`data_region: us`)

| Source | Capybara routing |
|---|---|
| `production_qa` | `environment: "production_qa"` — legacy auto-rewrite, no `region`/`cell` needed |
| `production` | `environment: "production"`, `region: "us-east-1"`, `cell: "<cell_id>"` — from Step 6b or 6c |
| `preprod` | `environment: "preprod"`, `region: "us-east-1"`, `cell: "<cell_id>"` — from Step 6b or 6c; legacy accounts default to `0000` |

#### EU export (`data_region: eu`)

| Source | Capybara routing |
|---|---|
| `production_de` | `environment: "production"`, `region: "eu-central-1"`, `cell: "0000"` — or `environment: "production"`, `hs_tenant_id: "<account_id>"` |
| `production` | `environment: "production"`, `region: "eu-central-1"`, `cell: "<cell_id>"` — from Step 6b or 6c |
| `preprod` | `environment: "preprod"`, `region: "eu-central-1"`, `cell: "<cell_id>"` — from Step 6b or 6c |

#### EU cluster routing (provision + import)

Derive the Capybara target for **provisioning** and **import** from export `source_environment` + `cell_id` (or the `provision_cluster` choice from provision-only):

| `source_environment` | `cell_id` | Capybara routing | Mongo DNS domain |
|---|---|---|---|
| `production_de` | `0000` | `environment: "production"`, `region: "eu-central-1"`, `cell: "0000"` | `de.omcomcom.com` |
| `production` | `0002`, `0007`, … | `environment: "production"`, `region: "eu-central-1"`, `cell: "<cell_id>"` | `production.omcomcom.com` |
| `preprod` | `0004`, `0006`, … | `environment: "preprod"`, `region: "eu-central-1"`, `cell: "<cell_id>"` | `preprod.omcomcom.com` |

**US** provision/import always use `environment: "production_qa"`. **EU** never uses `production_qa`.

### Trigger

Pass **only mode-relevant** parameters. Do not include `supporting_collections` for applicative exports. Do not include `include_closed_req` or `include_setting_tables` for raw exports.

When **`target_environment` is `ephemeral_mongo`**, add these to `parameters` on the export trigger (regardless of source or `sync_mode`):

```json
"sync_shared_users": "<sync_shared_users>",
"sync_self_service": "<sync_self_service>"
```

Do **not** pass `sync_shared_users` or `sync_self_service` when `target_environment` is `production_qa`.

#### Applicative — production_qa source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production_qa",
  "parameters": {
    "sync_mode": "applicative",
    "source_environment": "production_qa",
    "cell_id": "0000",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "include_closed_req": "<Yes_or_No>",
    "ids": "<ids>",
    "include_setting_tables": "<Yes_or_No>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

Omit `include_closed_req` when `action_type` is not `sync_req` or `sync_user` (use `No`). Omit `ids` when `action_type` is `sync_base_tables`; otherwise `ids` is **required** (non-empty).

#### Applicative — preprod source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "preprod",
  "region": "us-east-1",
  "cell": "<cell_id>",
  "parameters": {
    "sync_mode": "applicative",
    "source_environment": "preprod",
    "cell_id": "<cell_id>",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "include_closed_req": "<Yes_or_No>",
    "ids": "<ids>",
    "include_setting_tables": "<Yes_or_No>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

#### Applicative — production source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "us-east-1",
  "cell": "<cell_id>",
  "parameters": {
    "sync_mode": "applicative",
    "source_environment": "production",
    "cell_id": "<cell_id>",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "include_closed_req": "<Yes_or_No>",
    "ids": "<ids>",
    "include_setting_tables": "<Yes_or_No>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

#### Raw — production_qa source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production_qa",
  "parameters": {
    "sync_mode": "raw",
    "source_environment": "production_qa",
    "cell_id": "0000",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "supporting_collections": "<all_or_none_or_space_separated>",
    "ids": "<ids>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

#### Raw — preprod source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "preprod",
  "region": "us-east-1",
  "cell": "<cell_id>",
  "parameters": {
    "sync_mode": "raw",
    "source_environment": "preprod",
    "cell_id": "<cell_id>",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "supporting_collections": "<all_or_none_or_space_separated>",
    "ids": "<ids>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

#### Raw — production source

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "us-east-1",
  "cell": "<cell_id>",
  "parameters": {
    "sync_mode": "raw",
    "source_environment": "production",
    "cell_id": "<cell_id>",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "supporting_collections": "<all_or_none_or_space_separated>",
    "ids": "<ids>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "us"
  },
  "slack_user_email": "<email>"
}
```

#### Applicative — EU production_de source (`data_region: eu`)

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-export-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "eu-central-1",
  "cell": "0000",
  "parameters": {
    "sync_mode": "applicative",
    "source_environment": "production_de",
    "cell_id": "0000",
    "account_id": "<account_id>",
    "action_type": "<action_type>",
    "include_closed_req": "<Yes_or_No>",
    "ids": "<ids>",
    "include_setting_tables": "<Yes_or_No>",
    "dataset_name": "<dataset_name>",
    "user_email": "<email>",
    "region": "eu",
    "sync_shared_users": "<Yes_or_No>",
    "sync_self_service": "<Yes_or_No>"
  },
  "slack_user_email": "<email>"
}
```

#### Applicative — EU production / preprod cell

Same shape as US production/preprod triggers, but use `"region": "eu-central-1"` at the top level and `"region": "eu"` in `parameters`. Add `sync_shared_users` / `sync_self_service` when exporting for ephemeral mongo.

Call `cell_event_router_trigger_event` on the **Capybara MCP** (`user-capybara`) with the above. For raw triggers: omit `ids` only for `sync_base_tables`; otherwise `ids` is **required** (non-empty).

### After triggering

Tell the user:

1. Wait for the workflow to complete (check Slack or Argo UI).
2. The output S3 path is: `s3://hs-mongo-data-sync-<us|eu>/<dataset_name>/` (from Step 1 `data_region`)
3. **Save this S3 path** — it is needed for the import step.

**`sync_shared_users` / `sync_self_service` notes (ephemeral mongo only):**

- Do **not** offer, collect, or pass these when `target_environment` is `production_qa`.
- Offer them only when the user is syncing into ephemeral mongo (`target_environment: ephemeral_mongo`).
- Both flags are optional and run **in addition to** `action_type` (not instead of it).
- `sync_shared_users` filters strictly by `account_id` in the multi-tenant shared DB — other tenants' users are never copied.
- `sync_self_service` filters by `metadata.account_id` + `metadata.environment`; `file_path` is rewritten for the local destination inside the workflow pod.
- **Requires** `data_sync_worker` with HSDEV-46183 **and** `ops-workflows` PR #2249 (`sync_shared_users` / `sync_self_service` wired into the `mongo-subset-export` workflow template).

---

## Import Data from S3 (`mongo-subset-import-workflows`)

Imports exported data from S3 into **production_qa** (US only) or **ephemeral mongo**.

### Collect parameters

When reached from Step 2 **`import_only`**, collect **one parameter per step**:

1. **`s3_path`** — free text (full S3 path from export, e.g. `s3://hs-mongo-data-sync-us/my-dataset/` or `s3://hs-mongo-data-sync-eu/my-dataset/`)
2. **`target_environment`** — **US only:** **AskQuestion**: `production_qa` | `ephemeral_mongo` (label **Ephemeral mongo** for `ephemeral_mongo`). **EU:** set to **`ephemeral_mongo`** and skip (EU import is ephemeral mongo only).
3. **`dev_env_mongodb_url`** — free text (**only** when target is ephemeral mongo / `ephemeral_mongo`)
4. **EU only — `import_cluster`** (when not already known from a prior provision step in this session) — same options as **EU cluster routing** / provision `provision_cluster` **AskQuestion**
5. **`db_suffix`** — optional; only ask if user wants to override default
6. **`email`** — only if not already collected (see Common parameters)

**Do NOT pass `user` or `password`** — credentials come from deployment secrets automatically.

### Trigger

For **production_qa** target:

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-import-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production_qa",
  "parameters": {
    "s3_path": "<s3_path>",
    "target_environment": "production_qa",
    "user_email": "<email>"
  },
  "slack_user_email": "<email>"
}
```

For **ephemeral mongo** target (`target_environment: ephemeral_mongo`) — **US**:

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-import-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production_qa",
  "parameters": {
    "s3_path": "<s3_path>",
    "target_environment": "ephemeral_mongo",
    "dev_env_mongodb_url": "<dev_env_mongodb_url>",
    "user_email": "<email>"
  },
  "slack_user_email": "<email>"
}
```

For **ephemeral mongo** target — **EU legacy production-DE**:

```json
{
  "event_type": "argo_workflow",
  "name": "mongo-subset-import-workflows",
  "namespace": "mongo-data-sync-workflows",
  "environment": "production",
  "region": "eu-central-1",
  "cell": "0000",
  "parameters": {
    "s3_path": "<s3_path>",
    "target_environment": "ephemeral_mongo",
    "dev_env_mongodb_url": "<dev_env_mongodb_url>",
    "user_email": "<email>"
  },
  "slack_user_email": "<email>"
}
```

For EU dplane cells, use `environment: "production"` or `"preprod"` with `region: "eu-central-1"` and the matching `cell` (not `0000` legacy routing).

Include `db_suffix` in `parameters` only when the user wants to override the default (`_local` for ephemeral mongo, `_production_qa` for production_qa).

Call `cell_event_router_trigger_event` on the **Capybara MCP** (`user-capybara`) with the above.

### After triggering

Tell the user:

1. Wait for the Slack notification confirming success or failure.
2. Database suffix: `_local` for ephemeral mongo, `_production_qa` for production_qa (e.g. `jaipur_local`).
3. For ephemeral mongo:
   - **US:** `mongosh "mongodb://dev-env:<PASSWORD>@mongodb-<ENV_NAME>.dev-env.omcomcom.com:27017/"` (password from `production-qa/0000/mongodb-atlas-dev-env`)
   - **EU:** `mongosh "mongodb://mongo-sync:<PASSWORD>@mongodb-<ENV_NAME>.<domain>:27017/"` (password from `{env}/{cell}/mongodb-atlas-mongo-sync`)

---

## Full Flow

When Step 2 is **`full_sync`**, orchestrate **Use Case B** below after export parameters are collected.

When the user wants export + import to **production_qa** without ephemeral mongo (**US only**), use Step 2 **`export_only`**, then **`import_only`** (or run export then import manually) — not `full_sync`.

### Use Case A: Target = production_qa (US only)

1. **Export** — collect export parameters (do **not** offer `sync_shared_users` / `sync_self_service`), trigger `mongo-subset-export-workflows`
2. **Import** — use the S3 path from export, trigger `mongo-subset-import-workflows` with `target_environment: production_qa`

### Use Case B: Target = ephemeral mongo

**US:**

1. **Provision** on `production_qa`, trigger `data-sync-provisioning-workflows` (ask `provision_postgresql` / `provision_opensearch` first)
2. **Export** — can run in parallel with provisioning; trigger `mongo-subset-export-workflows` and offer `sync_shared_users` / `sync_self_service`
3. Tell user to wait for Slack with MongoDB URL, then **verify connectivity** (~10 min) with `mongosh "mongodb://dev-env:<PASSWORD>@mongodb-<env_name>.dev-env.omcomcom.com:27017"` before continuing
4. **Import** on `production_qa` — only after ephemeral mongo is accessible; use S3 path from export + MongoDB URL from provisioning

**EU:**

1. **Provision** on the EU cluster from **EU cluster routing** (same cluster as export source), trigger with `provision_mode: helm`
2. **Export** — can run in parallel; trigger on export source cluster with `parameters.region: eu`
3. Verify connectivity with `mongosh "mongodb://mongo-sync:<PASSWORD>@mongodb-<env_name>.<domain>:27017"` (VPN)
4. **Import** on the **same EU cluster** as provisioning — not `production_qa`

---

## Guardrails

- **Step-by-step AskQuestion** — always start with Step 1 (**data region**). Never list all export/import options in prose. One **AskQuestion** per step.
- **Region first** — do not skip Step 1. All bucket names, workflow `parameters.region`, and Capybara AWS `region` derive from `data_region`.
- **Cell / account alignment** — prefer automatic lookup (Step 6b via gimme). If repos are missing, **AskQuestion**: clone repos or manual `cell_id` (Step 6c). Never ask for `cell_id` when repos are present and lookup succeeds. Manual `cell_id` must match the account's cell in HSAccountSettings.
- **Region / account match** — pass `--data-region` to `resolve_cell_id.py`. If the account's AWS region does not match Step 1, stop and ask the user to pick the correct region.
- **`region` has two meanings** — the top-level Capybara routing `region` (`us-east-1` or `eu-central-1`) is the AWS region for event delivery; the `region` inside `parameters` (`us` or `eu`) is the S3 bucket name suffix (`hs-mongo-data-sync-us` / `hs-mongo-data-sync-eu`). Never pass `us-east-1` or `eu-central-1` as the workflow parameter.
- **Legacy production-DE Capybara routing** — never use `environment: "production_de"` (Capybara rejects it). **Always** pass `environment: "production"`, `region: "eu-central-1"`, `cell: "0000"` on every trigger (provision, export, import). Workflow params still use `source_environment: production_de` and `parameters.region: eu`. Slack may show `legacy / us-east-1` after rewrite — expected.
- **EU constraints** — no `production_qa` export source or import target in EU; provisioning is **helm only** (no dev-env API); provision and import run on the **same EU cluster**, not `production_qa`.
- **PostgreSQL / OpenSearch are US-only and empty** — offer `provision_postgresql` / `provision_opensearch` only when `data_region` is `us`, and pass them as the strings `"true"` / `"false"`. Never offer or pass them in EU (helm mode rejects them). Never imply that export or import populates them — both stay empty until the user runs the manual `data_sync_worker` flow.
- **Fire-and-forget** — always warn the user that triggers are asynchronous. The Capybara response confirms event acceptance, not workflow completion.
- **No credentials in parameters** — never pass `user` or `password` to any workflow. Credentials come from deployment secrets.
- **Email (ask once)** — collect `email` (`@workday.com`) once per session. Reuse for `parameters.user_email`, `parameters.email` (provision), and `slack_user_email`. Never prompt separately for requester vs Slack email.
- **Slack required** — without `email` / `slack_user_email`, the user has no visibility into workflow outcomes.
- **Dataset name uniqueness** — warn the user that export fails if `dataset_name` already exists at the S3 path.
- **Ephemeral-mongo-only export flags** — offer `sync_shared_users` and `sync_self_service` only when `target_environment` is `ephemeral_mongo`. Never offer or pass them when the target is `production_qa`.
- **Export: ids required** — never trigger export with empty `ids` (except `sync_base_tables`, which omits `ids`). Do not offer random/full-collection sync via empty ids.
- **Export: mode-only parameters** — never ask about `supporting_collections` in applicative mode; never ask about `include_closed_req` / `include_setting_tables` in raw mode; only ask `include_closed_req` for applicative `sync_req` or `sync_user`.
- **Export: use AskQuestion** — collect export enums via step-by-step `AskQuestion`; never ask the user to type `action_type`, `sync_mode`, or Yes/No flags.
- **Raw sync is Workday-only** — if `sync_raw_adaptation_data.py` rejects the account, tell the user to use `sync_mode=applicative` or pick a Workday account.
- **Raw `action_type` list** — never offer `sync_pipeline` or `sync_recruiting_group` for raw mode (not implemented in the script).
- **RBAC** — if the trigger returns a permission error, tell the user to check their roles via `cell_event_router_get_my_permissions` or contact the platform team.

---

## References

- [Confluence guide: MongoDB Data Import](https://confluence.workday.com/pages/viewpage.action?pageId=4327426405)
- [Capybara Cell Event Router skill (`hs-trigger-cell-events`)](../../default/hs-trigger-cell-events/SKILL.md)
- [Condensed reference](references/confluence.md)
- **ops-workflows repo**: `workflows/mongodb-data-sync/` (mongo-provisioning, mongo-subset-import, mongo-subset-export)
- **Loading PostgreSQL / OpenSearch data** (manual, after Mongo is loaded): `gitops/dev-env/docs/sync-postgres-and-elastic-to-devenv.md`
