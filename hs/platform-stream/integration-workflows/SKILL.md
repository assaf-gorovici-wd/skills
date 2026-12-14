---
name: integration-workflows
description: >-
  Load context for the integration long-running workflows codebase before working on,
  debugging, or answering questions about it. Use when the task involves readapt,
  historical export / historical-export, setup integration / setup-integration,
  spotlight grades, long running workflow / long_running_workflow, integration workflow,
  or any related steps, factories, prerequisites, aggregation handlers, or Argo templates
  in the integration_long_running_jobs repo (and its ops-workflows Argo orchestration).
  Reads a small always-on index plus only the topic files relevant to the task
  (progressive disclosure) so context stays small.
---

# Integration Workflows Context Loader

This skill loads the knowledge base for the **integration long-running workflows** system. The KB
lives in the `integration_long_running_jobs` repo and uses progressive disclosure: a small spine
(`index.md`) that is always read, plus on-demand `topics/*.md` files. Do NOT read every file - read
the spine, then only the topic(s) the spine routes you to.

## Step 1 - locate the repo

The KB lives in the `integration_long_running_jobs` repo. Find it on the user's machine:

1. Prefer `~/hiredscore/git/integration_long_running_jobs/` if it exists.
2. Otherwise try common alternates (`~/workspace/integration_long_running_jobs/`,
   `~/git/integration_long_running_jobs/`, `~/hs/integration_long_running_jobs/`).
3. If you cannot find it, ask the user for the absolute path with a single `AskQuestion`.
4. If the repo is not cloned at all, stop and ask the user to clone
   `HiredScore/integration_long_running_jobs` and rerun.

## Step 2 - always read the spine

Read:

```
<repo>/docs/integration-kb/index.md
```

The spine contains the shared mental model (architecture, workflow types, the Argo <-> Python
coupling table, the two trigger paths, cross-repo contract, hard rules) and a **routing table**.

## Step 3 - read only the routed topics

Use the routing table in `index.md` ("If your task is X, load topics/Y.md") to read only the
matching topic file(s) from:

```
<repo>/docs/integration-kb/topics/
```

The routing table in `index.md` is the sole authority on which topics exist and when to load them -
always follow it, including any topics added after this skill was written. Topic files present at the
time of writing (snapshot, not a whitelist): `readapt.md`, `historical-export.md`,
`setup-integration.md`, `spotlight-grades.md`, `argo-templates.md`, `contracts.md`, `testing.md`,
`failure-runbook.md`. When a task spans areas (e.g. an Argo + Python change), read both relevant
topics.

## Guardrails

- Do NOT load all topic files at once - that defeats the token-saving design. Read the spine, then
  only what the routing table points to.
- The KB is the source of truth; do not restate or cache its content inside this skill. If the KB is
  missing or the path cannot be resolved, stop and tell the user rather than guessing.
- After loading the spine and the relevant topic(s), briefly confirm to the user that the context is
  loaded, then wait for instructions. Do not propose changes or ask questions yet.
