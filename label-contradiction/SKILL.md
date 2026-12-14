---
name: label-contradiction
description: Find label contradictions in a dataset using the gen-ai label contradiction finder. Use when the user asks to audit a dataset for contradictions, mislabels, or near-duplicate conflicts.
---

Detects near-duplicate samples with conflicting labels in a labeled CSV dataset. Uses sentence embeddings + KNN similarity. Useful for dataset quality audits before fine-tuning or evaluation.

Located at `app/scripts/label_contradiction_finder/`.

## Input

CSV or TSV file with `input` and `label` columns.

## Running

From `app/` with the venv activated. Uses `app/.env.scripts`.

```bash
cd app
source .venv/bin/activate

# Basic usage
python -m scripts.label_contradiction_finder.main path/to/dataset.csv

# With options
python -m scripts.label_contradiction_finder.main path/to/dataset.csv \
  --output contradiction_pairs_ranked.csv \
  --embedding-model <sentence-transformer-model-name> \
  --tau-pair 0.92 \
  --tau-knn 0.82
```

## Key Options

- `--tau-pair` — minimum cosine similarity to consider two samples near-duplicates (default: 0.92). Lower = more pairs found, more noise.
- `--tau-knn` — cosine similarity threshold for KNN reliability neighbors (default: 0.82).
- `--embedding-model` — sentence-transformer model name used for embedding.

## Output

A ranked CSV of contradiction pairs. Higher-ranked pairs are more likely to be genuine label errors.
