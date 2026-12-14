---
name: hs-check-python-compatibility
description: Analyse a repository for compatibility issues when upgrading Python or libraries. Supports any Python version upgrade or any library upgrade. Uses Context7 for changelogs, suggests fixes, generates a PR-style findings report. Use when migrating Python versions, upgrading dependencies, or checking compatibility — even if the user just says "bump pydantic" or "migrate to Python 3.12".
---

# Skill: Upgrade Compatibility Analysis & Fix

## Purpose
Analyse this repository for compatibility issues when upgrading **Python versions** or **libraries**. Use **Context7** for changelogs and breaking changes, propose fixes, and generate a PR-style findings report. Apply fixes only after developer confirmation.

Works for **shared packages** and **services**.

## Key rules

- **Python version upgrade:** full-stack alignment (code + dependencies + runtime files). Update `requires-python`, `.tool-versions`, Docker base images, and CI Python versions/matrices as needed.
- **Single supported Python patch is authoritative:** when the upgrade target is Python `3.12.x`, the only supported patch version for now is `3.12.12`. Do not offer, infer, or apply any other `3.12.*` patch.
- **Library-only bump (same runtime):** change code and dependency manifests only. Do **not** retarget Python runtime files (`requires-python`, `.tool-versions`, Docker Python image, CI Python matrices) unless the user explicitly asks.
- **Package vs service CI model:**
  - **Shared package:** extend compatibility (keep existing versions and add the new one).
  - **Service:** target one runtime (replace old version with the target).
- **Version format rule (all Python versions):** In CI, Docker, and `pyproject.toml` declarations, use compatibility versions (`major.minor`, e.g. `3.10`, `3.11`, `3.12`) and avoid patch pins. In `.tool-versions`, use an exact patch version.
- **Dependency scan concurrency:** for dependency analysis, launch subagents in parallel. Do not process these checks as sequential steps.

## Instructions

Collect before doing changes:
1. **Upgrade type:** Python, library, or both
2. **Version context:** current and target versions
3. **Repo type:** shared package or service (infer if needed)
4. **Mode:** analysis-only or apply changes

If current Python is missing, infer from `.tool-versions` and `requires-python` in `pyproject.toml`; flag mismatches as findings.

---

### Step 1 — Decide strategy

- **Shared packages:** preserve compatibility across supported Python versions.
- **Services:** migrate to target runtime directly.

---

### Step 2 — Python compatibility scan **(Python)**

Use Context7 to read changelogs for each intermediate Python release between current and target.

Scan `.py` files (exclude `venv`, `.venv`, `.venv-*`, `site-packages`) for:
- removed/changed stdlib APIs
- built-in behavior changes
- deprecations that became errors
- syntax/reserved keyword changes
- import/packaging behavior changes

Record: file, line, break reason, affected version, suggested fix.

---

### Step 3 — Library compatibility scan **(Library)**

Use subagents whenever possible for this step (e.g., one subagent per library or per code area), then merge findings.

For each library:
1. Read changelog/migration notes via Context7
2. Find imports/usages in code
3. Map old usage → required new usage
4. Use subagents to check whether `inner-requirements` and `requirements` dependencies are compatible with the relevant target version(s); while doing that, run the subagents in parallel.

Fix mode:
- **Direct migration:** update all call sites to the target API

Record: file, line, current usage, required change, fix strategy.

---

### Step 4 — Dependency analysis

Read dependency files (`requirements*.txt`, `pyproject.toml`, lock files).

Run direct-dependency checks using parallel subagents, then consolidate the findings into one report.

For each direct dependency, verify:
- target compatibility
- minimum versions needed
- transitive conflicts

Plan `python_version` markers only when truly needed.

---

### Step 5 — Findings report (before edits)

Produce a PR-style report with:
- **Upgrade**
- **Summary of changes**
- **Changes** (2-3 files listed explicitly, otherwise grouped summary)
- **Dependency updates** table
- **Not changed / manual follow-ups**
- **Estimated effort** (low/medium/high)

Stop here and ask whether to apply all, selected, or none.

---

### Step 6 — Apply fixes (code first, then dependencies)

Apply in order:
1. **Code updates** (Python and/or library)
2. **Dependency updates** (pins, markers, lock refresh)

---

### Step 7 — Runtime + CI file updates **(Python only)**

Run this step only when upgrading Python itself.

Update and keep consistent:
- `pyproject.toml` (`requires-python`)
- `.tool-versions`
- `Dockerfile*` Python base image lines
- `.circleci/config.yml`
- `.github/workflows/*.yml`

Version formatting for these updates:
- **CI / Docker / PDM (`pyproject.toml` ranges and dependency markers):** use `major.minor` compatibility declarations.
- **`.tool-versions`:** use the exact patch version mandated in Key rules (currently `3.12.12` when targeting Python `3.12.x`).

**Shared package CI standard:**
- Keep existing Python versions and **add** target version (extend compatibility)
- When multi Python version support is needed, use an anchor and create a list of Python versions to use in the CI matrix
- Ensure workflow `requires:` includes newly added per-version jobs
- Update fixed single-version jobs (tag/build/etc.) to the newest supported version

**Service CI standard:**
- Replace old Python version(s) with the target runtime
- Keep matrix only if service policy requires it

For Dockerfiles: use the `base-images` repo README as the source of truth and take the target image from there; if `base-images` is unavailable in the workspace, report manual follow-up.

After editing `.circleci/config.yml`, use **subagents** with the **CircleCI MCP** to verify the CI update: check the latest pipeline/workflow jobs, confirm expected Python-version job names are present, and inspect failed job logs when verification fails.

---

### Step 8 — Validate with local workflow

Ask the developer to run CI-equivalent local commands:
1. set Python (`asdf local python <target-exact-patch>`)
2. create/activate venv
3. install deps exactly like CI
4. run tests exactly like CI

Provide exact commands extracted from repo CI config and ask for pass/fail confirmation.

---

### Step 9 — Final report

Prepare the final report content (this is the source text for the PR body) with:
- `Summary`
- `What changed`

---

### Step 10 — Open PR (when requested)

When the user asks for a PR, create it (do not only draft text):
- Use the PR title format: `<TICKET-PREFIX> <ticket title>` (use Jira MCP to get the exact ticket title)
- Put only `Summary` and `What changed` in the PR body from Step 9 content
- Ensure the PR includes the actual file changes from this upgrade work
- Use `hs-commit-changes` to create the commit and `hs-submit-pr` to create/update the PR when those skills are available
