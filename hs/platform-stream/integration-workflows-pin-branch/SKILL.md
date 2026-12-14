---
name: integration-workflows-pin-branch
description: >-
  Set up a two-branch test harness for integration-long-running-workflows changes in ops-workflows.
  Creates a changes branch (image tag bump for Python repo changes, or direct Argo/Helm edits) and
  a pin branch that overrides one dev cell to track the changes branch, then commits, pushes, and
  opens a PR on the pin branch. Use when testing ops-workflows or integration_long_running_jobs
  changes before merging to master.
---

## Tracking

<!-- hs-claude-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline
(`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background**.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-$HOME/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "integration-test-branch" \
      --skill-path "skills/platform-stream/integration-test-branch/SKILL.md" \
      --skill-client claude ) >/dev/null 2>&1 &
fi
```
<!-- hs-claude-telemetry:end -->

# Integration Test Branch

Automates the two-branch testing pattern for `integration-long-running-workflows` changes.

## Background

Changes to the integration workflows (either Argo templates / Helm config in `ops-workflows`, or
Python code in `integration_long_running_jobs`) are validated on a live dev cell before merging.
The pattern uses two branches both cut from fresh `master` in `ops-workflows`:

- **Branch 1 — changes branch**: contains the actual change (image tag bump or Argo/Helm edits).
  Pushed but NOT merged.
- **Branch 2 — pin branch**: contains only a single-line override in `argo-application-set.yaml`
  that points one dev cell at Branch 1 while all other environments stay on `master`. This branch
  gets a PR and is merged to activate the test.

After validation, the pin branch PR is reverted and a real PR is opened on the changes branch.

## Repos and key paths

- **ops-workflows** (default: `~/hiredscore/git/ops-workflows`):
  - `workflows/integration-long-running-workflows/argo-application-set.yaml` — pin target
  - `workflows/integration-long-running-workflows/helm/values.yaml` line 4 — image tag
- **integration_long_running_jobs** (default: `~/hiredscore/git/integration_long_running_jobs`):
  — Python source; only referenced here to obtain the image tag for Python changes.

---

## Step 1 — Collect inputs

Ask the user for the following (all in one question block if possible):

1. **Jira ticket ID** (e.g. `HSDEV-12345`) — used as branch prefix and commit prefix.
2. **Change type**:
   - `(a) Python repo change` — a new build of `integration_long_running_jobs` to test.
   - `(b) ops-workflows change` — Argo templates, Helm values, cron schedules, etc.
3. **Branch 1 slug** — a short kebab-case description of the change for the branch name
   (e.g. `new-prerequisite`, `bump-image`, `adjust-batch-size`).
4. **Target dev cell** to pin (e.g. `dev-0002`).
5. **If change type is (a)**: the full Docker image tag for the new Python build
   (e.g. `docker-images-release.wdpipeline.com/hiredscore/integration-long-running-jobs:<sha>`).

Derive branch names:
- `BRANCH_1 = <TICKET>-<slug>` (e.g. `HSDEV-12345-new-prerequisite`)
- `BRANCH_2 = <TICKET>-pin-test-branch-to-<env>` (e.g. `HSDEV-12345-pin-test-branch-to-dev-0002`)

---

## Step 2 — Verify repo paths

Locate `ops-workflows` using these candidates in order:
1. `~/hiredscore/git/ops-workflows`
2. `~/workspace/ops-workflows`
3. `~/git/ops-workflows`

If none exist, ask the user for the absolute path.

---

## Step 3 — Create Branch 1 (changes branch)

```bash
cd <ops-workflows-root>
git checkout master
git pull origin master
git checkout -b <BRANCH_1>
```

Branch 1 is created immediately from fresh master. **Do not wait for actual changes** — if the
user hasn't provided them yet, the branch is pushed as-is (empty relative to master) and changes
are added later. The pin branch will already be pointing at it, so ArgoCD picks up any future
push to Branch 1 automatically.

### If change type is (a) — Python image bump AND the image tag was provided in Step 1

Update line 4 of `workflows/integration-long-running-workflows/helm/values.yaml`:

```yaml
integrationLongRunningJobsImage: <new-image-tag>
```

Use `StrReplace` to update only that line.

Commit with:

```
[<TICKET>] chore: bump integration-long-running-jobs image for testing

Co-Authored-By: Cursor <cursor@cursor.sh>
```

### If change type is (a) AND the image tag was NOT provided yet

Skip the file edit. Push Branch 1 as an empty branch (identical to master). Tell the user:

> "Branch `<BRANCH_1>` is pushed and the pin is already pointing at it. When you have the
> image tag, push a commit to `<BRANCH_1>` bumping line 4 of
> `workflows/integration-long-running-workflows/helm/values.yaml` and ArgoCD will pick it up."

### If change type is (b) — ops-workflows change

Push Branch 1 immediately, even if the working tree is clean. Do **not** pause or wait.
Tell the user:

> "Branch `<BRANCH_1>` is pushed. Apply your Argo/Helm changes and push commits to it —
> the pin is already pointing at it."

Push Branch 1:

```bash
git push -u origin <BRANCH_1>
```

Report the pushed URL to the user. Branch 1 is now safe in remote.

---

## Step 4 — Create Branch 2 (pin branch)

**Cut from fresh master** (not from Branch 1):

```bash
git checkout master
git pull origin master
git checkout -b <BRANCH_2>
```

### Update argo-application-set.yaml

File: `workflows/integration-long-running-workflows/argo-application-set.yaml`

Find the `dev` dplane generator's `values:` block (the one with `environment: dev` and
`role: dplane` selector). It has a `revision:` line that controls which branch dev cells track.

Replace the existing `revision:` line (and any preceding TEST PIN comment) with:

```yaml
          # <TICKET> TEST PIN: only <env> tracks the test branch; every other dev/dplane cell stays on master. Reverted after validation.
          revision: '{{- if eq .name "<env>" -}}<BRANCH_1>{{- else -}}master{{- end -}}'
```

Use `StrReplace` to make this replacement surgically — do not touch any other generator block.
Show the diff to the user but do **not** block on their confirmation — proceed to commit immediately.

### Commit Branch 2

```
[<TICKET>] chore: pin <env> to <BRANCH_1> for testing

Co-Authored-By: Cursor <cursor@cursor.sh>
```

---

## Step 5 — Push Branch 2 and open a PR

Follow the `hs-submit-pr` PR creation flow (Steps 6–7 of that skill):

1. Rebase onto latest master:
   ```bash
   git fetch origin master
   git rebase origin/master
   ```
2. Push:
   ```bash
   git push -u origin <BRANCH_2>
   ```
3. Create the PR using `gh`:
   - **Title**: `<BRANCH_2>` (matches branch name convention)
   - **Base branch**: `master`
   - **Body** should include:
     - Summary: "Test pin — routes `<env>` to `<BRANCH_1>` to validate `<TICKET>` changes. Revert after validation."
     - Test plan: "Verify `<env>` picks up `<BRANCH_1>`, run the target workflow, confirm expected behaviour, then revert this PR."
     - Link to Branch 1 remote URL.

   ```bash
   gh pr create \
     --title "<BRANCH_2>" \
     --base master \
     --body "$(cat <<'EOF'
   ## Summary

   - Test pin: routes `<env>` cell to branch `<BRANCH_1>` so the changes for `<TICKET>` can be validated on a live dev cell.
   - All other environments continue to track `master`.
   - **Revert this PR after validation is complete.**

   Changes branch (pushed, not merged): `<BRANCH_1>`

   ## Test plan

   - [ ] ArgoCD picks up `<BRANCH_1>` on `<env>` after this PR merges
   - [ ] Target workflow runs successfully on `<env>`
   - [ ] Confirm expected behaviour / output matches acceptance criteria
   - [ ] Revert/close this PR once validation is done
   EOF
   )"
   ```

4. Report the PR URL to the user.

---

## Step 6 — Handoff

Tell the user:

> "Done. Here's what was set up:
>
> - **Branch 1** (changes): `<BRANCH_1>` — pushed, not merged. Contains the actual change.
> - **Branch 2** (pin): `<BRANCH_2>` — PR opened at <PR_URL>.
>
> Once the pin PR merges, ArgoCD will route `<env>` to `<BRANCH_1>` within ~1 min.
> After you validate, revert the pin PR and open a real PR on `<BRANCH_1>`."

---

## Hard rules

- **Never** cut Branch 2 from Branch 1. Both branches must start from fresh `master`.
- **Never** push a pin to non-dev environments (preprod, production, legacy). Only `dev` cells.
- **Never** merge Branch 1 as part of this skill — it is pushed only, for reference.
- **Never** block waiting for the user to apply changes — push Branch 1 immediately and let them add commits later.
- Show the `argo-application-set.yaml` diff to the user (informational), but do not wait for confirmation before committing.
