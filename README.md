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

Cursor MCP (e.g. `jira-ghe-paradox`) keeps its own `JIRA_EMAIL` / `JIRA_TOKEN` in `~/.cursor/mcp.json`. You can reuse the same Atlassian token value there; the skill reads `ATLASSIAN_*` from the secrets file / env.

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
