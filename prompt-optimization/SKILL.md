---
name: prompt-optimization
description: Run or modify the prompt optimization pipeline in gen-ai. Use when the user asks to optimize a prompt, run the prompt optimizer, or work on app/scripts/prompt_optimization/.
---

Evolutionary prompt optimizer under `app/scripts/prompt_optimization/`. Uses a Critic-Architect pipeline (mutation + crossover phases) on labeled CSV datasets to find a Pareto-optimal prompt for a classification task.

## Key Concepts

- **`TaskDefinition`** — defines the task: labels, prompt template, column mappings
- **`ClassifierProtocol`** — pluggable LLM classifier (e.g. `Gemma27Classifier`)
- **Mutation loop** — Critic evaluates failures → Architect proposes improved prompts
- **Crossover loop** — combines top candidates from the Pareto pool
- **Holdout evaluation** — final scoring on a held-out split

Entry point: `app/scripts/prompt_optimization/orchestrator.py` (`PipelineConfig` + `run_pipeline()`).

## Running

All commands run from the `app/` directory with the venv activated. Uses `app/.env.scripts`.

```bash
cd app
source .venv/bin/activate

python -c "
import asyncio
from scripts.prompt_optimization.orchestrator import run_pipeline, PipelineConfig
# Build a PipelineConfig and call asyncio.run(run_pipeline(config))
"
```

## Input Data

Labeled CSV with at minimum an `id`, `input`, and `label` column. Column names are configurable via `PipelineConfig.column_names`.

## Output

Best prompt candidates ranked by Pareto score, plus a holdout evaluation report.
