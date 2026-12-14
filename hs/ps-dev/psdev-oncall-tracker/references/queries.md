# Groundcover gcQL Queries for PS Dev Oncall Tracker

All queries use `query_logs` from the Groundcover MCP (`user-groundcover`). Time range is controlled via the `period` parameter, **not** in the query itself.

Set `period` based on the user's chosen time window (e.g. `PT24H` for last 24 hours).

## §0 Multi-backend scan loop

Default scope scans **four** backends (see [environments.md](environments.md)):

1. `prod-us-east-1` → `env=production`, `region=us`
2. `preprod-us-east-1` → `env=preprod`, `region=us`
3. `prod-eu-central-1` → `env=production`, `region=eu`
4. `preprod-eu-central-1` → `env=preprod`, `region=eu`

For each backend: switch Groundcover MCP, run §1–§6, tag results with `backend` / `env` / `region`, merge into one issue list. Empty results for a backend are valid (note in handoff).

## §1 Error overview — error ratio by workload

Get a high-level view of which integration workloads have errors.

```gcql
* | filter namespace:integration-* level:error
| stats by (namespace, workload)
    count() as total_errors,
    row_max(_time, content) as latest_error
| sort by (total_errors desc)
| limit 50
```

If the above returns too many results or the `namespace` pattern varies, try filtering by known workload name patterns:

```gcql
* | filter workload:*hs-export* level:error
| stats by (namespace, workload)
    count() as total_errors
| sort by (total_errors desc)
| limit 30
```

Repeat for squid, hs-workflows, and ats-actions:

```gcql
* | filter workload:*squid* level:error
| stats by (namespace, workload) count() as total_errors
| sort by (total_errors desc)
| limit 30
```

```gcql
* | filter workload:*hs-workflows* level:error
| stats by (namespace, workload) count() as total_errors
| sort by (total_errors desc)
| limit 30
```

```gcql
* | filter workload:*ats-actions* level:error
| stats by (namespace, workload) count() as total_errors
| sort by (total_errors desc)
| limit 30
```

**Adaptation notes:**
- Namespace patterns vary by account: `integration-{account}-production`, `integration-{account}-production-bg`, etc.
- Workload names may include the account name: `{account}-hs-export-ats-workday-default`.
- If workload filtering returns empty, try broader namespace filtering and inspect `workload` field names from results.

## §2 Error breakdown by account

Once you know which workloads have errors, drill into per-account error counts. Extract `account_id` from the namespace (pattern: `integration-{account_id}-{env}`) or from structured log fields.

```gcql
* | filter namespace:integration-* level:error workload:*hs-export*
| stats by (namespace)
    count() as error_count,
    row_min(_time, _time) as first_seen,
    row_max(_time, _time) as last_seen
| sort by (error_count desc)
| limit 50
```

Repeat per service (squid, hs-workflows, ats-actions), substituting the workload filter.

**Account extraction:** The account name is typically the segment between `integration-` and `-production` (or `-preprod`) in the namespace. For example:
- `integration-boston-production` → account = `boston`
- `integration-hiredscore_wd-production-bg` → account = `hiredscore_wd`

## §3 Error classification — top errors per account

For each account+service combination with errors, pull the top exception types and error messages.

```gcql
* | filter namespace:{target_namespace} level:error workload:*hs-export*
| stats by (content)
    count() as occurrences,
    row_min(_time, _time) as first_seen,
    row_max(_time, _time) as last_seen
| sort by (occurrences desc)
| limit 20
```

For more structured extraction when logs include `exception_type` or `error_type` fields:

```gcql
* | filter namespace:{target_namespace} level:error workload:*hs-export*
| stats by (exception_type)
    count() as occurrences,
    row_min(_time, _time) as first_seen,
    row_max(_time, _time) as last_seen
| sort by (occurrences desc)
| limit 20
```

**If `exception_type` is not available**, fall back to content-based grouping. Look for common Python exception patterns in the `content` field (e.g. `ConnectionError`, `TimeoutError`, `KeyError`, `ValidationError`).

To get representative error messages (not just counts):

```gcql
* | filter namespace:{target_namespace} level:error workload:*hs-export*
| sort by (_time desc)
| limit 10
```

## §4 Total task volume (for error rate calculation)

To compute error **rates** (not just counts), you need total task volume per account+service. Query all log levels (not just errors):

```gcql
* | filter namespace:{target_namespace} workload:*hs-export*
| stats by (level)
    count() as total
| limit 10
```

Or for a ratio in a single query:

```gcql
* | filter namespace:{target_namespace} workload:*hs-export*
| stats by (namespace, workload)
    count() as total,
    count() if (level:error) as errors
| math errors / total * 100 as error_pct keep_existing
| sort by (error_pct desc)
| limit 30
```

## §5 K8s events — OOMKills and restarts

> **Tool:** Use `query_events` (not `query_logs`) for all queries in this section.

Check for infrastructure events that may explain errors:

```gcql
* | filter namespace:integration-* reason:OOMKilled
| sort by (_time desc)
| limit 30
```

```gcql
* | filter namespace:integration-* type:Warning
| stats by (namespace, reason) count() as event_count
| sort by (event_count desc)
| limit 30
```

For pod restarts:

```gcql
* | filter namespace:integration-* reason:BackOff
| stats by (namespace, involved_object.name) count() as restarts
| sort by (restarts desc)
| limit 20
```

## §6 Time-distribution check (sporadic vs persistent)

To understand if errors are clustered or spread over time, use a time-bucketed query. This helps distinguish sporadic bursts from persistent issues.

```gcql
* | filter namespace:{target_namespace} level:error workload:*hs-export*
| stats by (namespace, workload)
    count() as errors,
    row_min(_time, _time) as first_error,
    row_max(_time, _time) as last_error
| limit 20
```

Compare `first_error` and `last_error` — if the span is < 30 minutes, it's likely sporadic. If > 2 hours, it's persistent.

For finer granularity, pull raw error timestamps and inspect the distribution:

```gcql
* | filter namespace:{target_namespace} level:error workload:*hs-export*
| sort by (_time asc)
| limit 100
```

## Query adaptation tips

- **Field names vary** across environments and accounts. Use `* | filter namespace:{ns} | field_names` to discover available fields when a query returns empty.
- **Namespace patterns:** try both `integration-{account}-production` and `integration-{account}-production-bg`.
- **Workload names:** if `workload:*hs-export*` returns nothing, try `workload:*export*` or inspect `* | filter namespace:{ns} | stats by (workload) count() | limit 20`.
- **Structured vs unstructured logs:** some accounts emit structured JSON logs with `exception_type`, `task_name`, `account_id` fields; others emit plain text. Adapt queries accordingly.
- **Rate limiting results:** always include `| limit N` to avoid overwhelming responses. Start with `limit 30`, increase if needed.
