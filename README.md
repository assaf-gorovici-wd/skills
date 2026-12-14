# Personal & shared agent skills

Skill folders for **Claude Code** and **Cursor**. Edit here (git), then install with a **team profile**.

## Quick start (coworkers)

```bash
git clone https://github.com/assaf-gorovici-wd/skills.git
cd skills
chmod +x setup.sh
./setup.sh --list-profiles          # see what each team gets
./setup.sh --profile olivia         # recommended (or: gen-ai | all)
```

That creates symlinks **and** prepares machine secrets (see below):

| Tool | Path |
|------|------|
| Claude Code | `~/.claude/skills/<name>` → this repo |
| Cursor | `~/.cursor/skills/private/<name>` → this repo |

```bash
./setup.sh --profile olivia --dry-run   # preview links only
./setup.sh --profile all                # every top-level skill
./setup.sh --profile all --with-hs      # top-level + full hs/ snapshot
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
./setup.sh --check-secrets --profile olivia   # recommended (or: gen-ai / all)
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

## Profiles (what goes where)

Verified against the gen-ai skills catalog HTML and this repo’s folders.

### `gen-ai` — Paradox Gen-AI / `gen-ai` repo workflows

| Skill | Why |
|-------|-----|
| `create-labeling-ticket` | Labeling Jira tickets |
| `dvc-datasets` | DVC dataset add/push |
| `label-contradiction` | Dataset label audit |
| `langfuse-download` | Download Langfuse traces |
| `refine-sample` | Single-sample refine pipeline |
| `env-tests` | Live env smoke tests |
| `prompt-eval-runs` | Prompt eval archiving |
| `prompt-optimization` | Prompt optimizer pipeline |
| `confluence-md-sync` | Local Confluence edit/publish |
| `find-skills` | Discover installable skills |
| `code-review` | Diff/PR review |
| `grill-me` / `grill-with-docs` / `grilling` | Design interview |
| `task-planner` | Jira breakdown + design review |

### `olivia` — Olivia support / SQL ticket investigation

| Skill | Why |
|-------|-----|
| `code-review` | Diff/PR review |
| `grill-me` / `grill-with-docs` / `grilling` | Design interview |
| `task-planner` | Jira breakdown |
| `confluence-md-sync` | Local Confluence edit/publish |
| `find-skills` | Discover installable skills |
| `olivia-support-investigate-v2` | Current investigate skill |
| `olivia-ticket-sql-v3` | Current ticket SQL skill |

### `all` — every top-level skill

Auto-discovers every top-level `./<skill>/SKILL.md`.

Add **`--with-hs`** to also link the full HiredScore snapshot under `hs/<scope>/<skill>/` (works with any profile).

## Layout

- **`profiles/`** — team install lists (`gen-ai.txt`, `olivia.txt`, `all.txt`)
- **Top-level folders** — personal / gen-ai / Olivia skills
- **`hs/`** — HiredScore `hs-ai-knowledge` snapshot (scopes + `skills.json`)

## Adding a team profile

1. Create `profiles/<team>.txt` with one skill name per line (`#` comments allowed).
2. Use `hs/<scope>/<name>` for skills that only live under `hs/`.
3. Document the list in this README.
4. Coworkers run `./setup.sh --profile <team>`.

## Notes

- Cloning alone is not enough; agents only load from the Claude/Cursor paths above.
- `setup.sh` will not overwrite a real directory at the target path; it only replaces symlinks.
- Many skills expect project tools (Jira MCP, Langfuse, gen-ai paths). The skill text installs everywhere; the workflow needs that environment.
