# Entity Sync Delay — metrics reference

Use the active MCP servers / tools list (e.g. `user-groundcover`, `user-jira`, `user-grafana`, `user-sentry`). A server is "available" only if its tools are actually callable in this session. 
Prefer **`account_id`** (and **`namespace`** when relevant) filters matching the incident.
Metric **`time_to_integration_saved_ms_summary`** captures time from ATS-side activity until the entity is saved through integration (req/application pipeline). **`quantile="0.5"`** is the median in summaries used below.

## Sync latency (req / application)

> **PromQL note:** `time_to_integration_saved_ms_summary{quantile="0.5"}` is a Prometheus **summary** — `quantile` labels are pre-computed per pod and **not re-aggregatable** with `avg` (you'd get the mean of per-pod medians, not a true P50). We use `max by (...)` here as a conservative approximation: it surfaces the worst-case pod so a single overloaded pod isn't diluted by healthy ones. For a properly re-aggregatable percentile, the metric would need to migrate to a histogram and use `histogram_quantile(0.5, sum by (account_id, le) (rate(_bucket[5m])))`.

Per-account ranking (example — cap outliers):

```promql
topk(5, (max by (account_id) (time_to_integration_saved_ms_summary{entity_type=~"req|application", quantile="0.5"})) < 2592000000)
```

Filtered sync time by entity type (narrow with `account_id="..."` when labels exist):

```promql
max by (entity_type) (clamp_max(time_to_integration_saved_ms_summary{entity_type=~"req|application", quantile="0.5"}, 2592000000))
```

## Celery failures (`hs_celery_task_counter`)

**hs_export** failures per account:

```promql
sum by (account_id) (rate(hs_celery_task_counter{exported_service="hs_export", state="FAILURE"}[5m])) > 0
```

**squid** failures per task:

```promql
sum by (short_task_name) (rate(hs_celery_task_counter{exported_service="squid", state="FAILURE"}[5m]))
```

All integration worker services combined:

```promql
sum by (account_id) (rate(hs_celery_task_counter{exported_service=~"hs_export|squid|ats_actions|hs_workflows", state="FAILURE"}[5m]))
```

Failures by **`exception_type`**:

```promql
sum by (exception_type, exported_service) (rate(hs_celery_task_counter{exported_service=~"hs_export|squid|ats_actions|hs_workflows", state="FAILURE"}[5m]))
```

Top failing tasks (tune window):

```promql
topk(15, sum by (short_task_name, exported_service) (increase(hs_celery_task_counter{exported_service=~"hs_export|squid|ats_actions|hs_workflows", state="FAILURE"}[1h])))
```

## Queue waiting time (`task_time_in_queue`, `time_in_queue`)

Two related summaries reported by gimme's Celery instrumentation, plus a counter for missing broker timestamps. Use these to confirm that an entity-sync delay is queue-side (broker / consumer pickup lag) before digging into worker/source-system causes.

- **`task_time_in_queue_ms_summary`** — measured by the **consumer** when picking up the task, using the `TASK_SENT_TIMESTAMP_UTC` task header. Tagged with `task_name`. Use this when correlating delay with a specific Celery task.
- **`time_in_queue_ms_summary`** — broker-side queue time using the broker message timestamp. A spike here without a matching `task_time_in_queue` spike usually points at broker / scheduler lag rather than worker pickup lag.
- **`missing_time_in_queue_counter`** — incremented when the broker timestamp header is missing. Sudden growth means broker config drift / a publisher that isn't stamping messages — investigate before trusting `time_in_queue_ms_summary`.

> **PromQL note:** these `*_ms_summary` series carry the same per-pod-pre-computed-quantile limitation called out at the top of this file. Use `max by (...)` for cross-pod views, or `sum(rate(_sum)) / sum(rate(_count))` for a true throughput-weighted average.

Per-task pickup lag (worst-pod median, last 5 min):

```promql
topk(10, max by (task_name) (task_time_in_queue_ms_summary{quantile="0.5"}))
```

Throughput-weighted average pickup lag per service:

```promql
sum by (exported_service) (rate(task_time_in_queue_ms_sum[5m]))
/
sum by (exported_service) (rate(task_time_in_queue_ms_count[5m]))
```

Broker-side queue time per service (compare against `task_time_in_queue` to isolate broker vs consumer lag):

```promql
sum by (exported_service) (rate(time_in_queue_ms_sum[5m]))
/
sum by (exported_service) (rate(time_in_queue_ms_count[5m]))
```

Missing broker timestamps (alert if non-zero on integration services):

```promql
sum by (exported_service) (rate(missing_time_in_queue_counter[5m])) > 0
```

## Task duration (`hs_celery_task_ms_summary`)

Average duration by service:

```promql
sum by (exported_service) (rate(hs_celery_task_ms_summary_sum{exported_service=~"hs_export|squid|ats_actions|hs_workflows"}[5m]))
/
sum by (exported_service) (rate(hs_celery_task_ms_summary_count{exported_service=~"hs_export|squid|ats_actions|hs_workflows"}[5m]))
```

Slowest tasks by account (last 1h pattern):

```promql
label_join(
  topk(10,
    sum by (account_id, short_task_name, exported_service) (rate(hs_celery_task_ms_summary_sum{exported_service=~"hs_export|squid|ats_actions|hs_workflows"}[1h]))
    /
    sum by (account_id, short_task_name, exported_service) (rate(hs_celery_task_ms_summary_count{exported_service=~"hs_export|squid|ats_actions|hs_workflows"}[1h]))
  ),
  "account_short_task", ".", "account_id", "short_task_name"
)
```

## Export volume (`exported_entities_counter`, `delayed_entity_export_counter`)

Sanity-check that exports are actually running and how many entities are being marked as delayed. `exported_entities_counter` carries `account_id`, `integration_name`, `entity_type`, `initiator`, `applicative_environment`. `delayed_entity_export_counter` is exactly what its name says — a growing counter for the affected account/entity is itself the symptom we're investigating.

Daily export volume by entity type (sanity check):

```promql
sum by (account_id, integration_name, entity_type) (
  increase(exported_entities_counter{account_id="${account_id}", entity_type=~"req|application", applicative_environment=~"production|production_de"}[24h])
)
```

Delayed entities over the incident window:

```promql
sum by (account_id, entity_type, sub_entity_type, integration_name) (
  increase(delayed_entity_export_counter{account_id="${account_id}"}[$__range])
)
```

## Queue depth (`rabbitmq_queue_messages*`, `rabbitmq_queue_consumers`)

Broker-side view that backs up the §4a step 2 *Queue waiting time* check. A long backlog or zero consumers is a direct cause of pickup lag.

> **Useful dashboard:** [RabbitMQ Queues Metrics](https://grafana.cplane.omcomcom.com/d/SCR7pvgZz/rabbitmq-queues-metrics?orgId=1&from=now-30d&to=now&timezone=browser&var-datasource=deiywp0a7kglcrr&var-queue=arizona_wd_ats_workday_req_hs_export_worker&var-environment=$__all&refresh=5s) — set the `queue` variable to the affected account's queue (format `{account_id}_{integration_type}_{integration_name}_{queue_export_type}_hs_export_worker`, see [`pipeline.md`](pipeline.md) §4 *Queue naming*). Shows backlog, ready vs unacked, consumer count, and publish/deliver rates over time.

Backlog size (total messages) and ready-to-consume backlog:

```promql
avg by (queue) (rabbitmq_queue_messages{queue=~".*${account_id}.*", queue=~".*${service}.*", applicative_environment="${environment}"})
```

```promql
avg by (queue) (rabbitmq_queue_messages_ready{queue=~".*${account_id}.*", queue=~".*${service}.*", applicative_environment="${environment}"})
```

Consumers attached to the queue (low/zero → root cause):

```promql
avg by (queue) (rabbitmq_queue_consumers{queue=~".*${account_id}.*", applicative_environment="${environment}"})
```

## Source-system API latency (`http_request_ms_summary`)

Use for §4a step 1 (HiredScore vs source created-at: if the source API is slow, the entity may not yet be retrievable) and step 3 (RaaS/SOAP call duration / failures).

Per-operation duration (e.g. Workday SOAP `Get_Candidates` / RaaS report):

```promql
avg by (account_id, operation, function_name, report_type) (
  http_request_ms_summary{account_id=~"${account_id}", facility="hs_export", quantile="0.5"} > 0
)
```

API call rate per operation (1h):

```promql
sum by (account_id, operation, function_name, report_type) (
  increase(http_request_ms_summary_count{account_id="${account_id}", facility="hs_export", integration_name="${integration_name}"}[1h])
)
```

Non-200 responses (retries / transient failures eating into the SLA):

```promql
sum by (status_code) (
  rate(http_request_ms_summary_count{account_id=~"${account_id}", facility=~"${service}"}[5m])
)
```

## Long-running data freshness (`lrd_timing_gauge`)

Per-account "how stale is the latest pulled application/req" gauge for the ongoing integration. High/rising → the LRD job is falling behind:

```promql
lrd_timing_gauge{account_id=~"${account_id}", integration_name=~"${integration_name}", method="ongoing", entity_type=~"application|req", is_live_client="True"}
```

## Mongo query time (`pymongo_events_ms_summary`)

Slow Mongo writes/reads on the integration services can stretch stage 1 (`raw_entity` upsert) and stage 3 (`processing_log` writes). Top 5 services by average query time:

```promql
topk(5,
  pymongo_events_ms_summary_sum{facility=~"${service}", account_id=~"${account_id}"}
  /
  pymongo_events_ms_summary_count{facility=~"${service}", account_id=~"${account_id}"}
)
```

## Workday WQL recovery (`workday_active_application_recovered_counter`)

Confirms whether the §4a step 4 WQL fallback is actually picking up missing applications:

```promql
sum by (account_id) (
  increase(workday_active_application_recovered_counter{account_id=~"${account_id}"}[1h])
)
```

## Per-integration rate limiting (Taleo, Icims)

A rate-limited integration can look like a sync delay. Check first when integration is Taleo or Icims.

Taleo TCC token usage (alert at 100%):

```promql
max by (account_id) (external_request_limitation_gauge{external_service="TCC", metric="used_tokens", account_id=~"${account_id}"})
/
min by (account_id) (external_request_limitation_gauge{external_service="TCC", metric="daily_tokens", account_id=~"${account_id}"})
```

Taleo SOAP API daily call usage:

```promql
(
  sum by (account_id) (external_request_limitation_gauge{external_service="TaleoSoapAPI", metric="used_api_calls", account_id=~"${account_id}"})
  /
  sum by (account_id) (external_request_limitation_gauge{external_service="TaleoSoapAPI", metric="daily_api_calls", account_id=~"${account_id}"})
) * 100
```

Icims remaining API calls fraction:

```promql
max by (account_id) (icims_remaining_rate_limit_gauge{metric="remaining_calls_count", account_id=~"${account_id}"})
/
min by (account_id) (icims_remaining_rate_limit_gauge{metric="calls_limit_count", account_id=~"${account_id}"})
```

> Most of the queries in this section are lifted from the [Integration Oncall](https://hiredscore.grafana.net/d/85rFEvxVz/integration-oncall) Grafana dashboard — keep them in sync if the dashboard evolves.

## Label hints

Common labels on Celery metrics: **`exported_service`**, **`account_id`**, **`short_task_name`**, **`integration_name`**, **`state`**, **`exception_type`**. Exact availability depends on scrape config — drop filters that return empty series.
