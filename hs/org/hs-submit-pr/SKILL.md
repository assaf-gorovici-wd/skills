---
name: hs-submit-pr
description: SDLC step 5 — organize commits, push, and open or update the PR with CI monitoring.
disable-model-invocation: true
---

# hs-submit-pr

Create or update the pull request for the current feature, with clean well-organized commits and CI monitoring. **Step 5** of the SDLC lifecycle.

> **Script paths** below (`scripts/*.py`) are relative to this skill's install dir (e.g. `~/.claude/skills/hs-submit-pr/scripts/` or `~/.cursor/skills/hs-submit-pr/scripts/`). Prefix with that absolute path when invoking from the target repo's cwd.

This skill detects whether a PR already exists for the current branch and acts accordingly:

- **Create mode**: organizes changes into commits, pushes, and creates a new PR.
- **Update mode**: squashes existing commits, reorganizes them cleanly, force-pushes, and updates the PR title/description if needed.

Run through the steps sequentially. Do NOT skip steps. If any step fails and cannot be resolved, stop and report.

## AUTOPILOT mode

When the parent is `hs-sdlc-autopilot` or the invoker sets **`AUTOPILOT=1`**:

- Commit/push permission is already granted by the parent when governing system, developer, and repository instructions permit those actions (same as this skill's normal override of per-commit asks).
- Run from the affected repository worktree. Read the canonical `SPEC_FILE` and central `COORDINATOR_STATE` supplied by the parent; Jira is only the read-only business-input link.
- Discover and run this repository's native test suite from its agent guidance, README, build files, and CI configuration. No test command is passed by the parent.
- Add a `## Coordinated delivery` PR-body section with the design, repository role, all affected PRs, and dependency/merge order. Use `pending` until peer PR URLs exist, then refresh every body before requesting Janus.
- Immediately after Step 7 returns the current PR URL, write it to `repositories.<this-repo>.pr_url` in `COORDINATOR_STATE`. Only then check whether peer repository URLs are still missing.
- **Step 9:** do **not** ask “Want me to trigger a Janus code review?”. After CI is green, automatically request reviewer `janus-review-agent-hirescore-wd` (if not already requested) and post `/janus review`. Report what was done; do not wait for confirmation.
- Hand off back to the parent for comment wait / `hs-handle-comments` / audit report.

Never squash, reset, push, or edit another repository while operating in the current worktree. After persisting this repository's URL, if a peer PR URL is still missing after Step 8, return `waiting for peer PRs` before Janus. Once all URLs exist, refresh the PR body and resume at Step 9 without repeating unchanged commit/CI work. A single-repository design proceeds directly because its own URL is already recorded.

Standalone `/hs-submit-pr` keeps the Step 9 confirmation prompt.

## When to Use

- User says `/hs-submit-pr` or "create a PR for this ticket"
- All tests pass, validation is complete (`hs-validate-impl` passed)
- Ready to submit the work for review

---

## Step 1 — Run tests

Read the repository's guidance and build/CI configuration, identify its canonical full test suite, and run it. If multiple commands exist, use the one CI treats as the full required gate. If no runnable suite can be identified, stop and report the missing repository prerequisite.

If tests fail:

- Analyze the failures and fix the code
- Re-run the repository's native full suite to verify the fix
- Repeat until all tests pass
- If you cannot fix a failure, stop and report it

## Step 2 — Verify tests follow testing rules

Identify all **new or modified** test files on this branch compared to the base branch (use `git diff --name-only origin/main...HEAD -- 'tests/'` or the appropriate base branch).

**Prerequisite:** Invoke the `unit-testing-guidelines` skill before reviewing or editing those test files. It is the canonical source of truth for test structure, parametrization, mocking, fixtures, comments, and exception coverage.

Apply `unit-testing-guidelines` to each new or modified test file. If violations are found:

1. Fix them
2. Re-run the repository's native full suite to confirm tests still pass
3. Repeat until all test files comply

## Step 3 — Load spec

1. Derive the ticket ID from the current branch (e.g. `hsdev-123-foo` → `HSDEV-123`). If the branch has no `HSDEV-` prefix, ask the user for the ticket number (AUTOPILOT treats that as a prerequisite error instead of asking).
2. Under AUTOPILOT, read `SPEC_FILE`. Otherwise fetch the ticket via the **jira-ghe MCP** (`getTicketDetails`).
3. Capture Acceptance Criteria and the ticket URL from the selected source.

If standalone Jira mode has no `**Acceptance Criteria:**` section, continue without it. AUTOPILOT requires non-empty design AC and stops if they are missing.

## Step 4 — Detect existing PR

Run `gh pr view --json url,baseRefName,title,body` on the current branch.

- If it returns a PR: we are in **update mode**. Capture `baseRefName`, `title`, and `body` for later use.
- If it fails (no PR exists): we are in **create mode**.

## Step 5 — Organize changes into cohesive commits

### Step 5a — Create mode (no existing PR)

Analyze all uncommitted changes by running `git status` and `git diff` (both staged and unstaged). Group related changes into cohesive commits following the rules below.

### Step 5b — Update mode (PR exists)

1. Stash any uncommitted changes if the working tree is dirty (`git stash`).
2. Fetch the latest remote state: `git fetch origin`.
3. Find the merge-base: `git merge-base HEAD origin/<baseRefName>`.
4. Squash all branch commits: `git reset --soft <merge-base>`.
5. Pop stash if there was one (`git stash pop`).
6. Now all changes (previously committed + newly uncommitted) are in the working tree.
7. Group related changes into cohesive commits following the rules below.

### Commit message format

**Prerequisite:** Read [`commit-changes`](../commit-changes/SKILL.md). Treat that skill as the canonical source of truth for the commit-message format (Jira ticket ID in brackets followed by a conventional commit message).

This skill **overrides** one rule from `commit-changes`: the "explicit user permission per commit" rule does not apply within the `/hs-submit-pr` flow. The user's invocation of `/hs-submit-pr` is the explicit permission for every commit produced by this skill.

**Conventional commit `<type>` mapping** for the commit categories produced by this skill:

- Leading style/lint commit → `style:`
- Feature commits → `feat:` / `fix:` / `refactor:` / `chore:`, chosen based on what the commit actually does
- Dependency commit (`pyproject.toml` + `pdm.lock`) → `build:`

### Commit grouping rules (apply to both modes)

1. **Single-responsibility commits** — each commit must contain only the changes described by its commit message. If a commit would touch two unrelated concerns, break it into two commits. Prefer more granular commits over fewer large ones.
2. **Tests bundled with code** — tests must NOT be in a separate commit. They belong in the same commit as the production code they test.
3. **Dependency changes in a separate commit** — `pyproject.toml` and `pdm.lock` changes must be in their own dedicated commit, separate from feature code. This commit should be the **last** commit on the branch.
4. **Leading style-fix commit** — if the diff includes style/linting/formatting fixes to pre-existing code (code not otherwise changed by the feature), extract those into a dedicated **first** commit.

**Commit ordering** when multiple commit types are present:

1. Style/lint fixes for pre-existing code (if any)
2. Feature commits (with tests bundled)
3. Dependency changes — `pyproject.toml` + `pdm.lock` (if any)

For each group:

1. Stage the changes belonging to that group:
   - If all changes in a file belong to this group, use `git add <file>`.
   - If a file contains changes belonging to **different groups**, stage only the relevant hunks. Inspect with `git diff <file>`, create a patch file containing only the relevant hunks, then `git apply --cached <patch>`. Alternatively, temporarily revert unrelated changes, `git add <file>`, then restore.
   - Always verify staged content via `git diff --cached` before committing.
2. Commit using the format defined in `commit-changes`.
3. Run the repository's native full suite to verify all tests pass at this commit. If tests fail:
   a. Analyze the failure — determine whether it is caused by the changes in this commit or by a missing dependency on changes planned for a later commit.
   b. If from a missing dependency, re-plan the commit groups, soft-reset (`git reset --soft HEAD~1`), re-group, re-stage, re-commit.
   c. If a bug introduced by this commit, fix the code, stage the fix, `git commit --amend --no-edit`.
   d. Re-run the repository's native full suite until all tests pass before moving on.

Examples of good commit messages:

- `[HSDEV-12345] style: fix pre-existing lint issues` (first commit, if applicable)
- `[HSDEV-12345] feat: add user input validation` (includes both logic and its tests)
- `[HSDEV-12345] fix: handle empty config for new endpoint`
- `[HSDEV-12345] build: update dependencies` (last commit, if applicable)

## Step 6 — Rebase onto the latest base branch

Before pushing, rebase the branch onto the latest base branch.

1. Determine the base branch:
   - **Update mode**: use the `baseRefName` captured in Step 4.
   - **Create mode**: use `main` (or the project's default branch).
2. Fetch latest remote: `git fetch origin <base-branch>`.
3. Rebase: `git rebase origin/<base-branch>`.
4. On merge conflicts:
   a. Attempt to resolve them automatically where possible.
   b. If conflicts cannot be resolved confidently, stop and report the conflicting files.
5. After successful rebase, run `make lock` if **any** of the following occurred:
   a. `pdm.lock` had merge conflicts that were resolved (the resolved file is likely invalid).
   b. `pyproject.toml` was modified by incoming commits from the base branch.
   c. The rebase replayed a branch commit modifying `pyproject.toml` on top of a base branch that also modified `pyproject.toml` (even if there was no conflict).
   If `make lock` was run, stage the updated `pdm.lock` and amend it into the dependency commit (or create a new dependency commit per Step 5).
6. Run the repository's native full suite after the rebase and any lock/commit mutation. This is the final local verification immediately before Step 7. If failures:
   a. Analyze and fix.
   b. Amend the relevant commit or add a fixup commit.
   c. Re-run the repository's native full suite until all tests pass. Stop and report if you cannot fix.

## Step 7 — Push and create/update PR

**PR title format:** `HSDEV-<ticket_number>-<short-description-in-kebab-case>` (matches branch-name convention; intentionally different from the commit-message format in Step 5).

### Create mode

1. Push: `git push -u origin HEAD`.
2. Write a **Summary** (bullet points — what changed and why) and a **Test plan** (checklist — how the changes were tested) based on the diff and commits.
3. If Step 3 captured an Acceptance Criteria list, write it to a separate temp file (`/tmp/pr_ac_section.md`) using pre-formatted markdown — **not** into the summary file (the script bullet-wraps summary lines). Format:

   ```
   ## Acceptance Criteria delivered

   <verbatim AC bullets from the Jira description, with [ ] → [x] for items the diff actually delivers>

   Spec: <Jira link in standalone mode | canonical design link plus Jira business-input link in AUTOPILOT>
   ```

4. Save summary and test plan each to a temp file, then run:

```bash
python scripts/create_pr.py \
  --title "<PR title>" \
  --summary-file /tmp/pr_summary.txt \
  --test-plan-file /tmp/pr_test_plan.txt \
  --extra-section-file /tmp/pr_ac_section.md
```

Omit `--extra-section-file` if Step 3 found no AC. The script appends the extra section verbatim (no bullet wrapping) after the test plan.

### Update mode

1. Push with lease: `git push --force-with-lease`.
2. Re-analyze the final commit set on the branch.
3. Compare current changes against the existing PR title/description (captured in Step 4).
4. If the changes have evolved (new functionality, scope, restructured commits), regenerate the summary, test plan, and AC files and run the same script — it detects update mode automatically:

```bash
python scripts/create_pr.py \
  --title "<PR title>" \
  --summary-file /tmp/pr_summary.txt \
  --test-plan-file /tmp/pr_test_plan.txt \
  --extra-section-file /tmp/pr_ac_section.md
```

5. If the title/description still describe the changes accurately, leave them as-is.

## Step 8 — Monitor CI (up to 3 retries)

After creating/updating the PR:

1. Run `gh pr checks` to check CI status.
2. If checks are still running, wait and re-check (use short intervals).
3. If all checks pass, report success and provide the PR URL.
4. If any check fails:
   a. Read failure logs (`gh pr checks` or available CI tools).
   b. Analyze and fix the failing code.
   c. Run the repository's native full suite locally to verify the fix.
   d. Commit the fix using the format from Step 5 (`[HSDEV-<ticket_number>] <type>: <description>` per [`commit-changes`](../commit-changes/SKILL.md)).
   e. Push: `git push` in create mode, `git push --force-with-lease` in update mode.
   f. Re-check CI.
5. Repeat up to **3 times**. After 3 failed attempts, stop and report what is still failing.

---

## Step 9 — Automated code review (Janus)

After CI passes:

### AUTOPILOT mode (`AUTOPILOT=1` or parent `hs-sdlc-autopilot`)

Do **not** ask. Immediately:

1. Ensure reviewer `janus-review-agent-hirescore-wd` is requested on the PR (if the host supports requested reviewers and it is not already requested).
2. Post `/janus review`:

```bash
gh api repos/{owner}/{repo}/issues/{number}/comments --method POST --field body="/janus review"
```

3. Report that Janus was requested; return to the parent skill (no wait for user).

If either request fails, stop and report the error (parent will escalate).

### Standalone mode

Suggest triggering an automated review:

> "CI is green. Want me to trigger a Janus code review? (comment `/janus review` on the PR)"

If the user agrees, post the same `/janus review` comment as above.

---

## Handoff

**AUTOPILOT:** "PR created/updated. CI is passing. Janus requested (`janus-review-agent-hirescore-wd` + `/janus review`). Returning to autopilot for comment handling and audit report."

**Standalone:** "PR created/updated. CI is passing. Janus review triggered (if requested). When review feedback lands, use `/hs-handle-comments` to triage the comments."
