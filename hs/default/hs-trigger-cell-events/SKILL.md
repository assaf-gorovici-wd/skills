---
name: hs-trigger-cell-events
description: >-
  Trigger Argo workflows or Jenkins jobs via Capybara Cell Event Router MCP. Covers MCP setup (token generation,
  server config), environment routing (dev vs preprod/production), cell vs cplane targeting, legacy cell 0000
  auto-rewrite, and Slack notification requirements. Use when triggering workflows, Jenkins jobs, or any cell event
  via Capybara MCP, or when setting up Capybara MCP access.
---

# Capybara Cell Event Router (MCP)

Trigger **Argo workflows** or **Jenkins jobs** across HiredScore environments using the **Capybara MCP** tools. This skill covers MCP setup, routing rules, and execution flow — workflow-specific parameters are documented in dedicated skills (e.g. [`trigger-infra-resources-refresher`](../trigger-infra-resources-refresher/SKILL.md)).

## MCP Setup

Capybara exposes an **HTTP-based MCP server**. Users generate a short-lived token from the UI and add the server to their Cursor or Claude config.

### Two environments, two servers

| Tier | Environments | Developer Settings URL |
|------|--------------|------------------------|
| **Prod** | `preprod`, `production` | https://capybara.us-east-1.production.cplane.omcomcom.com/settings/developer |
| **Dev** | `dev` | https://capybara.us-west-2.dev.cplane.omcomcom.com/settings/developer |

Each tier is a **separate UI** with its own token and MCP endpoint. If you need to trigger both `dev` and `preprod`/`production`, add **two** MCP server entries.

### Generating an API token

1. Open the **Developer Settings** page for the target tier (links above).
2. Select **token expiry** (e.g. 7 days).
3. Click **Generate Agent Token**.
4. **Copy the token immediately** — it is shown only once. Treat it like a password.

### Adding the MCP server to Cursor / Claude

On the same page, after generating the token, copy the **Cursor** or **Claude Code** JSON snippet. It looks like:

```json
{
  "mcpServers": {
    "capybara": {
      "type": "http",
      "url": "https://capybara-be-central.<region>.<env>.cplane.omcomcom.com/v1/mcp/",
      "headers": {
        "Authorization": "Bearer <YOUR_TOKEN>"
      }
    }
  }
}
```

- **Cursor:** Merge into **`.cursor/mcp.json`**.
- **Claude Code:** Merge into **`.claude/claude_code_config.json`** (or the path shown in the UI).

Replace the placeholder token with the real value. Use distinct server names if adding both tiers (e.g. `capybara` for prod, `capybara-dev` for dev).

### Token rotation

Tokens expire after the selected period. Generate a new token from the same UI and update your config. If a token is compromised, generate a replacement immediately.

---

## MCP Server Routing

When calling MCP tools, pick the server that matches the **target environment**:

| Environment | MCP server (suggested name) |
|-------------|-----------------------------|
| `dev` | `capybara-dev` (or `user-capybara-dev`) |
| `preprod`, `production` | `capybara` (or `user-capybara`) |

Tool names are **identical** across both servers (e.g. `cells_metadata_list_environments`, `cell_event_router_trigger_event`).

---

## Key MCP Tools

| Tool | Purpose |
|------|---------|
| `cells_metadata_list_environments` | List environments, regions, and active cells. Use to validate topology before triggering. |
| `cell_event_router_trigger_event` | Dispatch an Argo workflow or Jenkins job to the cell event router pipeline. |
| `account_lookup_lookup_account` | Resolve `hs_tenant_id` to cell and region (for account-based routing). |
| `cell_event_router_get_my_permissions` | Check RBAC roles and allowed event patterns for the current user. |

Read the **tool schema** from the MCP server before calling — parameter names and shapes are authoritative there.

---

## Routing Rules

### Explicit routing (recommended)

Provide **`environment`** + **`region`** (and optionally **`cell`**):

| Field | Required | Description |
|-------|----------|-------------|
| `environment` | Yes | `dev`, `preprod`, or `production` |
| `region` | Yes | AWS region (e.g. `us-east-1`, `eu-central-1`, `us-west-2`) |
| `cell` | No | Cell ID (e.g. `0004`). **Omit** for cplane-level triggers. |

### Account-based routing

Provide **`environment`** + **`hs_tenant_id`** — the system resolves region and cell automatically.

**Constraint:** Do **not** provide both `region` and `hs_tenant_id` on the same call — they are mutually exclusive.

### Cell vs cplane

- **Cell-level:** Pass `cell` (e.g. `"0004"`). Use when the workflow targets a specific cell cluster.
- **Cplane-level:** **Omit** `cell`. Use for control-plane actions or when the workflow runs in the hub cluster.
- **All cells:** Query topology with `cells_metadata_list_environments`, then trigger **once per cell** with explicit `cell` and matching `region`.

### Legacy (cell 0000)

- **Explicit routing with `cell="0000"`:** Auto-rewrites to `environment="legacy"` and derives `legacy_env`.
- **Account routing resolving to `cell_id="0000"`:** Same auto-rewrite.
- **`environment="production_qa"`:** Direct legacy mapping. **`hs_tenant_id` is not supported** for `production_qa`.

You do not need to handle the rewrite manually — the router does it transparently.

---

## Slack Notifications (required)

Events are **fire-and-forget**. Users receive **no feedback** unless Slack notifications are configured.

**Always collect** at least one of:

| Field | Description |
|-------|-------------|
| `slack_user_email` | Workday email for Slack DM (e.g. `someone@workday.com`). Preferred. |
| `slack_channel` | Slack channel name (e.g. `#my-channel`). Use if the user prefers channel over DM. |

Include **exactly one** on each trigger call. If the user explicitly declines notifications, proceed without — but warn that they won't see success/failure.

---

## Execution Workflow

1. **Pick MCP server** from environment (dev → `capybara-dev`; preprod/production → `capybara`).
2. **Validate topology** with `cells_metadata_list_environments`:
   - `environment` = target env
   - `active_only`: `true`
   - Optionally filter by `region`
   - If the call fails or returns no cells, stop and report the error.
3. **Resolve targets:**
   - Single cell: use user-provided `cell`.
   - Multiple cells: list from metadata; trigger once per `(cell, region)`.
   - Cplane: omit `cell`.
4. **Build parameters** per the workflow's schema (see workflow-specific skills).
5. **Trigger** with `cell_event_router_trigger_event`:
   - `event_type`: `argo_workflow` or `jenkins_job`
   - `name`: workflow template or Jenkins job name
   - `namespace`: Kubernetes namespace (required for Argo; may be empty for Jenkins)
   - `environment`, `region`, `cell` (if applicable)
   - `parameters`: workflow-specific JSON object
   - `slack_user_email` or `slack_channel`
6. **Return** a compact summary: MCP server, environment, region(s), cell(s), trace ID / response.

---

## Guardrails

- **Never** send both `region` and `hs_tenant_id` on the same trigger.
- **Never** claim the downstream job succeeded without verifying logs/traces — the router only confirms event acceptance.
- If RBAC denies the trigger, say so clearly; the user needs a role update or must use the Capybara UI.
- Validate `slack_user_email` contains `@workday.com`; if invalid, ask for correction.

---

## Argo Workflow vs Jenkins Job

| Field | Argo Workflow | Jenkins Job |
|-------|---------------|-------------|
| `event_type` | `argo_workflow` | `jenkins_job` |
| `name` | WorkflowTemplate name (e.g. `infra-resources-refresher-workflows`) | Jenkins job path |
| `namespace` | Required (e.g. `wf-infra-resources-refresher`) | Typically empty or unused |
| `parameters` | Workflow-specific JSON | Job-specific JSON |

---

## Related Skills

- [`trigger-infra-resources-refresher`](../trigger-infra-resources-refresher/SKILL.md) — Argo CD Application hard refresh / ExternalSecret force-sync
- [`execute-tenant-mapping-dynamodb-updater`](../execute-tenant-mapping-dynamodb-updater/SKILL.md) — Tenant mapping DynamoDB sync workflow

---

## References

- **Capybara UI (prod):** https://capybara.us-east-1.production.cplane.omcomcom.com
- **Capybara UI (dev):** https://capybara.us-west-2.dev.cplane.omcomcom.com
- **Cell Event Router infra:** terragrunt repo `.cursor/skills/cell-event-router/`
- **Producer code:** capybara-be repo `app/features/cell_event_router/`
