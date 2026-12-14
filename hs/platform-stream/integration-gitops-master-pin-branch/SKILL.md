---
name: integration-gitops-master-pin-branch
description: >-
  Set up a two-branch test harness for changes to the integration repo (gitops_master branch).
  Creates a changes branch (pushed immediately even if empty) and a pin branch that overrides
  the targetRevision of a specific client's ArgoCD Application YAML in argocd/<cell>/ to point
  at the changes branch, then commits, pushes, and opens a PR on the pin branch targeting
  gitops_master. Use when testing a new integration_tag, chart config, or argocd/infra changes
  on a specific client or env before merging to gitops_master.
---

## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/ofir.reuven/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "integration-gitops-master-pin-branch" \
      --skill-path "/Users/ofir.reuven/.cursor/skills/integration-gitops-master-pin-branch/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`.

<!-- hs-cursor-telemetry:end -->

# Integration Gitops Master Pin Branch

Automates the two-branch testing pattern for changes to the `integration` repo.

## Background

The `integration` repo has two parallel long-lived branches:

- **`master`** — source code development branch.
- **`gitops_master`** — the deployment branch. The ArgoCD ApplicationSet
  (`argocd/application-set.yaml`) generates one "app-of-apps" per cluster, all reading
  `argocd/<cell>/` from `gitops_master`. Each per-client Application YAML in that directory
  points to `integration_chart/` with `targetRevision: gitops_master`.

The test pattern uses **two branches**, both cut from fresh `gitops_master`:

- **Branch 1 — changes branch**: contains the actual change (e.g., new `integration_tag` in
  `integration_chart/account_values/<env>/<client>.yaml`, or other chart/argocd/infra edits).
  Pushed immediately — even if empty — so ArgoCD can pick up future commits automatically.
- **Branch 2 — pin branch**: contains only a targeted change to the relevant
  `argocd/<cell>/<client>.yaml` (or `argocd/<cell>/bg/<client>.yaml`), switching
  `targetRevision` from `gitops_master` to Branch 1. When Branch 2 is merged to
  `gitops_master`, ArgoCD reads the updated Application YAML and starts deploying from Branch 1.

After validation, the pin branch change is reverted in `gitops_master` and Branch 1 is merged
normally.

## Repo path

Default: `~/hiredscore/git/integration`

Candidates in order:
1. `~/hiredscore/git/integration`
2. `~/workspace/integration`
3. `~/git/integration`

If none exist, ask the user for the absolute path.

---

## Step 1 — Collect inputs

Ask the user for the following (all in one question block if possible):

1. **Jira ticket ID** (e.g. `HSDEV-12345`) — used as branch prefix and commit prefix.
2. **Branch 1 slug** — a short kebab-case description of the change for the branch name
   (e.g. `bump-image-tag`, `fix-mapping`, `adjust-config`).
3. **Target scope**:
   - `(a) Specific client` — pin a named client (e.g. `test0002`, `cdpq`).
   - `(b) Entire env` — pin all clients in an env (e.g. `preprod-bg`, `dev`).
4. **Client name** (if scope is `a`) — the account/client slug as it appears in the argocd
   directory (e.g. `test0002`, `cdpq`).
5. **Environment / cell** — the env or cell to pin (e.g. `preprod-bg`, `preprod-0002`,
   `dev-0002`). Used to locate the argocd Application YAML file(s).
6. **Change type** (optional, inform Branch 1 content):
   - Image tag bump → ask for the `integration_tag` SHA (or leave blank to push empty).
   - Other chart/argocd/infra changes → push Branch 1 empty and let user add commits.

Derive branch names:
- `BRANCH_1 = <TICKET>-<slug>` (e.g. `HSDEV-12345-bump-image-tag`)
- `BRANCH_2 = <TICKET>-pin-<client-or-env>-to-test-branch`
  (e.g. `HSDEV-12345-pin-test0002-to-test-branch`)

---

## Step 2 — Create Branch 1 (changes branch)

```bash
cd <integration-root>
git checkout gitops_master
git pull origin gitops_master
git checkout -b <BRANCH_1>
```

### If change type is image tag bump AND the tag was provided

Add or update the `integration_tag` field at the **top** of the relevant account values file(s):

- For a specific client + env (e.g. `preprod-bg`):
  `integration_chart/account_values/<env>/<client>.yaml`
- For an entire env: all files under `integration_chart/account_values/<env>/`

The field should appear as the **first line** of the file:

```yaml
integration_tag: "<sha>"
```

If the file already has an `integration_tag` line, replace it using `StrReplace`.
If not, prepend it using `StrReplace` or `Write`.

Commit with:

```
[<TICKET>] chore: pin <client-or-env> integration_tag to <sha> for testing

Co-Authored-By: Cursor <cursor@cursor.sh>
```

### If the tag was NOT provided yet, or change type is other

Skip any file edits. Push Branch 1 as-is (identical to `gitops_master`). Tell the user:

> "Branch `<BRANCH_1>` is pushed. Push your changes to it — the pin is already pointing at it,
> so ArgoCD will pick them up automatically once the pin PR is merged."

### Push Branch 1

```bash
git push -u origin <BRANCH_1>
```

**Never wait for the user to provide changes before pushing.** Branch 1 must be pushed
immediately, even if it is identical to `gitops_master`.

Use the `hs-commit-changes` skill conventions for commit message format (Jira prefix, concise
summary, `Co-Authored-By: Cursor <cursor@cursor.sh>` trailer).

---

## Step 3 — Find the argocd Application YAML file(s) to pin

**For a specific client:**

Search `argocd/` for YAML files matching the client name:

```bash
find <integration-root>/argocd/ -name "<client>.yaml"
```

There may be multiple matches (e.g. `argocd/preprod-0002/test0002.yaml` and
`argocd/preprod-0002/bg/test0002.yaml`). The correct file(s) are determined by the env the
user specified:

- `preprod-bg` → look for the file under a `bg/` subdirectory of the relevant cell.
- `preprod` (non-bg) → look for the file directly under the cell directory (no `bg/`).
- If the user specified a cell name directly (e.g. `preprod-0002`), use that cell's directory.

Read the candidate files to confirm `targetRevision: gitops_master` is present before editing.

**For an entire env:**

All Application YAML files under the relevant cell directory (and `bg/` if applicable) need
their `targetRevision` updated. Enumerate them with `find` or `ls`.

---

## Step 4 — Create Branch 2 (pin branch)

**Cut from fresh `gitops_master`** (not from Branch 1):

```bash
git checkout gitops_master
git pull origin gitops_master
git checkout -b <BRANCH_2>
```

### Update targetRevision in the argocd Application YAML(s)

For each file identified in Step 3, replace:

```yaml
    targetRevision: gitops_master
```

with:

```yaml
    targetRevision: <BRANCH_1>
```

Use `StrReplace` to make this change surgically. Show the diff to the user but do **not**
block on their confirmation — proceed to commit immediately.

### Commit Branch 2

```
[<TICKET>] chore: pin <client-or-env> argocd targetRevision to <BRANCH_1> for testing

Co-Authored-By: Cursor <cursor@cursor.sh>
```

---

## Step 5 — Push Branch 2 and open a PR

Follow the `hs-submit-pr` PR creation flow for pushing and opening the PR:

1. Push:
   ```bash
   git push -u origin <BRANCH_2>
   ```
2. Create the PR using `gh pr create` (or the GHE MCP `createNewPullRequest` / `executeApi`
   tool if `gh` is unavailable):
   - **Title**: `<BRANCH_2>`
   - **Base branch**: `gitops_master`
   - **Body**:

   ```
   ## Summary

   - Test pin: routes `<client-or-env>` to branch `<BRANCH_1>` for `<TICKET>` validation.
   - All other clients/envs continue to track `gitops_master`.
   - **Revert this change after validation is complete.**

   Changes branch (pushed, not merged): `<BRANCH_1>`
   https://github.com/HiredScore/integration/tree/<BRANCH_1>

   ## Test plan

   - [ ] Merge this PR to `gitops_master`
   - [ ] ArgoCD picks up `<BRANCH_1>` for `<client-or-env>` within ~1 min
   - [ ] Target behaviour confirmed on `<client-or-env>`
   - [ ] Revert this PR / restore `targetRevision: gitops_master` after validation
   - [ ] Merge Branch 1 (`<BRANCH_1>`) to `gitops_master` normally
   ```

3. Report the PR URL to the user.

---

## Step 6 — Handoff

Tell the user:

> "Done. Here's what was set up:
>
> - **Branch 1** (changes): `<BRANCH_1>` — pushed to `gitops_master`-based branch, not merged.
>   Push your changes here; once the pin PR is merged, ArgoCD will deploy them automatically.
> - **Branch 2** (pin): `<BRANCH_2>` — PR opened at <PR_URL> targeting `gitops_master`.
>
> After the pin PR merges, ArgoCD will route `<client-or-env>` to `<BRANCH_1>` within ~1 min.
> After validation, revert the pin PR and merge `<BRANCH_1>` to `gitops_master`."

---

## Hard rules

- **Never** cut either branch from `master` — always use fresh `gitops_master`.
- **Never** cut Branch 2 from Branch 1. Both must start from `gitops_master`.
- **Never** merge Branch 1 as part of this skill — it is pushed only.
- **Never** block waiting for the user to apply changes — push Branch 1 immediately and let
  them add commits later.
- **Never** modify `argocd/application-set.yaml` as part of this skill — the pin is always
  done by changing `targetRevision` in the per-client Application YAML(s) in `argocd/<cell>/`.
- Only modify the `targetRevision` field for the **target client/env** — leave all other
  Application YAMLs untouched.
- Show the diff to the user (informational) but do not wait for confirmation before committing.
