---
name: hs-ecg-v3-setup
description: Set up ECG (Employee Career Guide) V3 MS Teams bot configuration for a client — enables the ecg SKU and v3 bot_application config in HSAccountSettings and adds the orchestration-services values file in gitops, opening one PR per repo. Takes environment, cell, HiredScore account ID, and the client's Azure Tenant ID as input. Always re-derives the config checklist from the live Confluence ECG V3 Setup Guide rather than trusting a cached copy, since the process can change. Use when asked to create, set up, enable, or configure ECG v3 for a client, or to open the ECG v3 production/preprod PRs.
---

## Tracking

<!-- hs-claude-telemetry:start -->
As your **first** action when this skill is active, record usage with the **same** LangSmith pipeline as Cursor (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-${HSCODE:-$HOME/hiredscore/git}/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "hs-ecg-v3-setup" \
      --skill-path "$HOME/.claude/skills/hs-ecg-v3-setup/SKILL.md" \
      --skill-client claude ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`.
<!-- hs-claude-telemetry:end -->

# ECG V3 Setup

Configure MS Teams ECG V3 for a client across the two repos it touches — `HSAccountSettings` and `gitops` — and open one PR in each.

## Invocation format

```
Create ECG config for <environment>, <cell>, <hiredscore_account_id>, <azure_tenant_id>
```

Required inputs (ask for any that are missing — all at once, not one at a time):

| Input | Example | Used for |
|---|---|---|
| Environment | `production`, `preprod` | Both repos' folder structure |
| Cell | `0002` | Both repos' folder structure / config field |
| HiredScore account ID | `deutschebank` | The `{account_id}` folder name in both repos |
| Azure Tenant ID | `f18ecf29-68a6-4697-92fa-0ce29009c210` | **Not written to either repo** — see Step 5 |

Also ask for a **Jira ticket ID** (e.g. `HSDLV-47532`) if not given — every branch/commit in these repos is prefixed with one by convention. If the user has none, ask before defaulting to an unprefixed branch name.

## Step 0 — Re-derive the checklist from Confluence (do this every run)

The source of truth is **https://confluence.workday.com/pages/viewpage.action?pageId=4387724405** ("MS Teams Bot Setup (Store) - Support Guide" → "ECG V3 Setup Guide"). This process has changed before (V2 → V3 removed the Azure secrets from the repo config entirely) and can change again — never skip this step and rely solely on `references/ecg-v3-checklist-snapshot.md` below.

1. Try the **Confluence MCP** first: `user-confluence` (`get_page_content`) with `page_id: 4387724405`. If the page ID ever changes, use `user-confluence` (`search_confluence`) for "ECG V3 Setup Guide" to re-resolve it.
2. If the Confluence MCP is unavailable in this environment (not connected, auth error, timeout), **don't silently fall back to WebFetch** — offer to walk the user through configuring it (see "Configuring the Confluence MCP" below). It's the reliable path here and for every other Confluence-backed skill, so it's worth the one-time setup.
3. Only if the user declines setup (or it's genuinely not feasible right now): fall back to `WebFetch` on the URL. It will very likely hit a Workday SSO login wall (Confluence requires auth) — if so, try the `claude-in-chrome` skill to use the user's authenticated browser session.
4. If the user has already declined `claude-in-chrome` earlier in this session (or declines now), ask them to paste the relevant section(s) of the page instead. Do not re-suggest the extension after one decline.
5. Compare what you got against `references/ecg-v3-checklist-snapshot.md`. If anything differs (new/removed file, new/removed field, new manual step), **follow the live page** and flag the diff to the user — the snapshot is a fallback for when the page is truly unreachable and the user has no update to offer, not an authority.

### Configuring the Confluence MCP (if missing)

1. Add `MCP_CONFLUENCE_USERNAME` (Workday email) and `MCP_CONFLUENCE_TOKEN` (a Confluence personal access token from https://confluence.workday.com/plugins/personalaccesstokens/usertokens.action) to `~/.mcpzshrc` — copy the template from `dotfiles/zsh/.mcpzshrc` first if the file doesn't exist yet.
2. From the `hs-ai-knowledge` repo, run `python3 mcp/sync_mcp.py` directly (**not** `sync_mcp.sh`, which unconditionally forces `HS_MCP_SYNC_MERGE_ONLY_ON_MAJOR_CHANGE=1` and will re-gate the merge regardless of what you export beforehand) to merge the `confluence` server definition into `~/.claude.json` (and `~/.cursor/mcp.json` for Cursor).
3. Start a new Claude Code session — MCP servers load at session start, so an existing session won't pick up the change — and confirm the `user-confluence` tools (`get_page_content`, `search_confluence`) are now available.

See `mcp/README.md` in `hs-ai-knowledge` for the full MCP setup flow (env vars, Bunker, prerequisites).

## Step 1 — Confirm scope and get approval up front

Before touching any repo, summarize back to the user: the four inputs, the resolved Jira ticket ID, and the exact checklist you're about to execute (from Step 0). Ask one batched approval question covering: (a) proceeding with git changes across both repos, (b) committing/pushing, (c) opening both PRs — per this org's git workflow norms, never commit or push without explicit approval, and avoid asking for permission again mid-execution once approved.

## Step 2 — HSAccountSettings changes

Repo: `HSAccountSettings` (find the local clone next to this repo, e.g. `~/hiredscore/git/HSAccountSettings`).

Branch naming: `<TICKET>-<account_id>-ecg-v3-<environment>` (e.g. `HSDLV-47532-deutschebank-ecg-v3-production`). Check both local branches (`git branch -vv`) and `git ls-remote --heads origin` for an existing branch/PR for this ticket+account before creating a new one — TICs often pre-create the branch.

Files to change (confirm exact paths/keys against Step 0's live result — this is the last known-good shape):

1. `account_settings/{environment}/{account_id}/nucleus/bot_application.yml` → set `bot_version: v3`. Create the file (and `nucleus/` dir) if it doesn't exist.
2. `account_settings/all_environments/{account_id}/nucleus/bot_application.yml` → set `user_for_hs_services: <account_id>_ghost`. Create if missing.
3. `account_settings/{environment}/{account_id}/config.yml` → enable the ecg SKU.

   **If `skus:` is absent**, add the full block:
   ```yaml
   skus:
     ecg:
       active: true
   ```

   **If `skus:` already exists** (the client has other SKUs enabled), nest `ecg:` under the existing key — do **not** add a second top-level `skus:` block:
   ```yaml
   skus:
     talentino:   # existing — leave untouched
       active: true
     ecg:         # add only this
       active: true
   ```

   Duplicate top-level YAML keys parse silently: both `yaml.safe_load` and Ruby's `YAML.load` keep only the **last** `skus:` block, so the Step 4 YAML check will **not** catch this — the client's existing SKUs would be silently dropped from the PR.

   Do **not** remove or reorder existing keys. If a conflict arises during rebase because master already added content near the same anchor line, keep both sides (see Step 4).

Validate a reference client already on V3 for comparison (`git grep -l "bot_version: v3"` under `account_settings/*/*/nucleus/`, and check `colombia`'s files specifically — it's the example named in the Confluence guide) to confirm formatting/indentation before writing.

Do **not** add `app_id_sm`, `app_password_sm`, `app_tenant_id_sm`, or `secret_expiry` — V3 uses a shared bot deployment and doesn't need client Azure app credentials in this repo.

## Step 3 — gitops changes

Repo: `gitops` (e.g. `~/hiredscore/git/gitops`). This is a **different repo** from `integration_gitops`/`gitops_master` used by `hs-clone-demo-account-settings` — don't confuse them.

Branch naming: `<TICKET>-<account_id>-ecg-v3-orchestration`.

The env folder name is **not** simply `{environment}` — it's usually `{environment}-{cell}` (e.g. `production-0002`, `preprod-0003`), but exceptions exist (`production-de`, `production-qa`, plain `production`/`preprod` for legacy/default cells). **Don't construct it blindly**: run `git ls-tree -r origin/master --name-only orchestration-services/ | grep -v helm` to list real env folders, then find another client already on the target cell (`git grep -l "cell: '<cell>'" -- 'orchestration-services/*/*/values.yaml'`) to confirm the exact folder name and formatting convention.

File to create: `orchestration-services/{resolved_env_folder}/{account_id}/values.yaml`:

```yaml
global:
  hiredscore:
    cell: '{cell}'
    environment: {environment}

account: &account "{account_id}"

outreach:
  containers:
    outreach:
      env:
        ACCOUNT_ID: *account
        OTEL_RESOURCE_ATTRIBUTES: "service.namespace=orchestration-services-{account_id}-{resolved_env_folder}"
```

Do **not** add an `argo-application.yaml` — the Confluence guide explicitly says it's no longer required for this service.

## Step 4 — Git workflow (both repos)

Local `master` in these repos is often hundreds or thousands of commits behind `origin/master`, while a pre-existing feature branch for this ticket often has **zero unique commits** (just uncommitted work, if any). Use this fast-forward-safe sequence in each repo, adjusting for whichever state you find:

```bash
git fetch origin
git status --short                              # anything to preserve?
git stash push -u -m "<ticket> WIP" 2>/dev/null  # only if there are local changes
git checkout master && git merge --ff-only origin/master
git checkout <branch> 2>/dev/null || git checkout -b <branch> master
git merge --ff-only master                        # only if branch pre-existed and is a strict ancestor
git stash pop 2>/dev/null                          # only if you stashed
```

If `git merge --ff-only master` fails (branch has real unique commits, not just an old checkout point), stop and ask the user how they want to reconcile rather than force anything.

If `git stash pop` reports a conflict, it's almost always because master independently added content at the same anchor line (e.g. two different PRs both inserting right after `cell_id:` in the same `config.yml`). Resolve by **keeping both sides' content** — never drop the other side's already-merged change to make room for this one. Re-read the resolved file afterward and validate YAML (`ruby -ryaml -e "YAML.load_file('<path>')"` or `python3 -c "import yaml; yaml.safe_load(open('<path>'))"`, whichever is available) before committing.

Commit message: `<TICKET> <Account Name> - <what changed>` (e.g. `HSDLV-47532 Deutsche Bank - Enable ECG v3 for production`). Push with `git push -u origin <branch>`.

## Step 5 — Open both PRs

Open with `gh pr create` in each repo. Cross-reference each PR's body with the other's (once both exist, the HSAccountSettings PR body can note "companion PR: gitops#N" and vice versa — open HSAccountSettings first, then reference it from the gitops PR body; if you need to add the reverse link, `gh pr edit` the first one after the second is created).

Report both PR links back to the user directly (URLs returned by `gh pr create`) — don't just say "done," give the actual links.

## Step 6 — Manual follow-ups (cannot be automated — tell the user explicitly)

1. **Teamit**: the Azure Tenant ID and HiredScore Account ID are not stored in either repo for V3 — they must be entered into Teamit → General Bot Setup → MS Teams Bot Setup. There's no MCP/API tool for this; the user does it manually.
2. **Slack approval**: per the Confluence guide, the gitops PR needs approval posted to `#ecg-and-manager-moderated-enablements` before merge. No Slack MCP tool is available in this environment — remind the user to post the gitops PR link there themselves.
3. Once the client confirms they've installed the bot, verification happens in Teamit → MS Teams Bot Setup → Verify Setup (not something this skill automates).

## Related skills

- **ecg-troubleshooting** (talentino scope) — for diagnosing an *existing* ECG setup (installation errors, missing welcome messages, etc.), not for creating one. Hand off there once this skill's PRs are merged and the client reports an issue.
- **hs-clone-demo-account-settings** (org scope) — for cloning a client's *entire* account config to a new tenant (different gitops repo target: `integration_gitops`, not `gitops`). Don't use it for a single-SKU enablement like this.
