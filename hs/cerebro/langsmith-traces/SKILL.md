---
name: langsmith-traces
description: Fetch and analyze LangSmith traces and threads from cloud. Use when the user wants to investigate a LangSmith trace, debug an agent run, inspect a thread, fetch recent traces from a project, or analyze LLM performance in LangSmith.
---

# LangSmith Trace Investigation

**User request:** $ARGUMENTS

## Parsing LangSmith URLs (ALWAYS do this first)

When the user provides a LangSmith URL, **always parse it before doing anything else**. LangSmith URLs contain the org ID, project UUID, trace ID, and optionally a run ID:

```
https://<host>/o/<ORG_ID>/projects/p/<PROJECT_UUID>?...&peek=<RUN_ID>&peeked_trace=<TRACE_ID>
```

Extract these components using:

```bash
python3 -c "
from urllib.parse import urlparse, parse_qs
url = '$ARGUMENTS'
parts = urlparse(url)
path = parts.path.strip('/').split('/')
qs = parse_qs(parts.query)
org_id = path[path.index('o') + 1] if 'o' in path else None
project_uuid = path[path.index('p') + 1] if 'p' in path else None
trace_id = qs.get('peeked_trace', [None])[0]
run_id = qs.get('peek', [None])[0]
print(f'Host: {parts.hostname}')
print(f'Org ID: {org_id}')
print(f'Project UUID: {project_uuid}')
print(f'Trace ID: {trace_id}')
print(f'Run ID: {run_id}')
"
```

**The org ID is critical.** A single LangSmith instance can host multiple orgs. Your API key may belong to a different org than the one in the URL. To access cross-org data, you **must** include the `x-tenant-id` header in all API requests:

```
-H "x-tenant-id: <ORG_ID>"
```

**Always include `x-tenant-id` when you have an org ID from the URL.** This is the single most common reason for 404s when fetching traces.

## Prerequisites

The CLI tool `langsmith-fetch` must be installed (`pip install langsmith-fetch`).

All configuration lives in `~/.langsmith-cli/config.yaml`. Edit it directly or use `langsmith-fetch config show` to view current values.

A minimal config looks like:

```yaml
api-key: lsv2_pt_...
base-url: https://api.smith.langchain.com
```

For self-hosted LangSmith instances, set `base-url` to your instance's API URL.

## Switching workspaces (e.g. preprod / production)

Workspace credentials are stored in `~/.langsmith-cli/workspaces.yaml`. The API key determines which workspace you're in — same base URL, different keys = different workspaces.

**When the user mentions a workspace by name** (e.g. "search in preprod", "check production traces"), switch to it automatically by running:

```bash
python3 -c "
import yaml
ws = yaml.safe_load(open('$HOME/.langsmith-cli/workspaces.yaml'))['WORKSPACE_NAME']
cfg = yaml.safe_load(open('$HOME/.langsmith-cli/config.yaml'))
cfg['api-key'] = ws['api-key']
cfg['base-url'] = ws['base-url']
cfg.pop('project-name', None)
cfg.pop('project-uuid', None)
yaml.dump(cfg, open('$HOME/.langsmith-cli/config.yaml', 'w'), default_flow_style=False)
print(f'Switched to WORKSPACE_NAME')
"
```

Replace `WORKSPACE_NAME` with the target workspace (e.g. `production`, `preprod`). This clears the cached project so the next command picks up projects from the new workspace.

**Auto-detect workspace from URL hostname:** When the user provides a LangSmith URL, match the hostname against workspace `base-url` values in `~/.langsmith-cli/workspaces.yaml` to automatically select the right workspace. Matching rules:

1. **Exact match first** — compare URL hostname against each workspace's `base-url` hostname.
2. **Fuzzy match if no exact hit** — strip common infra prefixes/suffixes (e.g. `nlb-`, `-nlb`, load balancer segments) and compare the distinctive parts. For example, `langsmith-shared-nlb-us-east-1.omcomcom.com` should match `langsmith-shared-us-east-1.omcomcom.com`.
3. **If no match at all** — use the URL's base as `base-url` directly (the URL the user gave you is the real endpoint), switch the API key to the closest workspace, and warn the user that you're using an unrecognized host so they can update `workspaces.yaml`.

If multiple workspaces share the same host (different orgs on the same instance), pick any — the `x-tenant-id` header handles org routing.

**Important behavior:**

- Always switch workspace **before** running any fetch commands when the user requests a different workspace
- If the user doesn't specify a workspace and it's ambiguous, ask which one they want
- If the user says "now check prod" after a preprod search, switch immediately — no need to confirm again
- After switching, you must also use the `LANGSMITH_ENDPOINT` workaround below when running commands

**Check which workspace is active:**

```bash
langsmith-fetch config show
```

**Adding a new workspace:** Edit `~/.langsmith-cli/workspaces.yaml` and add a new entry with `api-key` and `base-url`.

**Known bug (self-hosted instances):** The CLI has a bug where some internal LangSmith SDK calls ignore the `base-url` config and default to `api.smith.langchain.com`. Always prefix fetch commands with:

```bash
LANGSMITH_ENDPOINT=$(grep 'base-url' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
  langsmith-fetch <command>
```

## Working with multiple projects

The CLI stores one default project in config. Override per-command using either:

- `LANGSMITH_PROJECT=<project-name>` env var prefix (resolves name → UUID automatically)
- `--project-uuid <uuid>` flag (skips name resolution)

**Set a default project** (edit `~/.langsmith-cli/config.yaml` directly):

```yaml
project-name: my-project
project-uuid: xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

**View current config (including default project):**

```bash
langsmith-fetch config show
```

When the user doesn't specify a project, always ask which one they want. If they're unsure, check the config with `langsmith-fetch config show` to see what's configured as default.

**List all available projects** (no built-in command — use the API directly). Include `-H "x-tenant-id: <ORG_ID>"` when you have an org ID from a URL:

```bash
API_KEY=$(grep 'api-key' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
BASE_URL=$(grep 'base-url' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
&& curl -s -H "x-api-key: $API_KEY" -H "x-tenant-id: <ORG_ID>" "$BASE_URL/sessions?limit=100&offset=0" \
| python3 -c "
import sys, json
for p in sorted(json.load(sys.stdin), key=lambda x: x.get('name','')):
    print(f\"{p['name']:40s} {p['id']}\")
"
```

## Fetching traces

**Specific trace by ID:**

```bash
langsmith-fetch trace <trace-id>
```

**Recent traces from a project (bulk — recommended):**

```bash
LANGSMITH_PROJECT=<project-name> langsmith-fetch traces ./tmp-traces --limit 10
```

**Override project by UUID instead of name:**

```bash
langsmith-fetch traces ./tmp-traces --limit 10 --project-uuid <uuid>
```

**Filter by time:**

```bash
LANGSMITH_PROJECT=<project-name> langsmith-fetch traces ./tmp-traces --limit 20 --last-n-minutes 60
```

**Include metadata and feedback:**

```bash
LANGSMITH_PROJECT=<project-name> langsmith-fetch traces ./tmp-traces --limit 10 --include-metadata --include-feedback
```

## Fetching threads

**Specific thread by ID:**

```bash
langsmith-fetch thread <thread-id>
```

**Recent threads from a project:**

```bash
LANGSMITH_PROJECT=<project-name> langsmith-fetch threads ./tmp-threads --limit 10
```

## Output formats

| Flag              | Description                     |
| ----------------- | ------------------------------- |
| `--format pretty` | Human-readable (default)        |
| `--format json`   | Pretty-printed JSON             |
| `--format raw`    | Compact JSON for piping to `jq` |

## Searching for traces (no trace ID given)

When debugging a bug report that doesn't include a trace ID, use this systematic approach:

**IMPORTANT API note:** The `session` parameter in `/runs/query` must be a **list** of project UUIDs, not a single string:

- Correct: `"session": ["<project-uuid>"]`
- Wrong: `"session": "<project-uuid>"` (returns 422)

### Step 1: Scan projects for recent activity

Include `x-tenant-id` header when you have an org ID from a URL. Set `org_id` to the extracted value or empty string.

```python
import os, json, requests

cfg_text = open(os.path.expanduser("~/.langsmith-cli/config.yaml")).read()
api_key = [
    l.split(": ")[1].strip() for l in cfg_text.splitlines() if l.startswith("api-key")
][0]
base_url = [
    l.split(": ")[1].strip() for l in cfg_text.splitlines() if l.startswith("base-url")
][0]
org_id = os.environ.get("LANGSMITH_ORG_ID", "")  # set from URL parsing
headers = {"x-api-key": api_key, "Content-Type": "application/json"}
if org_id:
    headers["x-tenant-id"] = org_id

projects = requests.get(f"{base_url}/sessions?limit=100", headers=headers).json()
for p in projects:
    if ":" in p.get("name", ""):
        continue
    resp = requests.post(
        f"{base_url}/runs/query",
        headers=headers,
        json={"session": [p["id"]], "limit": 1, "filter": "eq(is_root, true)"},
    )
    runs = resp.json().get("runs", []) if isinstance(resp.json(), dict) else resp.json()
    if runs:
        print(f"  ACTIVE  {p['name']:40s} last={runs[0].get('start_time', '?')[:19]}")
```

### Step 2: Search within likely projects

Use the `search()` filter for name/content matching, and time filters to narrow down. Reuse the `headers` dict from Step 1 (includes `x-tenant-id` when applicable):

```python
# Search by keyword in run name
resp = requests.post(
    f"{base_url}/runs/query",
    headers=headers,
    json={
        "session": ["<project-uuid>"],
        "limit": 20,
        "filter": 'and(eq(is_root, true), search("<keyword>"))',
    },
)

# Filter by time range
from datetime import datetime, timedelta, timezone

since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
resp = requests.post(
    f"{base_url}/runs/query",
    headers=headers,
    json={
        "session": ["<project-uuid>"],
        "limit": 20,
        "filter": f'and(eq(is_root, true), gte(start_time, "{since}"))',
    },
)
```

### Step 3: Inspect run inputs to find user info

User identifiers (emails, account IDs) are typically in run **inputs**, not metadata. Fetch runs and check:

```python
runs = resp.json().get("runs", []) if isinstance(resp.json(), dict) else resp.json()
for r in runs:
    inputs = r.get("inputs", {})
    # Common fields that identify users/accounts
    account = inputs.get("account_id", inputs.get("input", {}).get("account_id", ""))
    email = json.dumps(inputs)  # search for email in full input
    if "<search-term>" in email.lower():
        print(f"  MATCH: {r['id'][:12]} name={r.get('name', '?')[:50]}")
```

### Search strategy when you have a bug report

1. **Identify the workspace** — UAT/staging bugs are usually in `preprod`, production bugs in `production`
2. **Identify likely projects** — match the feature area to project names (e.g. succession planning → `ca-*` projects, hiring navigator → `hn-*`)
3. **Scan for activity** — run Step 1 to see which projects have recent runs
4. **Time-filter** — narrow by when the bug was reported
5. **Keyword search** — use `search()` with account name, feature keywords, or run name patterns
6. **Input inspection** — check run inputs for user emails, account IDs, or other identifying data
7. **If still not found** — try the other workspace, or ask the user for more details (trace ID, thread ID, approximate time)

## Deep trace analysis (run tree)

The CLI's `trace` and `traces` commands only return conversation messages. For real debugging, you need the **full run tree** with per-node timings, token counts, and parent-child relationships. Use the LangSmith API directly:

**Fetch all runs in a trace** (include `x-tenant-id` when you have an org ID):

```bash
API_KEY=$(grep 'api-key' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
BASE_URL=$(grep 'base-url' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
&& curl -s -X POST -H "x-api-key: $API_KEY" -H "x-tenant-id: <ORG_ID>" -H "Content-Type: application/json" \
  -d '{"trace": "<trace-id>", "limit": 100}' \
  "$BASE_URL/runs/query" | python3 -c "
import sys, json
from datetime import datetime
runs = json.loads(sys.stdin.read(), strict=False).get('runs', []) or json.loads(open('/dev/stdin').read(), strict=False)
if isinstance(runs, dict): runs = runs.get('runs', [])
for r in sorted(runs, key=lambda x: x.get('start_time', '')):
    name = r.get('name', '?')
    run_type = r.get('run_type', '?')
    status = r.get('status', '?')
    dur = ''
    if r.get('start_time') and r.get('end_time'):
        s = datetime.fromisoformat(r['start_time'].replace('Z','+00:00').replace('+00:00',''))
        e = datetime.fromisoformat(r['end_time'].replace('Z','+00:00').replace('+00:00',''))
        dur = f'{(e-s).total_seconds():.1f}s'
    tok_in = r.get('prompt_tokens') or 0
    tok_out = r.get('completion_tokens') or 0
    parent = r.get('parent_run_id', '')[:8] if r.get('parent_run_id') else 'ROOT'
    rid = r.get('id', '')[:8]
    depth = '  ' if parent != 'ROOT' else ''
    print(f'{depth}{name:45s} {run_type:10s} {dur:>8s}  tokens:{tok_in:>6}/{tok_out:<5} [{status}] id={rid} parent={parent}')
"
```

**Fetch inputs/outputs of a specific run** (for inspecting prompts/responses):

```bash
API_KEY=$(grep 'api-key' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
BASE_URL=$(grep 'base-url' ~/.langsmith-cli/config.yaml | awk '{print $2}') \
&& curl -s -H "x-api-key: $API_KEY" -H "x-tenant-id: <ORG_ID>" "$BASE_URL/runs/<run-id>" | python3 -m json.tool
```

## DuckDB analytics (recommended for multi-trace analysis)

For analyzing more than 1-2 traces, load all run trees into a local DuckDB database. This enables SQL-based cross-trace analytics, JSON-level searching inside run inputs/outputs, and instant statistical profiling — all without repeated API calls.

**Requires:** `pip install duckdb`

### Loading traces into DuckDB

After fetching traces with the CLI, run this to fetch all run trees and load them into DuckDB. The loader is **incremental** — re-running with the same traces refreshes their data; new traces are added alongside existing ones.

```python
import json, os, duckdb, requests

cfg_text = open(os.path.expanduser("~/.langsmith-cli/config.yaml")).read()
api_key = [
    l.split(": ")[1].strip() for l in cfg_text.splitlines() if l.startswith("api-key")
][0]
base_url = [
    l.split(": ")[1].strip() for l in cfg_text.splitlines() if l.startswith("base-url")
][0]

trace_dir = "./tmp-traces"
trace_ids = [
    f.replace(".json", "") for f in os.listdir(trace_dir) if f.endswith(".json")
]

org_id = os.environ.get("LANGSMITH_ORG_ID", "")
headers = {"x-api-key": api_key, "Content-Type": "application/json"}
if org_id:
    headers["x-tenant-id"] = org_id

all_rows = []
for tid in trace_ids:
    resp = requests.post(
        f"{base_url}/runs/query", headers=headers, json={"trace": tid, "limit": 100}
    )
    runs = resp.json() if isinstance(resp.json(), list) else resp.json().get("runs", [])
    for r in runs:
        all_rows.append(
            (
                tid,
                r.get("id", ""),
                r.get("parent_run_id"),
                r.get("name", ""),
                r.get("run_type", ""),
                r.get("status", ""),
                r.get("start_time", ""),
                r.get("end_time", ""),
                r.get("prompt_tokens") or 0,
                r.get("completion_tokens") or 0,
                (r.get("prompt_tokens") or 0) + (r.get("completion_tokens") or 0),
                json.dumps(r.get("inputs", {}), default=str)
                if r.get("inputs")
                else "{}",
                json.dumps(r.get("outputs", {}), default=str)
                if r.get("outputs")
                else "{}",
                (r.get("error") or "")[:2000],
                json.dumps(r.get("tags", [])),
                json.dumps(r.get("feedback_stats", {}))
                if r.get("feedback_stats")
                else "{}",
            )
        )

db = duckdb.connect("/tmp/langsmith_traces.duckdb")
db.execute("""CREATE TABLE IF NOT EXISTS runs (
    trace_id VARCHAR, run_id VARCHAR, parent_run_id VARCHAR,
    name VARCHAR, run_type VARCHAR, status VARCHAR,
    start_time VARCHAR, end_time VARCHAR,
    prompt_tokens INTEGER, completion_tokens INTEGER, total_tokens INTEGER,
    inputs_json VARCHAR, outputs_json VARCHAR, error VARCHAR,
    tags_json VARCHAR, feedback_json VARCHAR
)""")

existing = tuple(trace_ids)
if existing:
    placeholders = ",".join(["?"] * len(existing))
    db.execute(f"DELETE FROM runs WHERE trace_id IN ({placeholders})", existing)

db.executemany("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", all_rows)

db.execute("""CREATE OR REPLACE VIEW runs_v AS
SELECT *,
    TRY_CAST(start_time AS TIMESTAMP) AS start_ts,
    TRY_CAST(end_time AS TIMESTAMP) AS end_ts,
    ROUND(EPOCH(TRY_CAST(end_time AS TIMESTAMP) - TRY_CAST(start_time AS TIMESTAMP)), 3) AS duration_s,
    LENGTH(inputs_json) AS input_size_chars,
    LENGTH(outputs_json) AS output_size_chars
FROM runs
""")

print(
    f"Loaded {len(all_rows)} runs from {len(trace_ids)} traces "
    f"(total in DB: {db.execute('SELECT COUNT(*) FROM runs').fetchone()[0]})"
)
db.close()
```

Adapt `trace_dir` to match the output directory used in the fetch step.

### Querying

Once loaded, open the DB and query. **Always use the `runs_v` view** for computed columns (timestamps, duration, sizes):

```python
import duckdb

db = duckdb.connect("/tmp/langsmith_traces.duckdb", read_only=True)
```

### Quick triage with SUMMARIZE

```sql
SUMMARIZE SELECT duration_s, prompt_tokens, completion_tokens, total_tokens,
    input_size_chars, output_size_chars FROM runs_v;
```

### Pre-built analysis views

Create these views once after loading:

```sql
CREATE OR REPLACE VIEW triage AS
SELECT trace_id[:12] AS trace, COUNT(*) AS runs,
    COUNT(*) FILTER (WHERE status = 'error') AS errors,
    ROUND(MAX(duration_s), 1) AS total_s,
    SUM(prompt_tokens) AS prompt_tok, SUM(completion_tokens) AS compl_tok,
    COUNT(*) FILTER (WHERE run_type = 'llm') AS llm_calls,
    SUM(input_size_chars) FILTER (WHERE run_type = 'tool') AS tool_input_chars,
    SUM(output_size_chars) FILTER (WHERE run_type = 'tool') AS tool_output_chars
FROM runs_v WHERE parent_run_id IS NOT NULL
GROUP BY trace_id ORDER BY total_s DESC;

CREATE OR REPLACE VIEW slow_nodes AS
SELECT name, run_type, COUNT(*) AS n,
    ROUND(AVG(duration_s), 1) AS avg_s, ROUND(MAX(duration_s), 1) AS max_s,
    ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY duration_s), 1) AS p95_s,
    ROUND(SUM(duration_s), 1) AS sum_s, SUM(prompt_tokens) AS prompt_tok
FROM runs_v WHERE parent_run_id IS NOT NULL
GROUP BY name, run_type HAVING COUNT(*) >= 2
ORDER BY sum_s DESC;

CREATE OR REPLACE VIEW error_hotspots AS
SELECT name, COUNT(*) AS total_calls,
    COUNT(*) FILTER (WHERE status = 'error') AS errors,
    ROUND(100.0 * COUNT(*) FILTER (WHERE status = 'error') / COUNT(*), 0) AS error_pct,
    LEFT(MAX(error), 120) AS sample_error
FROM runs_v WHERE parent_run_id IS NOT NULL
GROUP BY name HAVING COUNT(*) FILTER (WHERE status = 'error') > 0
ORDER BY errors DESC;
```

### Trace tree macro

```sql
CREATE OR REPLACE MACRO trace_tree(tid) AS TABLE
SELECT
    CASE WHEN parent_run_id IS NULL THEN '' ELSE '  ' END AS depth,
    name, run_type,
    COALESCE(ROUND(duration_s, 1)::VARCHAR, 'pending') AS dur_s,
    prompt_tokens AS p_tok, completion_tokens AS c_tok,
    status, run_id[:8] AS id,
    COALESCE(parent_run_id[:8], 'ROOT') AS parent
FROM runs_v
WHERE trace_id = tid
ORDER BY start_ts;
```

### Useful queries

**Token growth per ReAct loop iteration:**

```sql
SELECT trace_id[:12] AS trace,
    ROW_NUMBER() OVER (PARTITION BY trace_id ORDER BY start_ts) AS step,
    name, prompt_tokens AS prompt_tok,
    prompt_tokens - LAG(prompt_tokens) OVER (PARTITION BY trace_id ORDER BY start_ts) AS delta,
    ROUND(duration_s, 1) AS dur_s
FROM runs_v WHERE run_type = 'llm' AND prompt_tokens > 1000
ORDER BY trace_id, start_ts
```

**Tool output sizes (context bloat detection):**

```sql
SELECT name, COUNT(*) AS calls,
    ROUND(AVG(output_size_chars)) AS avg_out_chars,
    MAX(output_size_chars) AS max_out_chars,
    ROUND(AVG(duration_s), 1) AS avg_dur_s
FROM runs_v WHERE run_type = 'tool' AND parent_run_id IS NOT NULL
GROUP BY name ORDER BY avg_out_chars DESC LIMIT 10
```

**Cost estimation (adjust pricing per model):**

```sql
SELECT trace_id[:12] AS trace,
    SUM(prompt_tokens) AS prompt_tok, SUM(completion_tokens) AS compl_tok,
    ROUND(SUM(prompt_tokens) * 3.0 / 1e6 + SUM(completion_tokens) * 15.0 / 1e6, 4) AS total_cost_usd
FROM runs_v WHERE run_type = 'llm'
GROUP BY trace_id ORDER BY total_cost_usd DESC
```

**Duration distribution per node:**

```sql
SELECT name, run_type, COUNT(*) AS n,
    ROUND(MIN(duration_s), 1) AS min_s,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY duration_s), 1) AS median_s,
    ROUND(MAX(duration_s), 1) AS max_s,
    ROUND(MAX(duration_s) - MIN(duration_s), 1) AS spread_s
FROM runs_v WHERE parent_run_id IS NOT NULL AND duration_s IS NOT NULL
GROUP BY name, run_type HAVING COUNT(*) >= 3
ORDER BY spread_s DESC LIMIT 10
```

### Searching inside run inputs/outputs

**Find runs by account ID or user identifier:**

```sql
SELECT trace_id[:12] AS trace, run_id[:12] AS run, name,
    json_extract_string(inputs_json, '$.account_id') AS account_id
FROM runs
WHERE inputs_json ILIKE '%search_term%'
ORDER BY start_time DESC
```

**Extract specific fields from tool call inputs:**

```sql
SELECT name,
    json_extract_string(inputs_json, '$.bot_name') AS bot_name,
    LEFT(json_extract_string(inputs_json, '$.message'), 100) AS message,
    status, LEFT(error, 80) AS error
FROM runs
WHERE run_type = 'tool' AND name = 'send_teams_message_tool'
```

**Find runs whose outputs contain a keyword:**

```sql
SELECT trace_id[:12] AS trace, name, run_type, status,
    LEFT(outputs_json, 200) AS output_preview
FROM runs
WHERE outputs_json ILIKE '%error%' OR outputs_json ILIKE '%exception%'
ORDER BY start_time DESC
```

### Exporting results

```sql
-- CSV for sharing in Jira/Slack
COPY (SELECT * FROM triage) TO '/tmp/trace_triage.csv' (HEADER, DELIMITER ',');

-- Parquet for archival
COPY (SELECT * FROM runs) TO '/tmp/langsmith_runs.parquet' (FORMAT parquet, COMPRESSION zstd);

-- Single trace tree
COPY (FROM trace_tree('TRACE_ID_HERE')) TO '/tmp/trace_tree.csv' (HEADER, DELIMITER ',');

-- Re-import a Parquet archive
CREATE TABLE runs AS SELECT * FROM read_parquet('/tmp/langsmith_runs.parquet');
```

## Workflow for trace investigation

1. **Parse the URL first** (if the user provided one) — extract org ID, project UUID, trace ID, and run ID using the "Parsing LangSmith URLs" section. The org ID is needed for all subsequent API calls.
2. **Select workspace** — match the URL hostname against `~/.langsmith-cli/workspaces.yaml` base URLs. If the user mentions a workspace by name (e.g. "in preprod", "UAT bug" → preprod), switch to it. If ambiguous, ask.
3. **Include `x-tenant-id` in all API calls** — use the org ID from step 1. This is required when the trace belongs to a different org than the API key's default org on the same LangSmith instance.
4. **Find the traces:**
   - If you have a trace/thread ID from the URL → go directly to step 5
   - If not → use the "Searching for traces" section: scan projects, filter by time/keywords, inspect inputs
5. **Fetch & load:** Fetch traces with `--include-metadata`, then load run trees into DuckDB (see "Loading traces into DuckDB"). Set `LANGSMITH_ORG_ID` env var for the DuckDB loader.
6. **Create views & macros:** Run the pre-built views (`triage`, `slow_nodes`, `error_hotspots`) and the `trace_tree` macro — these persist and enable fast querying for the rest of the session
7. **Triage:** Run `SUMMARIZE` for a statistical overview, then `SELECT * FROM triage` to identify outlier traces (slowest, most errors, highest token usage)
8. **Cross-trace patterns:** Query `slow_nodes`, `error_hotspots`, and the token-growth/cost-estimation queries to find systemic issues
9. **Deep dive:** Use `trace_tree('...')` for specific traces, and `json_extract_string()` on `inputs_json`/`outputs_json` to inspect exact prompts, tool arguments, and responses
10. **Export & share:** Export findings to CSV for Jira tickets or Parquet for archival
11. Summarize findings with actionable optimization suggestions

## Analysis checklist

When analyzing traces, always report on:

- **Total duration** and where time is spent (which nodes are slowest)
- **Token usage** per LLM call — look for prompt token growth across sequential calls (ReAct loops accumulate context)
- **Input/output ratio** — high prompt_tokens vs low completion_tokens suggests bloated prompts or excessive context
- **Tool output sizes** — large tool results get re-sent in every subsequent LLM call
- **Sequential vs parallel** — check for runs with overlapping time windows; flag sequential chains that could be parallelized
- **Number of LLM round-trips** — each round-trip adds latency; fewer calls with better prompts is often faster
- **Tool call durations** — external API calls (enrichment, saving, sending messages) can be slow
- **Error/retry patterns** — look for `error` status runs or repeated calls to the same node
- **Cost estimation** — calculate per-trace cost based on model pricing
- **Run inputs/outputs** — use JSON search to inspect exact tool arguments, LLM prompts, and response content without leaving SQL
- **Duration variance** — nodes with high spread between min and max duration indicate flaky dependencies

## Notes

- **Always parse the URL first** to extract org ID, project UUID, trace ID, and run ID
- **Always include `x-tenant-id: <org-id>`** in API requests when you have an org ID — this is the #1 cause of 404s on self-hosted multi-org instances
- Workspace switching is automatic — the user just says "preprod" or "production" and you handle the config swap. When a URL is provided, auto-detect workspace from the hostname.
- Project can be overridden per-command via `LANGSMITH_PROJECT=<name>` env var or `--project-uuid <uuid>` flag
- Always use `LANGSMITH_ENDPOINT` prefix on self-hosted instances (see known bug above)
- The CLI `trace`/`traces` commands return messages only — always use the run-tree API query or DuckDB for debugging
- Token usage is under `metadata.token_usage` in CLI output, and in `prompt_tokens`/`completion_tokens` fields in the API
- Threads contain multiple traces (one per conversation turn)
- DuckDB DB persists at `/tmp/langsmith_traces.duckdb` — reuse across the session
