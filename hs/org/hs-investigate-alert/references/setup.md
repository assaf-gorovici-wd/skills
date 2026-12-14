# Setup (required — stop if any step fails)

## 1. Verify MCP connections

For each MCP below, run the specified test call. Do not assume an MCP works because it is listed as enabled — only a successful response confirms it is reachable.

| MCP server | Required | Test call to run |
|------------|----------|-----------------|
| slack | Yes | List channels — call `list_channels` with a small limit (e.g. `limit: 5`). A non-empty result confirms the connection. |
| groundcover | Yes | List workloads — call `list_workloads` with `backend_id` set to the current `MCP_GROUNDCOVER_BACKEND_ID` and a reasonable `limit`. A non-empty result confirms the connection. |
| jira | Optional | Search issues — call `search_issues` with a simple JQL like `project IS NOT EMPTY ORDER BY created DESC` and `limit: 1`. A result (even empty) confirms the connection. Only needed if a Jira link was provided. |
| sentry | Optional | List projects — call `list_projects` or equivalent. Any valid response confirms it. |

Report the result of each test call — "connected" or "failed / not responding" — before continuing.

If any **required** MCP fails, tell them to go to the AI Hub to enable it and to configure it (`cd ~/hiredscore/git/hs-ai-knowledge && make browse`), or to turn it off and on on the MCP settings if it's available.

Stop here if a required MCP cannot be confirmed (unless the user explicitly wants to continue without it — in that case, make clear what the investigation will not be able to cover).

If **Sentry MCP** is unavailable, the investigation will rely on Groundcover data alone.

## 2. Check Groundcover region

Read the environment variable `MCP_GROUNDCOVER_BACKEND_ID`. This determines which region/cell the default Groundcover MCP queries:

| Value | Environment |
|-------|-------------|
| `dev-us-west-2` | Dev US West |
| `preprod-eu-central-1` | Preprod EU |
| `preprod-us-east-1` | Preprod US |
| `prod-eu-central-1` | Prod EU |
| `prod-us-east-1` | Prod US |

Report the current value to the user.

### Switching Groundcover to a different region

Use the **`hs-switch-groundcover-backend`** skill (`~/.cursor/skills/hs-switch-groundcover-backend/SKILL.md`) to switch the active Groundcover backend. Do not attempt any other method.
