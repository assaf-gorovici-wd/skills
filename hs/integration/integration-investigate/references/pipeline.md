# Integration pipeline — `hs_export → squid → hs_workflows`

Source of truth: `integration/.cursor/rules/integration-architecture.mdc` in the **integration** repo.

## 1. Three-stage chain

| # | Worker | Input | Output | Notes |
|---|--------|-------|--------|-------|
| 1 | **hs_export_worker** | Export task from queue | Raw entity into `{entity_type}_raw_entity` collection (e.g. `req_raw_entity`, `application_raw_entity`) | Calls source system API (Workday SOAP/REST, RaaS, WQL). **Validates + transforms**, then **dispatches squid task**. |
| 2 | **squid_worker** (legacy import name **`ats_data_retrieval_client`**) | Task from hs_export OR manual dispatch | Adapted entity (in-memory only — **not persisted by squid**) sent to hs_workflows | Reads from `{entity_type}_raw_entity`, parses / normalizes / enriches. **Dispatches hs_workflows task**. |
| 3 | **hs_workflows_worker** | Task from squid | Persisted entity in `{entity_type}` collection (e.g. `req`, `application`); update in `{entity_type}_processing_log` | Runs business workflows (`new_application`, `update_req`, …). **End of chain.** |

The Celery `AsyncResult` returned by the export client only tracks the **stage 1** task. Stages 2 and 3 must be observed via worker logs / Mongo / metrics.

## 2. MongoDB collections quick map

**Raw DB** (source data):
- `application_raw_entity`, `req_raw_entity`, `candidate_raw_entity`, `employee_raw_entity`
- Supporting (enrichment only): `location_raw_entity`, `department_raw_entity`, `cost_center_raw_entity`, `organization_raw_entity`
- Each row has `raw_data` (original payload), `entity_type`, `external_id`, `source_system` (lowercase: `workday`, `vndly`, `successfactors`, …).

**Applicative DB** (processed data):
- `application`, `req`, `crm_candidate`, `employee`, `ats_users`
- Audit trail: `application_processing_log`, `req_processing_log` — keyed by entity `_id` (not `external_id`); object whose keys are audit timestamps.

**Shared DB**:
- `users` (HiredScore users; auto-created from `ats_users` for some flows), `account_settings`, `audit_logs`, `system_configurations`.

## 3. Where each stage shows up in symptoms

| Symptom | Most likely stage | Where to look |
|---------|-------------------|---------------|
| Entity missing in `{entity_type}_raw_entity` | **Stage 1** failed or never received it | hs_export logs; export task queue depth; Workday RaaS/WQL/SOAP for that account; date-range coverage |
| Raw exists, processed entity missing in `{entity_type}` | **Stage 2 → 3** failed | squid logs (parse/enrich errors); hs_workflows logs; processing log gap |
| Processed entity exists but stale | Stage 1 didn't pick the **change**; or workflow didn't update | Check trigger field (HCM list); check date-range pulls; squid readapt may be needed |
| Entity stuck "pending" / partially processed | Squid → hs_workflows hand-off broken | hs_workflows_worker terminal logs; processing_log audit entries |

## 4. Queue naming

Stage 1 task queue format:

```
{account_id}_{integration_type}_{integration_name}_{queue_export_type}_hs_export_worker
```

Use this when grepping logs / dashboards for a specific account's queue depth or backlog.

## 5. Adaptation config resolution (squid)

Squid reads adaptation YAML from `HSAccountSettings/adaptation_config/`, resolved by **`HIREDSCORE_ENVIRONMENT`** (NOT `HIREDSCORE_INTEGRATION_ENVIRONMENT`):

```
adaptation_config/all_environments/<integration_type>/<integration_name>/config.yml   (base)
adaptation_config/<environment>/<integration_type>/<integration_name>/config.yml      (env override)
adaptation_config/<environment>/<integration_type>/<integration_name>/<account_id>/config.yml   (account override)
```

If a delay correlates with an adaptation change, check whether the override exists for the **right environment** path.

## 6. Workday SOAP quirk (single-element groups)

Workday SOAP returns `_Group` / `_group` fields as **list** for >1 member and a **flat dict** for exactly one — handled in adapters via `single_entity_as_dict: true`. When investigating missing user/recruiter creation or empty adaptation output, inspect `req_raw_entity.raw_data` for that shape.

## 7. Local worker run (for reproduction)

Use the **`integration-activate-workers`** skill. The three workers must run in separate terminals (`hs_export_worker.py`, `squid_worker.py`, `hs_workflows_worker.py`), adjust env vars according to the context:

- `AWS_PROFILE=production`
- `HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True` (required for `_sm` secrets)
- `HIREDSCORE_INTEGRATION_ENVIRONMENT=production`, `HIREDSCORE_ENVIRONMENT=local`, `HIREDSCORE_CELL=0001`

Reproduction is for narrow / single-entity cases — do not use to debug production-wide queue lag.
