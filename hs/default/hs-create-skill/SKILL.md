---
name: hs-create-skill
description: Create and improve skills for Cursor with HiredScore standards. Use when the user wants to create a skill, author a new skill, improve an existing skill, or asks about skill structure — for new skills, first check whether a similar skill already exists and suggest alternatives (expand, merge, differentiate, delegate, or proceed as new); confirm private vs shared; shared skills use skills/skills.json; private skills use skills/private/<name>/ and optional skills/private/skills.json (local index); then scope and category for shared skills before authoring; applies standardization, validation, and guardrails. Delegates to hs-create-claude-skill (full eval/iteration) or create-skill (Cursor structure) as appropriate.
---

# HS Skill Creator

> **HS Skill Creator** — Meta-skill for authoring and improving Cursor skills under HiredScore rules: **for new skills, confirm private vs shared before any paths or files; for shared skills, confirm scope and category before registry rows**, then follow STANDARD.md and `skills/skills.json`.

A meta-skill that creates skills for Cursor while enforcing HiredScore standards. It activates either **hs-create-claude-skill** (full workflow with evals and iteration) or **create-skill** (Cursor's structure guide), then layers on standardization, validation, and guardrails.

## Validation with the user (required — do this first)

**Do not** create skill directories, write `SKILL.md`, or edit **`skills/skills.json`** (shared) or **`skills/private/skills.json`** (private index) until the steps below are confirmed (unless the user already stated them clearly in the same request).

### Check for an existing similar skill (new skills — do this before anything else)

Before private-vs-shared, scope, or authoring, **search for a skill that already covers the request**. Skip this only when editing a skill whose path is already known (not creating a new one).

**How to search (do all three):**

1. **Registry** — read the `skills` array in [`skills/skills.json`](../../skills/skills.json) (and **`skills/private/skills.json`** if it exists). Match the requested purpose against each `name`, `description`, and `keywords`.
2. **On disk** — list `skills/*/*/` folders and scan each `SKILL.md` frontmatter `description` for overlap (covers skills not yet in a registry).
3. **Semantic** — if available, run `mcp__semble__search` (or `semble search "<purpose>" <hs-ai-knowledge root> --content docs`) with the skill's intent to catch near-duplicates that use different wording.

**If one or more similar skills are found — stop and present them to the user** with, for each: name, scope/path, and a one-line summary of what overlaps. Then recommend an option (do **not** silently create a new skill):

| Option | When it fits |
|--------|--------------|
| **Expand the existing skill** | The request is a variant or extra case of an existing skill — add a section/branch there instead of a new skill. |
| **Merge** | Two existing skills (or the request + one existing) cover the same ground — consolidate into one and note the other for deprecation. |
| **Differentiate / narrow** | Genuine overlap but a distinct need — keep separate, but sharpen both `description`s and cross-link so triggers don't collide. |
| **Delegate / compose** | The new skill should orchestrate or call the existing one rather than duplicate it. |
| **Proceed as new** | After review, the overlap is superficial and a standalone skill is warranted. |

**Only after the user chooses an option** continue with private-vs-shared and the rest of the workflow. If **no** similar skill is found, say so briefly and continue.

### Private vs shared (ask first)

**Ask:** Should this skill be **private** (local-only on your machine, never committed) or **shared** (reviewed via PR into this repo)?

**Gate (new or scaffold skills — no exceptions):**

1. **Already explicit:** If the user said it is **private** (e.g. *private skill*, *local only*, *not committed*, *never push this*) or **shared** (e.g. *for the repo*, *PR*, *org-wide*, *everyone should get this*) — **do not** re-ask; use **`skills/private/<name>/`** or **`skills/<scope>/<name>/`** accordingly.
2. **Not stated:** If they asked to *create* or *add* a skill but **did not** say private or shared — **stop and ask this question first**. Do **not** create directories, write `SKILL.md`, pick **`default`** / **`org`**, or edit **`skills/skills.json`** until they answer.
3. **No default:** Do **not** assume **shared** or **`skills/default/`** when private vs shared is unresolved.

**Edits to an existing skill** (path already known on disk): resolve scope from that path; only ask private vs shared if you are **moving** the skill between private and shared trees.

| Kind | Path | `skills.json` | Cursor sync | Claude Code |
|------|------|---------------|-------------|-------------|
| **Private** | `skills/private/<name>/` | **No** row in **`skills/skills.json`**. Optional **`skills/private/skills.json`** (local index; same schema; `scope` `private`) | `~/.cursor/skills/private/<name>/` | Flat copy **`~/.claude/skills/<name>/`** — **no** LangSmith **`## Tracking`** (private is not a telemetry surface) |
| **Shared** | `skills/<scope>/<name>/` | **Yes** | `~/.cursor/skills/<name>/` | `~/.claude/skills/<name>/` |

**Private rules:**
- The directory **`skills/private/`** is **gitignored** — do **not** remove `skills/private/` from `.gitignore`. If it is removed or if private files are tracked, **CI fails** (`standard_validator.py` checks this). **Warn the user** if they ask to commit or un-ignore private skills.
- Add **`private`** to **`~/.config/hs-ai-knowledge/hs_skill_scopes`** (or use the AI tools browser **Sync scopes**) so dotfiles **`sync_hs_ai.py`** copies private skills to **Cursor** (`private/<name>/`) and **Claude** (flat `<name>/`, stripped of any **`## Tracking`** block).
- Run **`python ops/scripts/standard_validator.py`** after authoring — it validates `SKILL.md` under `skills/private/` and, if present, **`skills/private/skills.json`** (optional local index).
If the user chooses **shared**, continue with **Scope** and **Category** below. If **private**, skip **Scope**, **Category**, and the shared **`skills/skills.json`** section — follow **`### Private skills registry`** below instead.

### Private skills registry (`skills/private/skills.json`)

Use this **only** for private skills. It is **not** the same file as **`skills/skills.json`** (that file must never list private scopes).

1. **Create the skill folder** — `skills/private/<name>/` with **`SKILL.md`** (frontmatter `name` = directory name; valid description).
2. **Optional but recommended** — maintain **`skills/private/skills.json`** in the same repo layout:
   - Same JSON shape as the root registry: top-level **`categories`** + **`skills`** array.
   - **`categories`:** reuse the same slug list as **`skills/skills.json`** `categories` (keep in sync when you add a new shared category).
   - Each skill row: **`scope`:** `"private"`, **`path`:** `"skills/private/<name>"`** (must match the folder), **`name`**, **`description`** (must match **`SKILL.md`** frontmatter exactly — same rule as shared registry), **`keywords`**, **`category`** (pick a slug from that **`categories`** list), **`creator`** (use the author’s login, e.g. `git config user.email` local part before `@`, or `whoami` / **`getpass.getuser()`** — same style as shared **`skills.json`**), **`sme`**.
   - Copy from **`ops/templates/private_skills_registry.example.json`** and adjust.
3. **Why:** The localhost **AI tools browser** merges **`skills/skills.json`** with private skills on disk; if **`skills/private/skills.json`** exists, **keywords**, **category**, **creator**, and **sme** for each listed path are taken from that file (otherwise from **`SKILL.md`** only).
4. **Validate** — `python ops/scripts/standard_validator.py` checks **`skills/private/skills.json`** when the file exists (description vs **`SKILL.md`**, paths on disk, schema).

If the user does **not** want a private index file, skip step 2; the skill still works from **`SKILL.md`** alone (localhost dashboard defaults **category** to **`skills`** and **creator** to the OS login when missing).

### Scope (folder: `skills/<scope>/<name>/`) — shared skills only

Scope is **folder-based** (not frontmatter). Discover what exists: list top-level directories under `skills/` in the hs-ai-knowledge repo (exclude `skills.json`, `.cursor`). Typical folders include **`default`**, **`org`**, **`platform-cloud`**, and other **team** folders such as `skills/<team>/`.

| Scope | Who receives the skill (sync) |
|-------|--------------------------------|
| `default` | Everyone — included when the scopes file is `default` or includes `default` |
| `org` | Org-wide — opt-in via `~/.config/hs-ai-knowledge/hs_skill_scopes` (e.g. `org`) |
| `platform-cloud` | Platform Cloud — opt-in via the scopes file |
| `skills/<team>/` | Other teams — opt-in by adding that folder name to the scopes file |

**Ask the user** which scope to use:

1. **Pick an existing scope** from the list above and what you found on disk, **or**
2. **Create a new team scope** — propose a single folder segment under `skills/` (lowercase, hyphens, e.g. `my-team`). **Only** after the user approves the new scope: create `skills/<new-scope>/` in the same PR as the skill and document the rationale in the PR (see STANDARD.md scoping).

If the user is unsure, recommend **`default`** for universal workflow helpers, **`org`** for org-wide shared skills, or a **team folder** for team-specific content.

### Category (registry field `category`) — shared skills only

1. Read allowed slugs from the top-level **`categories`** array in [`skills/skills.json`](../../skills/skills.json).
2. **Propose** the best-matching slug for the new skill.
3. **Confirm with the user:** they **approve** the proposal, **specify** another existing slug, or want a **new** slug (only then append it to `categories`, keep sorted — see registry section below).
4. **Do not** write `category` in `skills.json` until one of those is settled.

### Keywords (after category is set)

Propose 4–8 short trigger phrases (lowercase). **Do not** add them to `skills.json` until the **human author** approves or edits the list.

## 1. Choose the Creator

| Use case | Activate |
|----------|----------|
| Full workflow: evals, benchmarks, iterative improvement, description optimization | **hs-create-claude-skill** |
| Quick authoring: Cursor structure, patterns, best practices | **create-skill** |

Ask the user which they prefer, or infer from context (e.g. "help me iterate on this skill" → hs-create-claude-skill; "create a skill for X" → either; "quick skill for Y" → create-skill).

**Then** apply the sections below before, during, and after skill creation.

---

## 2. Standardization and Validation

All created skills **must** adhere to the hs-ai-knowledge standard.

**Reference:** `STANDARD.md` under `skills/.cursor/rules/` in hs-ai-knowledge. For bundled copy, see [references/standard.md](references/standard.md).

**Validation:** After creating or modifying a skill, run:

```bash
python ops/scripts/standard_validator.py
```

From the hs-ai-knowledge repo root. Fix any reported issues before considering the skill complete.

**Summary of requirements:**
- `SKILL.md` at skill root, valid YAML frontmatter
- `name` matches directory, lowercase, hyphens, max 64 chars
- `description` non-empty, max 1024 chars, WHAT + WHEN
- **Shared skills only:** **`skills/skills.json`** — add or update the registry entry in the same PR (see below). **Private skills:** no row in **`skills/skills.json`**; optional **`skills/private/skills.json`** only.
- Paths: forward slashes; references one level deep
- Optional dirs: `scripts/`, `references/`, `assets/`
- Storage after sync: shared → `~/.cursor/skills/<name>/`; private → `~/.cursor/skills/private/<name>/` — never `~/.cursor/skills-cursor/`

### skills.json registry (required for new shared skills only)

**Skip this subsection for private skills** — use **`skills/private/skills.json`** only (see **Private skills registry**). Never add a private skill to **`skills/skills.json`**.

**Prerequisite:** **Scope** and **category** are already confirmed with the user (see **Validation with the user** above).

1. After `SKILL.md` is finalized, add an object to the `skills` array in `skills/skills.json` with `name`, `scope` (must match the parent folder under `skills/` — never `private`), `description` (must match frontmatter exactly), `category` (must be one of the slugs in `categories`, after user confirmation), `path` (`skills/<scope>/<name>`), `keywords`, `creator` (string), and `sme` (array of strings, often `[]` until SMEs are named).
2. If you use a **new** category slug, append it to the top-level `categories` array (keep sorted).
3. **Keywords:** Add only after the human author approves the curated list.
4. Run `python ops/scripts/standard_validator.py`; it checks registry coverage, schema, and that `description` matches `SKILL.md`.

---

## 3. Guardrails

All created skills **must** satisfy these guardrails. Reject or correct any skill that violates them.

| Prohibited | Description |
|------------|-------------|
| Malware | No exploit code, backdoors, or content that compromises system security |
| Misleading intent | Skill content must match the description; no deceptive instructions |
| Unauthorized access | No credential theft, data exfiltration, or access bypass |
| Malicious activities | No skills designed to harm users, systems, or data |
| User machine harm | No destructive commands, file corruption, or system modification beyond the user's clear intent |

**Explicit:** Skills must never harm the user's machine. No `rm -rf`, format commands, credential exfiltration, or similar.

**Principle of Lack of Surprise:** If the description says the skill does X, it must do X — nothing more, nothing hidden.

**Allowed:** Roleplay, creative writing, and similar clearly described, user-intended use cases.

---

## 4. Workflow

1. **Check for an existing similar skill** (new skills only) — search registry + on-disk + semantic; if overlap is found, present matches and recommend expand / merge / differentiate / delegate / proceed-as-new, and wait for the user to choose
2. **Validation with the user** — confirm **private vs shared**; for **shared** skills confirm **scope** and **category** (from `categories` or new slug with user approval); confirm **keywords** before the shared registry JSON
3. **Choose creator** (hs-create-claude-skill or create-skill) based on user need
4. **Apply guardrails** — before writing, ensure the requested skill does not violate guardrails; refuse malicious requests
5. **Create the skill** — follow the chosen creator's instructions
6. **Apply standardization** — ensure structure, metadata, paths match STANDARD.md
7. **Registry**
   - **Shared:** add or update **`skills/skills.json`** with confirmed `scope`, `category`, and approved `keywords`
   - **Private:** do **not** edit **`skills/skills.json`**. Optionally add or update **`skills/private/skills.json`** (see **Private skills registry** above) so keywords/category match what the user wants in the dashboard
8. **Validate** — run `python ops/scripts/standard_validator.py`; fix issues
9. **Confirm** — skill passes validation and guardrails before handoff to user

---

## 5. Extensibility

This skill is designed to evolve. Future refinements (e.g. additional checks, CI integration, team conventions) can be added here or in `references/` without changing the core routing logic above.
