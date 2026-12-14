---
name: create-debug-skill
description: Generate a complete Docker-based debug skill for any HiredScore service. Explores the target repo, asks guided questions, and produces a SKILL.md + debug script that connects to a local MongoDB seeded from a mongodb-data-sync export (no Atlas), with structured debug logging and monkey-patch hooks. Use when the user wants to create a new debug skill, build a debug environment for a service, or asks about making a service debuggable locally.
---

# Create Debug Skill

Generate a debug skill for a HiredScore service following the patterns established by `debug-application-service`, `debug-candidate-parsing`, and `debug-req-parser`.

## Inputs

The user provides:

| Input | Required | Description |
|-------|----------|-------------|
| Target repo path | Yes | Path to the service repo (e.g. `~/hiredscore/git/grading`) |
| User-provided scripts | No | Scripts to wrap as primary or fallback debug paths |
| Service description | No | Brief explanation of what the service does |

## Workflow

### Phase 1: Discovery

Explore the target repo to gather service metadata. Use parallel explore subagents for speed.

**1a. Dockerfile and ECR image**

```
Glob: **/Dockerfile*
```

Extract: base image, WORKDIR, ENTRYPOINT/CMD, COPY targets, pip install commands. Infer the ECR repository name from CI config or Dockerfile comments.

Also check:

```
Glob: **/.circleci/config.yml
Glob: **/Makefile
Glob: **/docker-compose*.yml
```

**1b. Pipeline entry point and factory**

Search for the main processing class — the function that takes an entity and produces an enriched/parsed result:

```
Grep: "def process" / "def enrich" / "def parse" / "def run" in *.py
Grep: "Factory" / "factory" / "build_" / "create_" in *.py
```

Identify:
- The processor/workflow class and its `process`/`run` method signature
- The factory that constructs it (constructor args, dependencies)
- The entity type it processes (application, requisition, candidate, etc.)

**1c. MongoDB access patterns**

```
Grep: "MongoClient" / "get_mongo" / "connect_mongo" / "db_name" in *.py
Grep: "collection" / "find_one" / "find(" in *.py
```

Identify: database naming pattern (`{account}_{env}`, `shared_{env}`, etc.), collection names, primary lookup field (`_id`, `external_id`).

**1d. HS infrastructure dependencies**

Search for imports from `hs_gimme` and related modules:

```
Grep: "from hs_gimme" / "import hs_gimme" in *.py
Grep: "config_loader" / "LoggingService" / "REPORTER" / "s3_handler" in *.py
Grep: "SageMaker" / "get_models_path" / "profiling" / "redis" in *.py
```

For each dependency found, note the corresponding patch from [reference.md](reference.md).

**1e. External service calls**

```
Grep: "requests.get" / "requests.post" / "httpx" / "grpc" in *.py
Grep: "Service(" / "Client(" / "API(" in *.py
```

These become candidates for `--no-external-services` or `--skip-*` flags.

**1f. Key pipeline phases**

Read the processor/workflow class. Identify the distinct steps that should get debug log hooks (e.g., LLM calls, model inference, data transformation, merge logic).

### Phase 2: Guided Questions + User Resources

After discovery, ask the user to confirm or provide:

1. **ECR repository name** — e.g. `application-service`, `candidate-parsing`, `req-service`
2. **Primary entity and ID field** — e.g. "Application identified by `_id`" or "Requisition identified by `external_id`"
3. **MongoDB collection name** — e.g. `application`, `req`
4. **Service-specific CLI flags** — any `--skip-*` or `--only-*` flags beyond the standard set
5. **User-provided scripts** (if any):
   - **Primary script**: already knows how to run/debug the service — the generated skill wraps it with Docker infra
   - **Supplemental scripts**: for specific debug scenarios — exposed via `--run-script <name>`

Use AskQuestion for structured input where possible.

### Phase 3: Generation

Read the templates, then generate the debug skill:

1. Read [templates/debug_script_template.py](templates/debug_script_template.py) — the Python debug script reference pattern
2. Read [templates/skill_md_template.md](templates/skill_md_template.md) — the SKILL.md reference pattern
3. Read [reference.md](reference.md) — the catalog of known patches

Generate into `~/.cursor/skills/debug-<service>/`:

| File | Source | Content |
|------|--------|---------|
| `SKILL.md` | Adapt `skill_md_template.md` | Docker run recipe, flags, troubleshooting |
| `scripts/debug_<service>.py` | Adapt `debug_script_template.py` | The actual debug script |
| `scripts/aws_context.py` | Copy from `create-debug-skill/scripts/aws_context.py` | Cell-aware AWS profiles, account preflight, and SageMaker endpoint naming |
| `scripts/datasync_fetch.py` | Copy from `create-debug-skill/scripts/datasync_fetch.py` | Canonical S3 download + local Mongo seed + HS client patch helper |
| `scripts/local_debug_logger.py` | Copy from `create-debug-skill/scripts/local_debug_logger.py` | Canonical structured debug-logging helper (mounted into the container) |
| `scripts/<user_scripts>` | Copy from user | Any user-provided scripts |

#### Adapting the Python template

The template has `# === SERVICE-SPECIFIC: ... ===` placeholders. Fill each one:

| Placeholder | What to fill in |
|-------------|-----------------|
| `SERVICE_NAME` | Logger service name (e.g. `grading`, `brain`) |
| `ENTITY_ID_ARG` | CLI arg name (e.g. `--application-id`, `--req-id`) |
| `ENTITY_ID_FIELD` | MongoDB field (e.g. `_id`, `external_id`) |
| `COLLECTION_NAME` | local seeded MongoDB collection (e.g. `application`, `req`) |
| `SETUP_ENV` | Service-specific env vars beyond `setup_base_env` |
| `PATCHES` | Monkey-patches needed (pick from reference.md) |
| `DEBUG_LOGGING` | Pipeline class wrapping for intermediate logging |
| `BUILD_PIPELINE` | Factory/constructor call to build the processor |
| `RUN_PIPELINE` | The actual `processor.process(...)` call |
| `PRINT_SUMMARY` | Entity summary display function |
| `PRINT_DIFF` | Before/after diff display function |
| `ARGPARSE_EXTRA` | Service-specific CLI flags |

#### Integrating user-provided scripts

**When user provides a primary script:**
- Copy it to `scripts/`
- In the generated `debug_<service>.py`, the `RUN_PIPELINE` section imports and calls it within the standard bootstrap context (env vars set, logger ready)
- The user script receives the entity data and environment as arguments

**When user provides supplemental scripts:**
- Copy each to `scripts/`
- Add a `--run-script <name>` flag to argparse
- When `--run-script` is used, bootstrap runs normally (env, Mongo), then delegates to the named script via `runpy.run_path()` with `init_globals` containing `db`, `entity`, `args`, `debug_logger`
- Document each script in the generated SKILL.md

**When no user scripts are provided:**
- Generate the full pipeline logic from Phase 1 discovery

### Phase 4: Validation

After generating, verify:

1. The generated `debug_<service>.py` has all standard imports (`datasync_fetch` incl. `patch_hs_mongo_to_local`, argparse, json, os, sys, time, deepcopy)
2. `scripts/aws_context.py` is copied unchanged, `apply_runtime_aws_context()` runs before HS imports, and SageMaker services call `patch_sagemaker_endpoint_names()`
3. All `# === SERVICE-SPECIFIC ===` placeholders are filled (none remain)
4. The SKILL.md docker run command has correct mounts for all scripts (including `aws_context.py`, `datasync_fetch.py`, and `local_debug_logger.py`) and `--add-host host.docker.internal:host-gateway` + `-e LOCAL_MONGO_URI`
5. The SKILL.md resolves and preflights `RUNTIME_AWS_PROFILE` from environment + cell before Docker
6. The SKILL.md documents all flags (standard + service-specific)
7. Data-sync guardrails are present in the generated SKILL.md, and the mongodb-data-sync export + `datasync_fetch.py seed` steps are documented

## Standard AWS Runtime Routing

Every generated debug skill must copy `scripts/aws_context.py` unchanged. Runtime routing is based on environment + cell, never the customer account ID:

| Cell | Default runtime profile | Expected AWS account | SageMaker endpoint prefix |
|------|-------------------------|----------------------|----------------------------|
| `0000` | `default` | `749425658711` | `<environment>-` |
| Other cells | `<environment>` | `992382387429` | `<environment>-<cell>-` |

Use `HS_DEBUG_RUNTIME_AWS_PROFILE` and `HS_DEBUG_EXPECTED_AWS_ACCOUNT_ID` only for explicit exceptions. Keep the data-sync, ECR, and runtime profiles separate.

## Standard Docker Mounts (always include)

```
--add-host host.docker.internal:host-gateway
-e LOCAL_MONGO_URI='${LOCAL_MONGO_URI}'
-e AWS_PROFILE="${RUNTIME_AWS_PROFILE}"
-e HS_DEBUG_RUNTIME_AWS_PROFILE="${RUNTIME_AWS_PROFILE}"
-v ~/.cursor/skills/debug-<service>/scripts/debug_<service>.py:/home/app/debug_<service>.py
-v ~/.cursor/skills/debug-<service>/scripts/aws_context.py:/home/app/aws_context.py:ro
-v ~/.cursor/skills/debug-<service>/scripts/datasync_fetch.py:/home/app/datasync_fetch.py:ro
-v ~/.cursor/skills/debug-<service>/scripts/local_debug_logger.py:/home/app/local_debug_logger.py:ro
-v ~/hs_debug_logs:/tmp/hs_debug_logs
-v ~/hiredscore/git/HSAccountSettings:/opt/HSAccountSettings:ro
-v ~/hiredscore/git/HSConfiguration:/opt/HSConfiguration:ro
-v ~/.aws:/home/app/.aws:ro
```

Resolve `${LOCAL_MONGO_URI}` from the dataset's seed manifest with `datasync_fetch.py uri --dataset-name '<dataset_name>'` (e.g. `mongodb://host.docker.internal:47017/?directConnection=true`). The no-argument `uri` form remains available for existing callers but only uses `LOCAL_MONGO_URI` or the default port. Seed commands must include `--dataset-name`, `--source-environment`, and `--source-cell`. Bundle `aws_context.py`, `datasync_fetch.py`, and `local_debug_logger.py` into the new skill's `scripts/` directory (copy the canonical copies from `create-debug-skill/scripts/`). Add service-specific mounts as needed (model data, extra scripts, config files).

## Standard CLI Flags (always include)

| Flag | Description |
|------|-------------|
| `--account-id` | Required. Account ID. |
| `--<entity>-id` | Required. Entity ID to debug. |
| `--environment` | Required. Environment name. |
| `--cell` | Required. Cell ID. |
| `--host` | Deprecated/ignored. Connection targets the local seeded Mongo. |
| `--username` | Deprecated/ignored. Local seeded Mongo has no auth. |
| `--dry-run` | Fetch and display without processing. |
| `--save-output FILE` | Save result JSON to file. |
| `--verbose` / `-v` | Enable DEBUG logging. |
| `--run-script NAME` | Run a supplemental script instead of the main pipeline. |
| `--no-debug-logs` | Disable structured debug logging. |
| `--debug-logs-dir DIR` | Override debug log directory. |

## Data-Sync Guardrails (copy verbatim into generated SKILL.md)

1. Data comes only from the file-based mongodb-data-sync flow: export the entity to S3 (`mongo-subset-export-workflows`, requires a `slack_user_email`), download to `/tmp`, and restore into a local ephemeral MongoDB via `datasync_fetch.py seed`.
2. NEVER connect to production/preprod MongoDB Atlas directly. NEVER read `.vscode/launch.json` or `/tmp/.hs_mongo_creds.env`. There are no DB credentials to read.
3. US only — exports land in `hs-mongo-data-sync-us`.
4. The local seeded Mongo is ephemeral and has no auth; the service connects to it via `LOCAL_MONGO_URI` (`host.docker.internal`).
5. PII is already anonymized upstream by the `mongodb-data-sync` export, so the generated debug skill performs no in-script anonymization.
