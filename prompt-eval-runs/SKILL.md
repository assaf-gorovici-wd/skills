---
name: prompt-eval-runs
description: Archiving convention for ANY prompt or LLM evaluation run in gen-ai (faithfulness judge, prompt optimization, guardrails, and any other prompt eval). Snapshot the exact prompt(s) used into each run folder so prompt progress is traceable run-over-run. Use when running, archiving, comparing, or iterating on any prompt evaluation.
---

# Prompt Evaluation Runs — Archiving Convention

Applies to every prompt/LLM evaluation effort in the repo (e.g. `app/evaluations/`, `app/scripts/prompt_optimization/`). The goal: make prompt progress traceable across runs.

## The rule

Every evaluation run gets its own folder, and that folder MUST capture the exact prompt that produced the results.

Each run folder `runNN_<id>_<description>/` contains:

- **Results**: the run's output artifacts (`.json` / `.xlsx` / `.csv` / report files).
- **Exact prompt snapshot (REQUIRED)**: a copy of the exact prompt file(s) used for that run (e.g. `app/evaluations/prompts/<task>_prompts.py`, or the candidate prompt text). Copy it verbatim into the run folder.
- **Analysis docs** (optional): failure buckets, label/model-error reviews, metrics notes.

## Why

Prompts are iterated in the working tree and are usually NOT committed once per run, so the exact wording behind a given run's numbers is lost the moment the prompt is edited again. A per-run snapshot is the only reliable record of which prompt produced which scores.

## When

Snapshot the prompt **right after a run completes and BEFORE editing the prompt for the next run**. If you pre-stage the next run's folder, drop the current prompt in immediately so it can't drift.

## Naming

`runNN_<id>_<description>/` — incrementing `runNN`, a stable lineage `<id>` shared across a comparison series, and a short `<description>` of what changed in that iteration (e.g. `run05_155913_overcall_fixes`).

## Conventions

- Never run an evaluation that calls real LLMs without explicit user permission (they cost money).
- Keep the snapshot a verbatim copy — do not summarize or trim the prompt.
- One folder per run; do not overwrite a previous run's folder.
