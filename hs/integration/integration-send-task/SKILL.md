---
name: integration-send-task
description: Send Celery tasks to integration workers (hs_export, squid) by editing and running agent scripts in the integration repo. Supports exporting entities by ID, by type, by date range, and triggering squid readaptation. Use when the user wants to export a req, application, or candidate, trigger an adaptation, send a task to the workers, or re-adapt entities.
---

# Send Integration Task

Send Celery tasks to integration workers by configuring and running the agent scripts under `integration/agent_tools/`.

## When to Use

- User wants to export specific entities (reqs, applications, candidates) from the ATS
- User wants to trigger squid readaptation for raw entities
- User asks to "send a task", "export a req", "adapt entities", or "re-adapt"

**Prerequisite**: Integration workers must be running (see the `integration-activate-workers` skill).

---

## Task Types

### 1. Export Entities by ID (hs_export)

Fetches entities from the external ATS by their external IDs. Edit and run `integration/agent_tools/agent_hs_export_client.py`.

**Parameters to collect from the user:**

| Parameter | Values | Required |
|-----------|--------|----------|
| `environment` | `local`, `production`, `preprod` | Yes |
| `account_id` | e.g. `williams`, `hiredscore_wd` | Yes |
| `integration_type` | `IntegrationType.ATS`, `.VMS`, `.CRM`, `.HCM`, `.LMS`, `.CAP`, `.RSS` | Yes |
| `integration_name` | `AtsIntegrationType.WORKDAY`, `.SMARTRECRUITERS`, etc. | Yes |
| `export_type` | `BaseExportType.REQ`, `.APPLICATION`, `.CANDIDATE`, `.USER` | Yes |
| `external_ids` | List of IDs as they appear in the source system | Yes |
| `aws_profile` | `default`, `dev-dplane`, `preprod`, `production` | Yes — AWS profile for Secrets Manager access |
| `cell` | `0001`, `0002`, etc. | Yes — cell identifier for the target environment |

**Script template:**

```python
from hs_integration_tasks_client.hs_export_client import get_hs_export_client
from hs_integration_tasks_client.entity_types import (
    IntegrationType,
    ExportEntitiesByIdsParams,
)
from hs_integration_tasks_client.export_types.ats.base import BaseExportType
from hs_gimme.constants.ats_integration_type import AtsIntegrationType

environment = "{environment}"
account_id = "{account_id}"
integration_type = IntegrationType.ATS
integration_name = AtsIntegrationType.WORKDAY

hs_export_client = get_hs_export_client(
    environment, account_id, integration_type, integration_name
)

params = ExportEntitiesByIdsParams(
    integration_type=integration_type,
    export_type=BaseExportType.REQ,
    external_ids=["{external_id}"],
)

result = hs_export_client.export_entities_by_ids(params)
print(result)
```

### 2. Squid Readaptation

Re-adapts raw entities that are already in MongoDB. Edit and run `integration/agent_tools/agent_squid_client.py`.

**Parameters to collect from the user:**

| Parameter | Values | Required |
|-----------|--------|----------|
| `environment` | `local`, `production`, `preprod` | Yes |
| `account_id` | e.g. `williams`, `hiredscore_wd` | Yes |
| `entity` | `application`, `req`, `candidate`, `employee`, `ats_users`, `ats_users_from_req_association`, `source_system_user_from_req_association` | Yes |
| Scope | `run_all=True` or specific `query_filter` | Yes |
| `aws_profile` | `default`, `dev-dplane`, `preprod`, `production` | Yes — AWS profile for Secrets Manager access |
| `cell` | `0001`, `0002`, etc. | Yes — cell identifier for the target environment |

**Script template — adapt all of a type:**

```python
from hs_integration_tasks_client.ats_data_retrieval_client import (
    get_ats_data_retrieval_client,
)
from hs_integration_tasks_client.entity_types import IntegrationType
from hs_gimme.constants.ats_integration_type import AtsIntegrationType

environment = "{environment}"
account_id = "{account_id}"
integration_type = IntegrationType.ATS
integration_name = AtsIntegrationType.WORKDAY

client = get_ats_data_retrieval_client(environment, account_id)

result = client.send_dispatch_adapt_raw_entities(
    "{entity}",
    run_all=True,
    integration_type=integration_type,
    integration_name=integration_name,
)
print(result)
```

**Script template — adapt specific entities by query:**

```python
query = {"external_id": "{external_id}"}
result = client.send_dispatch_adapt_raw_entities(
    "{entity}",
    query_filter=query,
    integration_type=integration_type,
    integration_name=integration_name,
)
print(result)
```

---

## How to Run

1. **Edit** the appropriate agent script (`agent_hs_export_client.py` or `agent_squid_client.py`) with the user's parameters
2. **Run** from the integration repo root using the `.venv` with the correct AWS profile:

```bash
AWS_PROFILE={aws_profile} HIREDSCORE_CELL={cell} .venv/bin/python agent_tools/agent_hs_export_client.py
# or
AWS_PROFILE={aws_profile} HIREDSCORE_CELL={cell} .venv/bin/python agent_tools/agent_squid_client.py
```

3. The script returns immediately with a Celery `AsyncResult` — the actual work is async
4. **Monitor** the worker terminal output for processing progress and errors

---

## Other Export Methods

The hs_export client also supports:

- **`export_entities_by_type(params)`** — Export all entities of a type (`ExportEntitiesByTypeParams`)
- **`export_entities_by_date_range(params)`** — Export entities within a date range (`ExportEntitiesByDateRangeParams`)
- **`export_delayed_entities(params)`** — Re-export entities that previously failed (`ExportDelayedEntitiesParams`)

---

## Derived Squid Entity Types

Beyond the standard entity types, squid also handles derived types processed from req raw data:

- `ats_users_from_req_association` — Creates/updates `ats_users` from req recruiter roles
- `source_system_user_from_req_association` — Creates/updates `source_system_user` entries on reqs

---

## Verifying Results

After the task chain completes, verify in MongoDB:

- **Raw data**: `{entity_type}_raw_entity` collection (e.g. `req_raw_entity`)
- **Processed data**: `{entity_type}` collection (e.g. `req`, `application`)
- **Processing logs**: `{entity_type}_processing_log` collection

Use the MCP database tools (`get_raw_entity_from_db`, `get_adapted_entity_from_db`) or query MongoDB directly.
