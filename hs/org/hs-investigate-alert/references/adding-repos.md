# Adding repositories to the workspace

Use this procedure **every time** you need a repository under investigation.

## Do not inspect code until the repo is in the workspace

**Do not** read, open, or analyze **source or config files** in a repository (e.g. `*.py`, `*.yaml`, Helm values, Dockerfiles, `pyproject.toml` for code review) **until you have completed this document for that repository** and it is **added to the Cursor workspace**. That includes paths under `~/hiredscore/git/{repo}` if that repo is **not** currently a workspace folder — do not use the Read tool or equivalent on those trees for investigation purposes beforehand.

**Allowed before add:** discover repo names (`gh repo list`, Slack), confirm a folder exists (`ls`), or ask the user which repo to add. **Not allowed:** diving into implementation files, `git show`/`git blame` on file paths, or treating GitHub’s web UI as a substitute for a workspace copy for code inspection.

**After** all the steps below, you may read and analyze files in that repo like any other workspace folder.

Skipping **add + orient** for a repo you analyze leads to blind spots in `git log`, diffs, and blame.

---

## 1. Find repositories in the organization

Search for matching repos by service or component name:

```bash
gh repo list HiredScore --no-archived --limit 200 --json name --jq '.[] | select(.name | test("{keyword}"; "i")) | .name'
```

Replace `{keyword}` with terms derived from the alert, package name, or stack trace. Run multiple searches if needed.

## 2. Add each repository

Do not skip this for any repo you need. For each repository:

1. Check if it exists locally: `ls ~/hiredscore/git/{repo_name}`
2. If not, ask the user for clarification to find the right repository.

## 3. Add to workspace:

```bash
/Applications/Cursor.app/Contents/Resources/app/bin/cursor --add ~/hiredscore/git/{repo_name}
```

## 4. Ensure it's on latest `master`:
   - If the repo has a branch checked out with **uncommitted changes**, ask the user what to do with them before switching.
   - Otherwise: `git checkout master && git pull`

## 5. Orient in each newly added repository

After each repo is in the workspace and on `master`, build a **minimal mental model** before relying on it for commits or code paths.

For **each** repository, read `README.md`, `AGENTS.md`, `CLAUDE.md` at the repo root (when present), and understand what the repo does and how it relates to the issue.

**Session notes (lightweight):** what it owns, and anything that changes how you read metrics or commits for **this** alert.
