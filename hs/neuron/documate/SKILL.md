---
name: documate
description: Generate a structured, agent-optimized documentation suite for a HiredScore repository. Use when the user wants to create repo documentation from scratch, reorganize existing docs into the standard structure, or mentions documate/documentation generation.
---

# Documate — Repository Documentation Generator

Build a complete documentation suite following HiredScore's agent-first knowledge-base pattern. Produces `AGENTS.md` (table of contents), `ARCHITECTURE.md` (system map), and a `docs/` directory with topic-specific documents, design docs, product specs, execution plans, and a lint script.

## Required Inputs

| Input | Required | Description |
|-------|----------|-------------|
| Repo path | Yes | Absolute path to the target repository |
| Team / Owner | Yes | e.g. `Brain team / @HiredScore/HSDataScience` |
| Mode | Yes | `scratch` (generate from code) or `existing` (migrate existing docs) |
| Existing doc paths | If mode=existing | List of files to migrate (READMEs, wikis, etc.) |

If the user doesn't specify a mode, ask using AskQuestion. If the user provides doc files or references existing documentation, use `existing` mode.

## Output Structure

After completion, the repo will contain:

```
AGENTS.md
ARCHITECTURE.md
docs/
├── BACKEND.md
├── DESIGN.md
├── PLANS.md
├── PRODUCT_SENSE.md
├── RELIABILITY.md
├── SECURITY.md
├── design-docs/
│   ├── index.md
│   └── core-beliefs.md
├── product-specs/
│   └── index.md
├── exec-plans/
│   ├── active/          (empty dir)
│   ├── completed/       (empty dir)
│   ├── PLAN_TEMPLATE.md
│   └── tech-debt-tracker.md
├── generated/
│   └── db-schema.md
└── references/
scripts/
└── lint_docs.py
```

Subdirectory `AGENTS.md` files are added for major sub-packages identified during discovery.

## Phase 1 — Discovery

Systematically explore the repository. Record findings as you go; they feed every template.

### 1a. Repo Identity

- Service name (directory name, setup.py/pyproject.toml `name`)
- Primary language and framework (Flask, FastAPI, Django, etc.)
- Package manager (pip, PDM, poetry, npm, etc.)
- Entry point(s) (main.py, app.py, wsgi.py, manage.py, etc.)

### 1b. Package Structure

- Top-level packages and their roles
- Layering: which packages depend on which (controllers → core logic → clients)
- Major sub-packages that warrant their own `AGENTS.md`

### 1c. External Surface

- REST/gRPC endpoints (scan controllers for route decorators)
- Callers (who calls this service — look at client packages, CI, docs)
- Downstream dependencies (other HS services called)

### 1d. Data and Infrastructure

- Databases used (MongoDB, DynamoDB, Redis, Elasticsearch, PostgreSQL, etc.)
- Environment variables (scan for `os.environ`, `os.getenv`, config loaders)
- Docker setup (Dockerfile, docker-compose)
- CI/CD (`.circleci/`, `.github/workflows/`, Jenkinsfile)

### 1e. Testing and Quality

- Test framework (pytest, unittest, jest, etc.)
- Test locations and patterns
- Linters configured (flake8, yamllint, eslint, etc.)
- Coverage thresholds

### 1f. Dependencies

- Internal HS packages (`hs-gimme`, `hs-brainme`, etc.) — scan requirements/pyproject
- Key third-party packages and their roles
- ML models (service_models.json, model loading code)

### 1g. Existing Documentation (mode=existing only)

Read every file the user provided. For each, note:
- What topic it covers (maps to which target doc)
- Content that can be reused verbatim vs. needs rewriting
- Gaps that need code-derived content

## Phase 2 — Scaffold

Create the directory structure:

```bash
mkdir -p docs/design-docs docs/product-specs docs/exec-plans/active docs/exec-plans/completed docs/generated docs/references scripts
```

## Phase 3 — Generate Documents

Generate documents in this order. For each, read the corresponding template from `templates/` (relative to this skill's directory), replace placeholders with discovery findings, and write the file.

**Generation order matters** — later docs reference earlier ones:

| # | Output File | Template File | Notes |
|---|-------------|---------------|-------|
| 1 | `docs/exec-plans/PLAN_TEMPLATE.md` | `PLAN_TEMPLATE.md.template` | Static — copy as-is |
| 2 | `docs/exec-plans/tech-debt-tracker.md` | `tech-debt-tracker.md.template` | Seed with 2-3 items from discovery |
| 3 | `docs/PLANS.md` | `PLANS.md.template` | Mostly static |
| 4 | `docs/design-docs/index.md` | `design-docs-index.md.template` | Registry (seed with core-beliefs) |
| 5 | `docs/design-docs/core-beliefs.md` | `core-beliefs.md.template` | Derive beliefs from code patterns |
| 6 | `docs/product-specs/index.md` | `product-specs-index.md.template` | Registry (empty or seed if specs exist) |
| 7 | `docs/generated/db-schema.md` | `db-schema.md.template` | Databases found in discovery |
| 8 | `docs/BACKEND.md` | `BACKEND.md.template` | Runtime, env vars, Docker, CI, deps |
| 9 | `docs/PRODUCT_SENSE.md` | `PRODUCT_SENSE.md.template` | Product context, endpoints, rules |
| 10 | `docs/RELIABILITY.md` | `RELIABILITY.md.template` | Error handling, retries, observability |
| 11 | `docs/SECURITY.md` | `SECURITY.md.template` | Auth model, secrets, threat boundaries |
| 12 | `docs/DESIGN.md` | `DESIGN.md.template` | Hub linking to design-docs and principles |
| 13 | `ARCHITECTURE.md` | `ARCHITECTURE.md.template` | System overview, Mermaid, layering, tables |
| 14 | `AGENTS.md` | `AGENTS.md.template` | Table of contents, task routing, golden rules |

### Template Placeholders

Templates use `{{PLACEHOLDER}}` syntax. Common placeholders:

| Placeholder | Source |
|-------------|--------|
| `{{SERVICE_NAME}}` | Repo directory name or pyproject name |
| `{{OWNER}}` | User-provided team/owner string |
| `{{TODAY}}` | Current date in YYYY-MM-DD format |
| `{{FRAMEWORK}}` | Detected web framework |
| `{{PACKAGE_MANAGER}}` | Detected package manager |

Sections marked with `<!-- GENERATE: description -->` require the agent to write contextual content based on discovery findings. Do not leave these markers in the output.

### Key Invariants

Every generated markdown file (except `PLAN_TEMPLATE.md`) must include:
```
> Last reviewed: YYYY-MM-DD
> Owner: Team / @handle
```

`AGENTS.md` must include:
- "How to Navigate Docs" table linking to every `docs/*.md`
- "Where to Start" task-routing table (fix a bug, add feature, run tests, etc.)
- Numbered "Golden Rules" (8-12 rules encoding repo invariants)
- "Sub-Module AGENTS.md Files" section if any exist

`ARCHITECTURE.md` must include:
- System Overview paragraph
- Component Mermaid diagram (graph TB)
- At least one sequence diagram for a primary endpoint
- Package layering (ASCII tree with import rules)
- "Key Runtime Components" table
- "Where to Change What" table (domain → file path)
- Dependencies tables (internal HS libs + key third-party)

## Phase 4 — Subdirectory AGENTS.md

For each major sub-package identified in Phase 1b, generate a local `AGENTS.md`:
- Title scoped to the module
- Same metadata headers
- Overview paragraph
- "Key Files" table (path → purpose)
- "How To" section (add a feature, fix a bug in this module)
- Module-specific patterns and constraints

Only create these for packages with enough complexity (3+ files, distinct domain).

## Phase 5 — Lint Script

Read the template at `templates/lint_docs.py.template` (relative to this skill's directory).
Customize `REQUIRED_FILES` and `REQUIRED_DIRS` to match what was generated.
Write to `scripts/lint_docs.py`.

## Phase 6 — Validate

```bash
cd <repo_path> && python scripts/lint_docs.py --warn
```

Fix any errors. Warnings about staleness are expected on fresh docs (dates are today).

## Phase 7 — References (Optional)

If the repo uses tools that benefit from LLM-oriented quick-reference files, create plain `.txt` files in `docs/references/`:
- `makefile-llms.txt` — Makefile target summary
- `circleci-llms.txt` — CI pipeline summary
- Other tool-specific references

These are not markdown and are exempt from metadata linting.

## Mode-Specific Notes

### Scratch Mode

- Prioritize accuracy over completeness — leave sections with `TODO: <what's needed>` rather than hallucinating.
- For `core-beliefs.md`, derive beliefs from actual code patterns (factory usage, error handling, testing conventions, etc.), not generic software principles.

### Existing Docs Mode

- Read all provided docs first before generating anything.
- Preserve valuable content from existing docs — quote or adapt, don't discard.
- Map existing content to target docs: README setup → BACKEND.md, README API → PRODUCT_SENSE.md, etc.
- Note in each generated doc where content was sourced from.
- If existing docs contradict the code, trust the code and note the discrepancy.

## Additional Resources

- For condensed examples, see [examples/agents-example.md](examples/agents-example.md) and [examples/architecture-example.md](examples/architecture-example.md)
- Templates are in [templates/](templates/) — read the specific template before generating each doc
