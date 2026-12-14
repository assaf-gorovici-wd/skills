---
name: trigger-infra-resources-refresher
description: >-
  Triggers the infra-resources-refresher Argo workflow (Argo CD Application hard refresh or ExternalSecret force-sync)
  via Capybara Cell Event Router, for one cell, listed cells, or all active cells in an environment. Use when the user
  asks to refresh an Argo CD app, hard refresh an Application, force-sync an ExternalSecret, run
  infra-resources-refresher, infra-resources-refresher-workflows, or wf-infra-resources-refresher in dev, preprod,
  or production.
---

# Trigger Infra Resources Refresher

Trigger **`infra-resources-refresher-workflows`** in namespace **`wf-infra-resources-refresher`** to annotate either an **Argo CD `Application`** (`argocd.argoproj.io/refresh=hard`) or an **`ExternalSecret`** (`force-sync` timestamp).

**Prerequisite:** Read [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md) first for MCP setup, server routing, Slack requirements, and general execution flow. This skill covers only the **workflow-specific** details.

---

## Fixed Defaults

| Field | Value |
|-------|-------|
| `event_type` | `argo_workflow` |
| `name` | `infra-resources-refresher-workflows` |
| `namespace` | `wf-infra-resources-refresher` |

---

## Workflow Parameters

The `parameters` object requires three fields:

| Parameter | Required | Values |
|-----------|----------|--------|
| `resource` | Yes | `argocd_app` or `eso_secret` |
| `resource_name` | Yes | Exact `metadata.name` of the Application or ExternalSecret |
| `target_namespace` | Yes | Namespace where the resource exists |

### Example: Argo CD Application

```json
{
  "resource": "argocd_app",
  "resource_name": "my-service-production-0004",
  "target_namespace": "argocd"
}
```

### Example: ExternalSecret

```json
{
  "resource": "eso_secret",
  "resource_name": "my-external-secret",
  "target_namespace": "my-app"
}
```

---

## Resource Type Details

### `argocd_app` — Argo CD Application hard refresh

- Sets annotation `argocd.argoproj.io/refresh=hard` on the Application CR.
- The Argo CD controller removes the annotation after refresh completes.
- **`target_namespace`:** Always **`argocd`** — the workflow annotates Applications in the `argocd` namespace regardless of where the workload deploys.

### `eso_secret` — ExternalSecret force-sync

- Sets annotation `force-sync=<timestamp>` on the ExternalSecret CR.
- External Secrets Operator immediately re-fetches the secret from the provider.
- **`target_namespace`:** The namespace where the **ExternalSecret** lives (not the generated `Secret`).
- **Important:** This targets **ExternalSecret** CRs, not native Kubernetes `Secret` objects. Ask for the ExternalSecret name and namespace explicitly.

---

## What to Collect from the User

1. **Environment:** `dev`, `preprod`, or `production`
2. **Resource type:** `argocd_app` or `eso_secret`
3. **Resource name:** Exact name of the Application or ExternalSecret
4. **Target namespace:**
   - For `argocd_app`: confirm **`argocd`**
   - For `eso_secret`: ask explicitly — do not assume
5. **Cell scope:**
   - **Single cell:** User names one cell (e.g. `0004`)
   - **Listed cells:** User names multiple cells
   - **All cells:** User says "all cells in preprod" or similar
   - **Cplane / no cell:** User wants a cplane Application or cluster-wide action
6. **Slack notification:** `slack_user_email` or `slack_channel` (see general skill)

---

## Translating "app X" / "secret Y"

- **Short names:** If the user gives a logical name, confirm the **exact** Kubernetes resource name before triggering.
- **Cell-scoped apps:** Application names often include the cell ID (e.g. `my-service-preprod-0004`). **Cplane** names look different (e.g. `my-service-cplane-preprod-us-east-1`).
- **Do not** use a cplane Application name when the user asked for **cell** targets, or vice versa.
- **Multi-cell:** If the user asks for "cells 3 and 4", trigger once per cell with the cell-specific Application name (e.g. `...-0003`, `...-0004`).

---

## Execution Flow

1. Follow the **general execution workflow** in [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md).
2. For each resolved `(cell, region)`:
   - Build `parameters` with `resource`, `resource_name`, `target_namespace`.
   - Adjust `resource_name` per cell if the naming convention includes the cell ID.
3. Trigger with `cell_event_router_trigger_event`.
4. Return summary: environment, region(s), cell(s), resource type, resource name(s), trace IDs.

---

## Guardrails

- **Cell scope mismatch:** Never use a cplane Application name when targeting cells, or vice versa.
- **ExternalSecret only:** Do not treat a native Kubernetes `Secret` as the target — ask for the **ExternalSecret** name.
- **Fire-and-forget:** Do not claim in-cluster refresh completed — confirm only that the router accepted the trigger.
- See [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md) for routing guardrails (no `region` + `hs_tenant_id`, RBAC, Slack validation).

---

## Related

- **General MCP and routing:** [`hs-trigger-cell-events`](../../default/hs-trigger-cell-events/SKILL.md)
- **Workflow source:** `ops-workflows` repo — `workflows/infra-resources-refresher/`
- **Cell Event Router troubleshooting:** terragrunt repo `.cursor/skills/cell-event-router/troubleshooting/SKILL.md`
