---
name: refine-sample
description: Run the refine synthetic data generation pipeline on a single sample. Use when the user shares a single conversation example and wants to generate a ground-truth refine query for it.
---

Run the refine synthetic data generation pipeline on a single sample provided by the user.

## What this does

Generates a standalone refine query (ground-truth) for a single conversation sample, checks it against the retrieval provider to validate the expected intent, and prints the result.

## Input format

The user may provide the sample in one of two ways:

1. **Output CSV row** (already processed, with readable messages):
   ```
   <id>    "ASSISTANT: ... USER: <last_message>"    <last_message>    <expected_intent>    ...
   ```

2. **Raw conversation** with explicit messages and an expected intent.

## Steps

### 1. Parse the sample

Extract from the user's input:
- `id` — the row identifier (e.g. `retrieval_0004`)
- `messages` — the full conversation (as ASSISTANT/USER turns)
- `last_user_message` — the final USER message
- `expected_intent` — the expected intent(s), comma-separated

### 2. Build the input CSV

Write a temporary CSV to `/tmp/refine_input_<id>.csv` with the `messages` column as a JSON array of `{"role": ..., "content": ...}` objects and an `expected_intent` column.

Example:
```csv
id,messages,expected_intent
retrieval_0004,"[{""role"": ""assistant"", ""content"": ""...""},  {""role"": ""user"", ""content"": ""are there any more""}]",Recruiting_Interview_Issues
```

### 3. Run the pipeline

```bash
cd /Users/niv.vaknin/Paradox/gen-ai/app && uv run python -m scripts.synthetic_data_generation.refine.pipeline \
  --input-csv /tmp/refine_input_<id>.csv \
  --output-csv /tmp/refine_output_<id>.csv \
  --intent-kb scripts/synthetic_data_generation/refine/Intent_Knowledge_Base.csv \
  --k 3 \
  --max-attempts 2 \
  --concurrency 1
```

### 4. Print the result

Read `/tmp/refine_output_<id>.csv` and display a clean summary table:

| Field | Value |
|-------|-------|
| id | ... |
| last_user_message | ... |
| expected_intents | ... |
| ground_truth_refine | ... |
| ground_truth_intent | ... |
| attempts | ... |
| success | ... |

## Notes

- The Intent Knowledge Base is at `app/scripts/synthetic_data_generation/refine/Intent_Knowledge_Base.csv`
- The pipeline calls real LLM APIs (AWS Bedrock) and the retrieval API — it takes ~10s per sample
- `success: True` means the generated refine query retrieved the expected intent
- `success: False` means all attempts failed to match the expected intent
