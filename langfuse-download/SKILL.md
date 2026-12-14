---
name: langfuse-download
description: Download traces, observations, or scores from Langfuse in the gen-ai project. Use when the user asks to download Langfuse data, build a dataset from traces, or work on app/scripts/langfuse/.
---

Scripts for downloading traces, observations, and scores from Langfuse to build or augment datasets. Located at `app/scripts/langfuse/`.

## Read-only rule (enforced)

Claude is a **read-only** consumer of Langfuse. Never run anything that creates, updates, or deletes traces, observations, scores, or datasets. Use the retrievers only:

- Allowed: `get_trace_retriever_for_scripts()`, `get_observation_retriever_for_scripts()`, `get_score_retriever_for_scripts()`, and the `download_*` scripts.
- Forbidden: `get_trace_logger_for_scripts()` and any `TraceLogger` write (`create_trace`, `update_trace`, `create_span`, `create_generation`, `update_score`, `delete_session_by_id`, `delete_session_traces`), direct `langfuse.api.*.create/update/delete`, and mutating HTTP calls to the Langfuse API.

A `PreToolUse` hook (`.claude/hooks/langfuse_readonly_guard.py`, wired in `.claude/settings.json`) blocks these at the Bash layer. Editing tracing code is still fine — only execution is gated. If a write is genuinely needed, ask the user to run it themselves.

## PII masking (required)

Langfuse traces are production data: candidate and employee names, emails, phone numbers, addresses, and free-text conversation content. **Every CSV derived from a trace must be masked before it lands anywhere that can be committed**, and raw trace content must never be pasted into chat output, logs, commit messages, or PR descriptions.

- Export with `await export_csv_with_mapping(...)`. It masks the CSV, runs the verifier, drops rows it cannot clear, deletes the CSV outright if masking fails, and stamps `app/scripts/pii/pii_masked_csvs.json`.
- `export_csv_with_mapping_without_masking_PII(...)` and the `--no-mask-pii` flag on `download_augmentation_data.py` produce **unmasked** output. Do not reach for them on your own — only when the user explicitly asks, and the result stays out of the repo.
- `include_columns` restricts masking to the listed columns; anything else is exported verbatim. Prefer `exclude_columns` unless you are certain no other column can carry PII.
- The `pii-csv-masking` pre-commit hook (`scripts.pii.check_pii_masked`) verifies each staged CSV against the manifest. Never bypass it with `--no-verify`. A synthetic or already-safe CSV is stamped with `uv run python -m scripts.pii.update_masked_csvs <path.csv>`, not by skipping the hook.

### DROP vs REVIEW (ask the user)

When the verifier flags a row (an entity conflict, an LLM/logprob call, or a verification error it cannot clear), it is remediated by one of two policies. A flagged row is never silently approved. **Before exporting, explain both options to the user and let them choose:**

- `DROP` (default) — the flagged row is omitted entirely. Output stays fully masked and **committable**. This is what `export_csv_with_mapping(...)` uses out of the box.
- `REVIEW` — the flagged row is reverted to the **original text (re-exposing real PII)** and tagged via `pii_verification_status` / `pii_verification_reason` for a human to correct. REVIEW output contains real PII and must **not** be committed or pasted anywhere in the repo, chat, logs, or PR.

Default to `DROP` unless the user explicitly wants to review/salvage flagged rows. To run `REVIEW`, call `process_csv(masker, in_path, out_path, policy=RemediationPolicy.REVIEW)` directly (`from providers.pii.pii_verifier import process_csv, RemediationPolicy`) and keep the result out of the repo.

Full details: `app/scripts/pii/README.md`.

## Running

From `app/` with the venv activated. Uses `app/.env.scripts` for Langfuse credentials.

```bash
cd app
source .venv/bin/activate

# Run any download script as a module
python -m scripts.langfuse.download_last_x_traces
python -m scripts.langfuse.<script_name>
```

Not every script here is a downloader. `generate_augmentation_sensitive_script.py` calls real LLMs and **writes** new observations back to Langfuse — it is blocked by the guard and must be run by the user.

## Key Utilities (`app/scripts/langfuse/base_scripts/download_from_langfuse.py`)

- `get_trace_retriever_for_scripts()` — creates a `TraceRetriever` using credentials from `.env.scripts`
- `await export_csv_with_mapping(traces, filename, trace_to_dict_mapping)` — async; exports traces to CSV with PII masking (call inside an async function, or wrap in `asyncio.run(...)`). This is the only export path that is safe by default — see [PII masking](#pii-masking-required).

## Trace Mappings

Mapping functions (trace → dict row) live in `app/scripts/langfuse/trace_mappings.py`. Each script imports the relevant mapping for its use case.

**When adding a new service**: add a mapping function to `trace_mappings.py`, then create a new download script that uses it. A mapping decides which trace fields reach the CSV, so keep it to the columns the dataset actually needs and route the export through `export_csv_with_mapping`.

## Querying

Use `FetchTracesQuery` from `core_types.logging.langfuse_queries` to filter by trace name, timestamp, tags, etc.:

```python
from core_types.logging.langfuse_queries import FetchTracesQuery
from datetime import datetime, timedelta

query = FetchTracesQuery(
    name="Contextual Q&A",
    from_timestamp=datetime.now() - timedelta(days=1),
)
traces = await trace_retriever.get_traces_with_observations(query=query, limit=100)
```
