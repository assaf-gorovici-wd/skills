---
name: execute-tenant-mapping-dynamodb-updater
description: >-
  Triggers the tenant-mapping-ddb-updater Argo workflow with built-in environment parameters (execute_mode and
  dplane_account_id). Use when the user asks to run tenant mapping DDB updater, execute the tenant-mapping-ddb-updater
  WorkflowTemplate, or run wf-tenant-mapping-ddb-updater in dev, preprod, or production.
---

# Execute Tenant Mapping DynamoDB Updater

Trigger **`tenant-mapping-ddb-updater`** in namespace **`wf-tenant-mapping-ddb-updater`** with built-in parameters (no repo file reads required).

**Prerequisite:** Read [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md) first for MCP setup, server routing, Slack requirements, and general execution flow. This skill covers only the **workflow-specific** details.

---

## Fixed Defaults

| Field | Value |
|-------|-------|
| `event_type` | `argo_workflow` |
| `name` | `tenant-mapping-ddb-updater` |
| `namespace` | `wf-tenant-mapping-ddb-updater` |
| `cell` | Omit unless the user explicitly asks to set a cell |

---

## Workflow Parameters

Parameters are **hardcoded per environment** — no user input needed:

| Environment | `parameters` |
|-------------|--------------|
| `dev` | `{"execute_mode":"execute","dplane_account_id":"703671905811"}` |
| `preprod` | `{"execute_mode":"execute","dplane_account_id":"273354670651"}` |
| `production` | `{"execute_mode":"execute","dplane_account_id":"992382387429"}` |

These values match workflow overlays and are embedded so the skill works without reading repo files.

---

## What to Collect from the User

1. **Environment:** `dev`, `preprod`, or `production`
2. **Region:** AWS region for explicit routing (e.g. `us-east-1`, `us-west-2`)
3. **Slack notification:** `slack_user_email` or `slack_channel` (see general skill)

Use **AskQuestion** when possible for environment and region selection.

---

## Execution Flow

1. Follow the **general execution workflow** in [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md).
2. Select `parameters` from the mapping above based on environment.
3. Trigger with `cell_event_router_trigger_event`:
   - `environment`, `region`, `event_type`, `name`, `namespace` as in **Fixed Defaults**
   - `parameters` from the mapping
   - `slack_user_email` or `slack_channel`
   - **Omit `cell`** by default
4. Return summary: MCP server, environment, region, effective parameters, trace ID.

---

## Guardrails

- Keep **`cell`** empty unless the user explicitly requests a specific cell.
- See [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md) for routing guardrails (no `region` + `hs_tenant_id`, RBAC, Slack validation, fire-and-forget).

---

## Related

- **General MCP and routing:** [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md)
- **What this workflow does:** [`dynamodb-4-proxy-runbook`](../dynamodb-4-proxy-runbook/SKILL.md) §2.1 — Git → DynamoDB sync, CronWorkflow, dry run vs execute
