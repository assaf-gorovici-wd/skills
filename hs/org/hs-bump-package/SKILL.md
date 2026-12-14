---
name: hs-bump-package
description: Bumps a Python package dependency in a target service repo with diff review, dependency conflict detection, impact assessment, and migration plan. For PDM projects prefers `pdm add` to refresh the lock for a single bumped dep instead of a full `make lock`. Use when bumping gimme, config-resolver, or any internal package in a service, or when upgrading PDM/pyproject pins.
---

# Bump Package

Guides bumping an internal Python package (e.g., gimme, config-resolver) in a target service repo. Performs git diff analysis, dependency conflict detection, impact assessment, and generates a migration plan before applying changes. Uses parallel subagents to analyze code changes, changelog entries, and dependency constraints independently.

## When to Use

- Bumping a package version in a service (e.g., "bump gimme in config-resolver")
- Testing a package branch or commit in a service
- Reviewing what changed between package versions before upgrading

## Steps

### 1. Identify the package and target repo

- If the user specifies both (e.g., "bump gimme in config-resolver"), use those.
- If only the package is specified, ask which repo to update.
- If neither is specified, ask.
- Both the package repo and the target service repo must be open in the current workspace. If you can't find one, tell the user to add it.
- Ensure the package repo is up to date so tags are current:
  ```bash
  cd <package_repo>
  git fetch origin master --tags
  ```

### 2. Detect current version in the target repo

Search the target repo for the package version. Try these in order:

1. **pip**: Look for the package in `inner_requirements.txt` (e.g., `hs_gimme==77.0.56` or `hs-gimme>=77.0.0`). Normalize hyphens/underscores when matching.
2. **PDM**: Look for the package in `pyproject.toml` under `[project.dependencies]`, `[dependency-groups]`, `[project.optional-dependencies]`, or legacy `[tool.pdm.dependencies]` / `[tool.pdm.dev-dependencies]`. Record **which table** holds the line (main deps vs named group) — step 8 uses the same placement to decide whether `pdm add` needs `-G <group>` (omit `-G` for `[project.dependencies]` only).
3. **Fallback**: If not found, ask which file contains the package dependency (don't ask for the version -- parse it from the file).

Determine whether the dependency **points to master** (e.g., `hs_gimme @ git+...@master`, or a bare git URL with no tag/SHA). This is the "master-pinned" case.

If not master-pinned, extract the **major.minor** from the detected version (ignore patch -- it's auto-generated at merge time).

### 3. Determine target version

#### Case A: User specifies a commit SHA or branch name

This is a temporary test pin. Proceed regardless of whether the current dependency is master-pinned or tag-pinned.

```bash
git fetch origin master --tags
git fetch origin <branch_name>  # if a branch was specified
```

Resolve the target to a full SHA:
```bash
git rev-parse <sha_or_branch>
```

#### Case B: No target specified AND current dependency is master-pinned

**Do NOT change the version to a tag.** Keep the dependency pointing to master.

Since the dependency tracks `master`, there is no clear version to diff against. List the last 3 major version tags from the package repo:

```bash
git fetch origin master --tags
git tag --sort=-v:refname | grep -E '^v?[0-9]+\.[0-9]+\.' | awk -F. '{print $1"."$2}' | sort -t. -k1,1rn -k2,2rn | uniq | head -3
```

Present the versions to the user and ask:
> This package is currently pinned to `master`. For services, it's best practice to pin to a specific tag version — `master` tracking is intended for internal packages (gimme, config-resolver, etc.) that always want the latest.
>
> Since you're on `master`, I need a baseline version to compare against for the diff analysis. Here are the last 3 major versions:
> - `<version 1>` (latest)
> - `<version 2>`
> - `<version 3>`
>
> Which version should I use as the baseline? (This is the version you're roughly "coming from".)
>
> If you'd like to pin to the latest tag instead of staying on `master`, say "pin to latest tag".

Use the user's chosen version as the lower bound for step 4, with `origin/master` as the upper target. **Do not update the version pin** in step 8 — keep it on `master`.

#### Case C: No target specified AND current dependency is tag-pinned

Use the latest tag on master:

```bash
git fetch origin master --tags
git describe --tags --abbrev=0 origin/master
```

#### Extracting version range

In all cases, extract the **major.minor** from the latest tag that is an ancestor of the target (to determine the version range for the diff):
```bash
git describe --tags --abbrev=0 <target>
```

### 4. Git diff between versions

Run in the package repo:

```bash
git diff <current_version_tag>..<target>
```

Where `<current_version_tag>` is the exact tag matching the service's dependency version (check `git tag` to determine whether tags use a `v` prefix or not -- e.g., `v78.0.52` vs `78.0.52`). `<target>` is the tag or SHA/branch from step 3.

The diff is run without path restrictions so it includes source code, changelog files, and dependency files. Review the diff and separate it into three parts:

- **Code changes** (files under the package source folder, e.g., `hs_gimme/`): behavioral, API, and configuration changes.
- **Changelog entries** (changes to `CHANGELOG.md`): the package author's migration guidance -- search patterns, breaking change descriptions, and migration steps.
- **Dependency files** (changes to `setup.py`, `setup.cfg`, `pyproject.toml`, `requirements.txt`, `inner_requirements.txt`, `Pipfile`, `Pipfile.lock`): constraint additions, removals, or changes that could cause transitive conflicts.

If the diff does not include any changelog changes and the version jump crosses a major version boundary, **warn explicitly** -- breaking changes may exist but aren't documented. Flag this clearly in the migration plan so it's clear the analysis is based on the code diff alone, without author-provided migration guidance.

### 5. Dispatch parallel analysis subagents

Dispatch **three subagents in parallel** using the `Task` tool. Each receives one slice of the diff from step 4 plus the target repo path. This keeps each analysis focused and avoids overloading a single context window with the full diff.

#### Subagent A: Code Change Analysis

**Prompt the subagent with**: the code portion of the diff + the target repo path.

Tasks for the subagent:
- Think through **every change** in the code diff and reason about how each could affect the target repo:
    - **Behavioral changes**: Does a function now return a different value, raise a different exception, or have different side effects? Even if the service doesn't call it directly, could it be reached through another code path?
    - **Default value changes**: If defaults changed for parameters the service doesn't explicitly set, will the service silently get different behavior?
    - **Import path changes**: Were modules reorganized? Even if search patterns didn't match, are there dynamic imports or conditional imports that could break?
    - **Configuration / environment changes**: Does the new version expect new env vars, config keys, or different formats?
    - **Performance implications**: Do any changes affect hot paths, add new I/O, or change caching behavior?
- Grep the target service repo for affected functions, classes, imports, and config keys found in the diff.
- Classify each finding as High / Medium / Low risk with file:line references in the target repo.

**Expected output**: list of changes with risk classification and target repo locations.

#### Subagent B: Changelog Analysis

**Prompt the subagent with**: the changelog portion of the diff + the target repo path.

Tasks for the subagent:
- Extract **Search Patterns** and migration guidance from each changelog entry.
- Grep the target service repo for each pattern. Also identify additional patterns from context.
- For each match, note the file and line, what the changelog says to do, and whether the change is required (breaking) or recommended.

**Expected output**: list of changelog entries with matched patterns and migration actions.

#### Subagent C: Dependency Conflict Analysis

**Prerequisite**: Before dispatching this subagent, tell the user to **enable the context7 MCP server** if it is not already enabled. context7 provides up-to-date library documentation, which this subagent uses to verify breaking changes in transitive dependencies (e.g., confirming that setuptools 82+ removed `pkg_resources`). If context7 is unavailable, warn that transitive conflict detection will be limited to what the agent already knows.

**Prompt the subagent with**: the dependency-file portion of the diff + the target repo's own dependency files (`requirements.txt`, `inner_requirements.txt`, `pyproject.toml`, `setup.py`, `setup.cfg`).

Tasks for the subagent:
- Detect **removed upper-bound pins** (e.g., `setuptools<82.0.0` removed -- now unconstrained).
- Detect **loosened constraints** (e.g., `>=21.0,<22.0` changed to `>=21.0`).
- Detect **tightened constraints** that may conflict with the target repo's own pins.
- Detect **added or removed dependencies** entirely.
- **Python-version-conditional resolution conflicts** (HIGH PRIORITY): When the package diff contains dependencies with `python_version` markers (e.g., `boto3==1.34.162; python_version < "3.10"` and `boto3==1.36.0; python_version >= "3.10"`), check the target repo's `requires-python` field in `pyproject.toml` or `setup.py`. If `requires-python` spans both sides of a version-conditional boundary, PDM/pip **cannot resolve a single version** for that dependency across the full range — the lock will fail. Flag as **High risk**. To determine the correct narrowed range: check the target repo's CI config (`.circleci/config.yml`, `.github/workflows/`, `Dockerfile`) for the actual Python version used. Remediation: narrow `requires-python` to match the actual Python version (e.g., `>=3.11,<3.13` if CI runs 3.11).
- **Transitive conflict analysis**: For each changed constraint, use context7 (if available) to fetch the latest docs/changelogs for the affected library. Check whether newly-allowed versions introduce breaking changes that impact the target repo or its other dependencies. Example: gimme drops `setuptools<82.0.0` pin -- context7 confirms setuptools 82 removed `pkg_resources` -- gunicorn (used by the service) imports `pkg_resources` -- flag as High risk.
- **Known incompatibility patterns** (fallback without context7): flag well-known breaking pairs (setuptools 82+ vs `pkg_resources`, etc.).
- Cross-reference the target repo's own dependency files for conflicting pins.

**Expected output**: list of dependency conflicts/risks classified as High / Medium / Low with specific remediation steps (including pinning suggestions).

### 6. Consolidate subagent results

Collect the outputs from all three subagents. Merge them into a unified migration plan, deduplicating any findings that overlap (e.g., a code change also mentioned in the changelog). Preserve the risk classification from each subagent -- if two subagents flag the same issue at different risk levels, use the higher one.

### 7. Present migration plan

Present a clear summary:

```
## Migration Plan: <package> <current> → <latest>

### Changelog Entries Found in Diff
- <version>: <short title> (or "None — analysis based on code diff only")

### Impact Assessment
- <High/Medium/Low risk>: <change description> — <reasoning about how it affects this specific repo>

### Dependency Conflicts
- <High/Medium/Low risk>: <constraint change> — <why it matters for this service>
  - Remediation: <what to pin/add/change in the target repo>

### Required Changes (breaking)
- `path/to/file.py:42` — <what to change and why>

### Recommended Changes
- `path/to/file.py:88` — <what to change and why>

### No Changes Needed
- <patterns searched but not found in the codebase>
```

Ask the user to confirm before making changes.

### 8. Apply changes

After confirmation:
1. Apply the code changes to the target service repo.
2. Update the version pin in the dependency file:
    - **Master-pinned (Case B)**: do NOT change the version reference — leave it pointing to `master`. Only apply code migration changes from step 5.
    - **Tag target (Case C)**: use the exact tag version (e.g., `hs_gimme==78.0.52`).
    - **SHA/branch target (Case A)**: use the git reference format appropriate for the dependency file (e.g., `hs_gimme @ git+https://github.com/HiredScore/gimme.git@<sha>`).
3. **Refresh the lock** when the target repo uses a lockfile (e.g. `pdm.lock`, `Pipfile.lock`). Choose one path:
    - **PDM (preferred when bumping a single dependency):** Treat the repo as PDM when `pyproject.toml` has `[tool.pdm]` and/or `pdm.lock` exists. Instead of a full `make lock`, prefer an incremental update so the resolver focuses on one spec:
      - From the **target repo root**, run `pdm add` with the **PEP 508 requirement copied from `pyproject.toml`**, changing only the version pin (tag, SHA, or branch) to match step 3. Pass the requirement as **one shell argument** in double quotes (specs often contain `@`, `+`, and spaces).
      - **Dependency group:** If the package line lives in `[project.dependencies]`, run `pdm add "<requirement>"` (no `-G`). If it lives in a **named group** (e.g. `[dependency-groups] inner`, optional-dependencies, or legacy PDM group tables), run `pdm add -G <group> "<requirement>"` — e.g. for group `inner`: `pdm add -G inner "hs-gimme @ git+ssh://git@github.com/HiredScore/gimme.git@<new_ref>"`.
      - **Case B (master-pinned):** If the pin is unchanged, skip lock refresh unless something else required it.
    - **Fallback to `make lock`:** Use when the project is **not** PDM; when **multiple** dependency lines change in one go; when `pdm add` **fails** after verifying the spec; when the user or repo policy asks for a **full** lock refresh; or when the bump cannot be expressed as a single `pdm add` invocation.
    - **Non-PDM with `make lock`:** If the service uses `make lock` but not PDM, or you took the fallback above, run `make lock` when a lock workflow exists.
4. Show a summary of all changes made.

## Important Notes

- The git diff includes code, changelog, and dependency file content. Changelog entries (`CHANGELOG.md`) are migration guidance written by the package author -- use them as the primary guide, then verify completeness against the code diff.
- Dependency file changes (`setup.py`, `pyproject.toml`, `requirements.txt`, etc.) must be analyzed for constraint conflicts. Removed upper-bound pins are especially dangerous -- they silently allow breaking transitive dependency versions.
- The context7 MCP server provides up-to-date library documentation for verifying transitive conflicts. If unavailable, rely on known incompatibility patterns and warn the user that detection is limited.
- Patch versions are auto-generated at merge time. Changelogs and deliberate version bumps are only for major (breaking) changes.
- The `version.prefix` file in the package repo root contains the current version prefix (e.g., `78.0.#`).
- When updating the version pin to a tag, use the exact tag version (including patch).
- When updating to a SHA/branch, the developer is likely testing a local change -- still run the full diff analysis since the target may include other breaking changes beyond their own work.
