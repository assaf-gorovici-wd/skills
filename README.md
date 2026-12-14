# Personal & shared agent skills

Skill folders for **Claude Code** and **Cursor**. Edit here (git), then install with a **team profile**.

## Quick start (coworkers)

### 1. Get the repo

**First time** — clone once:

```bash
git clone https://github.com/assaf-gorovici-wd/skills.git
cd skills
```

**Already cloned** — update your local copy:

```bash
cd skills
git pull
```

### 2. Run setup (first time only)

Skip this if you already ran `./setup.sh`. Only re-run to refresh links or re-check secrets.

```bash
chmod +x setup.sh
./setup.sh --profile olivia
```

That creates symlinks **and** prepares machine secrets (see below):

| Tool | Path |
|------|------|
| Claude Code | `~/.claude/skills/<name>` → this repo |
| Cursor | `~/.cursor/skills/private/<name>` → this repo |

```bash
./setup.sh --profile olivia --dry-run   # preview links only
./setup.sh --check-secrets --profile olivia
```

Then restart Claude Code or open a new Cursor agent chat.

## Secrets (works in every cloned repo)

Do **not** put tokens in this git repo. Use a machine-wide file:

```bash
~/.config/paradox-skills/secrets.env
```

`./setup.sh --profile …` creates it from `secrets.env.example` if missing, then checks required vars for that profile (`profiles/<name>.secrets`).

1. Edit `~/.config/paradox-skills/secrets.env` and set real values (Atlassian API token: https://id.atlassian.com/manage-profile/security/api-tokens).
2. Source it from `~/.zshrc`:

```bash
source ~/.config/paradox-skills/secrets.env
```

3. Verify:

```bash
./setup.sh --check-secrets --profile olivia
```

| Variable | Used by |
|----------|---------|
| `ATLASSIAN_EMAIL` | `confluence-md-sync` (Paradox Confluence REST) |
| `ATLASSIAN_API_TOKEN` | same |

**Still project-local** (gen-ai repo, not the skills secrets file):

| File | Used by |
|------|---------|
| `app/.env.scripts` | `langfuse-download`, `prompt-optimization`, `label-contradiction`, … |
| `environment_tests/.env` | `env-tests` |

## MCP prerequisites (Cursor + Claude Code)

Skills install without MCP, but Olivia workflows need these servers in **each** agent app. Cursor and Claude Code do **not** share MCP config — enable the same servers in both.

| MCP server | Required? | Used by |
|------------|-----------|---------|
| `jira-ghe-paradox` | **Yes** (Olivia profile) | `olivia-ticket-sql-v3`, `olivia-support-investigate-v2` (pull / search tickets) |
| `datadog` | Recommended | Future Olivia skills (logs / metrics / monitors); enable now so new skills work without another setup pass |
| `conduit` | Recommended | Workday Conduit MCP (internal); enable for Conduit-backed tools / future skills |

| App | Config file | Where to paste |
|-----|-------------|----------------|
| **Cursor** | `~/.cursor/mcp.json` | Top-level `"mcpServers"` (Cursor → Settings → MCP) |
| **Claude Code** | `~/.claude.json` | Top-level `"mcpServers"`, **or** per-project under `projects."<path>".mcpServers` |

Prefer `${env:…}` so keys are not stored in the JSON. `npx` must be on `PATH` (or point `command` at your Node `npx` binary). Restart the Cursor agent chat / Claude Code session after saving.

### Cursor (`~/.cursor/mcp.json`)

```json
"jira-ghe-paradox": {
  "command": "npx",
  "args": ["-y", "@astra/jira-ghe-mcp"],
  "timeout": 120000,
  "env": {
    "JIRA_EMAIL": "you@workday.com",
    "JIRA_TOKEN": "${env:ATLASSIAN_API_TOKEN}",
    "JIRA_API_PATH": "https://paradoxai.atlassian.net/rest/api/2/",
    "GHE_API_PATH": "https://api.github.com/"
  }
},
"datadog": {
  "command": "npx",
  "args": ["-s", "-y", "@workday-mcp/workday-datadog-mcp@latest"],
  "timeout": 60,
  "env": {
    "DATADOG_API_KEY": "${env:DATADOG_API_KEY}",
    "DATADOG_APP_KEY": "${env:DATADOG_APP_KEY}",
    "DATADOG_SITE": "app.datadoghq.com",
    "npm_config_registry": "https://artifactory.workday.com/artifactory/api/npm/npm-sandbox/"
  }
},
"conduit": {
  "url": "https://conduit.workdayinternal.com/mcp",
  "headers": {}
}
```

### Claude Code (`~/.claude.json`)

Same servers; Claude expects an explicit `"type"`. Merge under top-level `"mcpServers"` (global) or a project’s `"mcpServers"`.

```json
"jira-ghe-paradox": {
  "type": "stdio",
  "command": "npx",
  "args": ["-y", "@astra/jira-ghe-mcp"],
  "timeout": 120000,
  "env": {
    "JIRA_EMAIL": "you@workday.com",
    "JIRA_TOKEN": "${env:ATLASSIAN_API_TOKEN}",
    "JIRA_API_PATH": "https://paradoxai.atlassian.net/rest/api/2/",
    "GHE_API_PATH": "https://api.github.com/"
  }
},
"datadog": {
  "type": "stdio",
  "command": "npx",
  "args": ["-s", "-y", "@workday-mcp/workday-datadog-mcp@latest"],
  "timeout": 60,
  "env": {
    "DATADOG_API_KEY": "${env:DATADOG_API_KEY}",
    "DATADOG_APP_KEY": "${env:DATADOG_APP_KEY}",
    "DATADOG_SITE": "app.datadoghq.com",
    "npm_config_registry": "https://artifactory.workday.com/artifactory/api/npm/npm-sandbox/"
  }
},
"conduit": {
  "type": "http",
  "url": "https://conduit.workdayinternal.com/mcp"
}
```

| Var | Where to set | Notes |
|-----|----------------|-------|
| `ATLASSIAN_API_TOKEN` / `JIRA_TOKEN` | `secrets.env` or shell env | Same Atlassian API token as Confluence REST; create at https://id.atlassian.com/manage-profile/security/api-tokens |
| `DATADOG_API_KEY` / `DATADOG_APP_KEY` | shell env (not this git repo) | Org Datadog keys; site is usually `app.datadoghq.com` |
| Workday npm registry | as above | Needed to pull `@workday-mcp/workday-datadog-mcp` and often `@astra/jira-ghe-mcp` |
| Conduit | VPN / Workday network | Remote HTTP MCP; no keys in this snippet — auth is via your Workday session / org access to `conduit.workdayinternal.com` |

Do **not** commit real keys. Skills that publish via Confluence REST still read `ATLASSIAN_*` from `secrets.env`; MCP reads its own `env` block.

## Profile `olivia` (what gets linked)

| Skill | Why |
|-------|-----|
| `code-review` | Diff/PR review |
| `grill-me` / `grill-with-docs` / `grilling` | Design interview |
| `task-planner` | Jira breakdown |
| `confluence-md-sync` | Local Confluence edit/publish |
| `find-skills` | Discover installable skills |
| `olivia-support-investigate-v2` | Current investigate skill |
| `olivia-ticket-sql-v3` | Current ticket SQL skill |

## Layout

- **`profiles/olivia.txt`** — skills installed by `./setup.sh --profile olivia`
- **Top-level folders** — personal / gen-ai / Olivia skills
- **`hs/`** — HiredScore `hs-ai-knowledge` snapshot (scopes + `skills.json`)

## Notes

- Cloning alone is not enough; agents only load from the Claude/Cursor paths above.
- `setup.sh` will not overwrite a real directory at the target path; it only replaces symlinks.
- Many skills expect project tools (Jira MCP, Langfuse, gen-ai paths). The skill text installs everywhere; the workflow needs that environment.
