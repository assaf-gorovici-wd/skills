---
name: hs-create-grafana-dashboard
description: "Create Grafana dashboards programmatically via the Grafana MCP. Covers datasource discovery, Prometheus variable setup with the groundcover datasource convention, the Workday SRE monitoring pillars (Availability, Latency, Error Rate, Saturation, Throughput) that every service dashboard must cover, panel construction (time series, stat, table, gauge, heatmap), PromQL best practices, dashboard linking, annotations, transformations, alignment with hsvmrule PrometheusRule alerts (bundled groups, auto-injected labels, dashboard_url round-trip), and the update_dashboard workflow. Use when creating a new Grafana dashboard, adding panels, setting up dashboard variables, building dashboards via MCP, writing PromQL queries for panels, configuring thresholds, adding dashboard annotations, or aligning a dashboard with PrometheusRule alerts authored via hsvmrule."
---

# Grafana Dashboard Creation (via MCP)

Create Grafana dashboards programmatically using the **Grafana MCP** (`user-grafana`). This skill covers the end-to-end workflow: discovering datasources, building dashboard JSON with proper variables, constructing panels (organized around Workday's SRE monitoring pillars), and pushing dashboards via `update_dashboard`. Dashboards are the other half of the alerts authored in [`writing-prometheus-rules`](../writing-prometheus-rules/SKILL.md) and migrated via [`hsvmrule-migrate`](https://github.com/HiredScore/gitops/blob/master/.cursor/skills/hsvmrule-migrate/SKILL.md) — every alert points to a dashboard via `annotations.dashboard_url`, and every service dashboard must give an on-caller the context to triage those alerts.

## Workflow Overview

1. **Discover datasources** — find UIDs for Prometheus/Loki sources
2. **Define variables** — set up `datasource`, `cluster`, `namespace` (aligned with hsvmrule auto-injected alert labels)
3. **Add the Service Summary table** — always the first panel at the top; covers all 5 SRE pillars at a glance
4. **Build pillar-organized panels** — Availability → Latency → Error Rate → Saturation → Throughput (one row per pillar)
5. **Round-trip with alerts** — every alert's `dashboard_url` should point here; every alerted metric should appear on the dashboard
6. **Push the dashboard** — use `update_dashboard` to create or update

## Panel Type Selection Guide

| Panel | Use case |
|---|---|
| **Time series** | Any metric over time — rates, gauges, counters (default choice) |
| **Stat** | Single current value with optional sparkline (uptime, current RPS) |
| **Table** | Multi-column data — service summaries, alert lists |
| **Gauge** | Percent or value against a min/max (disk usage %, memory %) |
| **Bar gauge** | Compare multiple values side by side (top 10 services by RPS) |
| **Heatmap** | Distribution over time (request duration histogram buckets) |
| **Logs** | Loki log streams (requires Loki datasource) |
| **Text** | Markdown documentation panels |

Use **RED method** for service dashboards (Rate, Errors, Duration) and **USE method** for resource dashboards (Utilization, Saturation, Errors). RED + USE together map onto the five Workday SRE pillars defined below.

---

## Workday SRE Monitoring Pillars (REQUIRED coverage)

Per Workday SRE-readiness guidance (see the [Production Health](https://confluence.workday.com/display/HSINFRA/Production+Health) page), every production service dashboard **must** cover the five pillars below. The Service Summary table (next section) gives a one-row view of all five; the body of the dashboard expands each pillar into its own row of detail panels.

A dashboard is considered Production-Health-ready only when all five pillars are instrumented, dashboarded, and reachable from the relevant alert's `annotations.dashboard_url`.

| # | Pillar | What it measures | Recommended panels | Key PromQL pattern | Related hsvmrule bundled group |
|---|--------|------------------|--------------------|--------------------|--------------------------------|
| 1 | **Availability** | Service is up and reachable end-to-end from the consumer | Stat (up / blackbox success ratio), time series of SLO burn, exporter-up table | `min(up{namespace=~"$namespace", cluster="$cluster"})` ; `avg_over_time(probe_success{instance=~"…"}[5m])` | `httpServiceTemplate` (HealthStatus), `blackbox` (BlackboxHttpStatusNotOk, probe_success) |
| 2 | **Latency** | Time to serve a successful request (per route / operation) | Time series of `p50`/`p95`/`p99`, heatmap of `_bucket`, table per route | `histogram_quantile(0.95, sum(rate(<metric>_bucket{cluster="$cluster", namespace=~"$namespace"}[5m])) by (le, route))` | `httpServiceTemplate` (latency alerts), `blackbox` (probe_duration_seconds) |
| 3 | **Error rate** | Share of requests / jobs / messages that fail | Time series of error rate, stat for current % vs SLO, breakdown by error class | `sum(rate(<metric>_total{status=~"5..", cluster="$cluster", namespace=~"$namespace"}[5m])) / (sum(rate(<metric>_total{cluster="$cluster", namespace=~"$namespace"}[5m])) > 0)` (see "Error rate ratio" under PromQL Patterns for the zero-division guard) | `httpServiceTemplate` (5xx ratio), `celeryServiceTemplate` (failed tasks), `rabbitmq` (DLQ depth) |
| 4 | **Saturation** | How "full" the service is — CPU, memory, queue depth, pool utilization | Gauge or time series vs limit; queue-depth time series; HPA replica count | `sum(groundcover_container_cpu_usage_percent{…})` ; `rabbitmq_queue_messages_ready` ; `kube_horizontalpodautoscaler_status_current_replicas / kube_horizontalpodautoscaler_spec_max_replicas` | `k8sPod` (CPU/mem/OOM), `rabbitmq` (queue depth, lag), `redis` (RedisMemoryEngineWarning), `opensearchEngine` (heap/disk) |
| 5 | **Throughput** | How much work the service is actually doing — RPS, msgs/sec, jobs/min | Time series of `rate(...[5m])`, per-tenant or per-route breakdown, bar gauge top-N | `sum(rate(<metric>_total{cluster="$cluster", namespace=~"$namespace"}[5m])) by (namespace)` | `httpServiceTemplate` (RPS), `celeryServiceTemplate` (tasks/sec), `rabbitmq` (publish/deliver rate) |

### Dashboard row layout (recommended)

Use one Grafana **row** per pillar, in this order, so the dashboard reads top-to-bottom in the same order the on-caller reasons about a problem (is it up? → is it fast? → is it failing? → is it stressed? → how loud?):

```
[ Service Summary table ]                 ← y: 0  (all 5 pillars at a glance)
[ Row: Availability ]                     ← up / probe success / SLO burn
[ Row: Latency ]                          ← p50/p95/p99 + heatmap
[ Row: Error rate ]                       ← 5xx ratio, DLQ, failed tasks
[ Row: Saturation ]                       ← CPU, RAM, queue depth, pool util, HPA
[ Row: Throughput ]                       ← RPS / msgs/sec / jobs/min, top-N
[ Row: Dependencies (optional) ]          ← downstream + infra exporters
```

Each row's panels **must** be reachable from at least one alert's `annotations.dashboard_url` (panel-level link or URL with the panel's `viewPanel=<id>` query param).

---

## Service Summary Table (REQUIRED — always first)

Every dashboard **must** start with a full-width table panel at `y: 0` that gives an at-a-glance view of the service(s). This is the first thing users see when opening the dashboard.

The table uses multiple instant queries merged into a single view. All queries filter by the `$cluster` and `$namespace` variables. Adjust metric names if the service uses different exporters.

### Columns

All queries **must** include `cluster="$cluster"` and `namespace=~"$namespace"` to scope to the selected cell and service(s). The **Pillar** column maps each metric to one of the five Workday SRE pillars — together the columns must cover **all** five pillars for the dashboard to be Production-Health-ready.

| Column | Pillar | PromQL (instant) | Notes |
|--------|--------|-------------------|-------|
| **Service** | — | Group-by label (`namespace`) | Row identifier — one row per selected service |
| **Exporter Up** | Availability | `min(up{namespace=~"$namespace", cluster="$cluster"}) by (namespace)` | 0 if any exporter is down, 1 if all up — use value mappings for true/false display |
| **RPS** | Throughput | `sum(rate(http_requests_total{namespace=~"$namespace", cluster="$cluster"}[5m])) by (namespace)` | If applicable — omit target if service has no HTTP metrics |
| **5xx Errors** | Error rate | `sum(rate(http_requests_total{namespace=~"$namespace", cluster="$cluster", status=~"5.."}[5m])) by (namespace)` | If applicable |
| **4xx Errors** | Error rate | `sum(rate(http_requests_total{namespace=~"$namespace", cluster="$cluster", status=~"4.."}[5m])) by (namespace)` | If applicable |
| **P50** | Latency | `histogram_quantile(0.50, sum(rate(http_request_duration_seconds_bucket{namespace=~"$namespace", cluster="$cluster"}[5m])) by (le, namespace))` | If applicable |
| **P95** | Latency | `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{namespace=~"$namespace", cluster="$cluster"}[5m])) by (le, namespace))` | If applicable |
| **P99** | Latency | `histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{namespace=~"$namespace", cluster="$cluster"}[5m])) by (le, namespace))` | If applicable |
| **CPU Used / Set** | Saturation | `sum(groundcover_container_cpu_usage_percent{namespace=~"$namespace", cluster="$cluster"}) by (namespace)` | Against resource limits |
| **Memory Used / Set** | Saturation | `sum(groundcover_container_memory_used_percent{namespace=~"$namespace", cluster="$cluster"}) by (namespace)` | Against resource limits |
| **OOM (24h)** | Saturation | `sum(increase(kube_pod_container_status_last_terminated_reason{namespace=~"$namespace", cluster="$cluster", reason="OOMKilled"}[24h])) by (namespace)` | OOM kill count in last 24 hours |

**Coverage check:** before considering the table complete, verify that every pillar (Availability, Latency, Error rate, Saturation, Throughput) has at least one column. For workers / consumers (no HTTP), substitute equivalents — e.g. **Throughput** = `rate(celery_tasks_total[5m])` or `rate(rabbitmq_queue_messages_delivered_total[5m])`; **Error rate** = `rate(celery_tasks_failed_total[5m])` or DLQ depth; **Latency** = `histogram_quantile(...task_duration_seconds_bucket...)`.

For the full Service Summary table panel JSON (fieldConfig, overrides, targets, transformations), see [references/panel-examples.md](references/panel-examples.md#service-summary-table-panel).

### Adaptation notes

- **Metric names vary by service.** Adapt to actual metric names exposed by the service's exporter. Use `list_prometheus_metric_names` to discover them.
- **"If applicable" columns:** If a service has no HTTP metrics (e.g. worker/consumer), omit RPS, error, and latency targets. Keep at minimum: Exporter Up, CPU, Memory, OOM.
- **Multi-select filtering:** `namespace=~"$namespace"` allows users to pick multiple services. Each appears as a separate row.
- **OOM metric:** `kube_pod_container_status_last_terminated_reason` with `reason="OOMKilled"` is standard for kube-state-metrics.

---

## Color Palette (REQUIRED)

Every dashboard **must** use this standard 4-color threshold palette consistently across all panels:

| Color | Hex | Meaning | When to use |
|-------|-----|---------|-------------|
| **Green** | `"green"` | OK | Normal, healthy state |
| **Blue** | `"blue"` | Progressing | Warming up, scaling, in-progress — not a problem yet |
| **Yellow** | `"yellow"` | Reaching limit | Approaching threshold, needs attention soon |
| **Red** | `"red"` | Something wrong | Error, failure, exceeded limit, requires action |

### Threshold step pattern

Always define thresholds in this order: green (base) → blue → yellow → red. Omit intermediate colors only when they don't apply (e.g. binary up/down uses green + red only).

```json
{
  "thresholds": {
    "mode": "absolute",
    "steps": [
      { "color": "green", "value": null },
      { "color": "blue", "value": "<ask_user>" },
      { "color": "yellow", "value": "<ask_user>" },
      { "color": "red", "value": "<ask_user>" }
    ]
  }
}
```

### Threshold values — ALWAYS ask the user first

**Never assume or hardcode threshold values.** Every metric has different acceptable ranges depending on the service. Before setting any threshold, **ask the user** what values they consider:
- **Blue** (progressing) — at what value does this metric indicate activity/progress?
- **Yellow** (reaching limit) — at what value should this raise attention?
- **Red** (something wrong) — at what value is this a problem requiring action?

**Fallback defaults** — use these **only** if the user cannot provide specific values:

| Metric | Thresholds |
|--------|------------|
| 5xx Errors | green → yellow (0.001) → red (0.01) |
| 4xx Errors | green → blue (0.1) → yellow (1) → red (10) |
| CPU Used / Set | green → blue (50%) → yellow (70%) → red (90%) |
| Memory Used / Set | green → blue (50%) → yellow (70%) → red (90%) |
| OOM (24h) | green → red (1) — binary |
| Exporter Up | green / red — binary (1 = up, 0 = down) |

---

## Step 1: Discover Datasources

Before building a dashboard, list available datasources to confirm UIDs and names:

```
Grafana MCP → list_datasources
  type: "prometheus"    (or "loki", "tempo", etc.)
```

This returns objects with `id`, `uid`, `name`, `type`, and `isDefault`. Groundcover datasources follow the naming pattern `groundcover-<region>-<env>-vm`. Always use `list_datasources` to get current UIDs — never hardcode them.

---

## Step 2: Define Template Variables

### Datasource variable (REQUIRED)

Every Prometheus-style dashboard **must** include a `datasource` template variable that filters to groundcover datasources using a regex.

### Cluster variable (REQUIRED)

Every dashboard **must** include a `cluster` variable. The `cluster` label (also referred to as cellID) is present on **all** metrics and is the primary scope selector. It must be **single-select** (`multi: false`, `includeAll: false`) so the user picks exactly one cluster at a time.

### Namespace / service variable (REQUIRED)

Every dashboard **must** include a `namespace` variable for service filtering. It must be **multi-select** (`multi: true`, `includeAll: true`) so users can select one or more services to view simultaneously. The summary table and all panels filter by this variable.

### Required templating block

```json
{
  "templating": {
    "list": [
      {
        "name": "datasource",
        "label": "Data Source",
        "type": "datasource",
        "query": "prometheus",
        "regex": ".*groundcover.*",
        "refresh": 1,
        "includeAll": false,
        "current": {}
      },
      {
        "name": "cluster",
        "label": "Cluster / Cell",
        "type": "query",
        "datasource": {
          "type": "prometheus",
          "uid": "${datasource}"
        },
        "definition": "label_values(up, cluster)",
        "query": {
          "query": "label_values(up, cluster)",
          "refId": "StandardVariableQuery"
        },
        "refresh": 1,
        "includeAll": false,
        "multi": false
      },
      {
        "name": "namespace",
        "label": "Service",
        "type": "query",
        "datasource": {
          "type": "prometheus",
          "uid": "${datasource}"
        },
        "definition": "label_values(up{cluster=\"$cluster\"}, namespace)",
        "query": {
          "query": "label_values(up{cluster=\"$cluster\"}, namespace)",
          "refId": "StandardVariableQuery"
        },
        "refresh": 1,
        "includeAll": true,
        "multi": true
      }
    ]
  }
}
```

**Datasource rules:**
- `type` must be `"datasource"`
- `query` must be `"prometheus"` (the datasource type to filter)
- `regex` must be `".*groundcover.*"` to show only groundcover datasources in the dropdown
- `refresh` should be `1` (refresh on dashboard load) so new datasources appear automatically
- `name` should be `"datasource"` — panels reference it as `${datasource}`

**Cluster rules:**
- `multi` must be `false` — single-select only
- `includeAll` must be `false` — no "All" option
- Every PromQL query in every panel **must** include `cluster="$cluster"` in its label matchers

**Namespace rules:**
- `multi` must be `true` — multi-select
- `includeAll` must be `true` — allow "All" option
- Every PromQL query **must** include `namespace=~"$namespace"` (regex match for multi-select)
- The variable populates from the selected cluster: `label_values(up{cluster="$cluster"}, namespace)`

### Additional query variables

Add more variables **after** `namespace` to let users further filter by pod, instance, etc.:

```json
{
  "name": "pod",
  "label": "Pod",
  "type": "query",
  "datasource": {
    "type": "prometheus",
    "uid": "${datasource}"
  },
  "definition": "label_values(up{cluster=\"$cluster\", namespace=~\"$namespace\"}, pod)",
  "query": {
    "query": "label_values(up{cluster=\"$cluster\", namespace=~\"$namespace\"}, pod)",
    "refId": "StandardVariableQuery"
  },
  "refresh": 1,
  "includeAll": true,
  "multi": true
}
```

### Variable ordering

Place variables in dependency order:
1. `datasource` — always first
2. `cluster` — always second, single-select, required
3. `namespace` — always third, multi-select with "All", required
4. Narrow scope variables (e.g. `pod`, `instance`)

---

## Step 3: Build Panels

Every panel and every target within a panel must reference the datasource variable:

```json
{
  "datasource": {
    "type": "prometheus",
    "uid": "${datasource}"
  }
}
```

For full JSON examples of each panel type (time series, stat, table, row) and grid positioning / field units, see [references/panel-examples.md](references/panel-examples.md).

---

## Step 4: Push the Dashboard

Use the Grafana MCP `update_dashboard` tool:

```
Grafana MCP → update_dashboard
  dashboard: { <full dashboard JSON> }
  folderUid: "<target folder UID>"
  message: "Initial creation" or "Added X panel"
  overwrite: true   (for updates to existing dashboards)
```

### Full dashboard JSON skeleton

See [references/panel-examples.md](references/panel-examples.md) for the complete copy-pasteable skeleton with all three required variables (`datasource`, `cluster`, `namespace`), annotations, and UID conventions.

### Folder discovery

Search for existing dashboards to find folder UIDs:

```
Grafana MCP → search_dashboards
  query: "<keyword>"
```

Results include `folderUid` and `folderTitle` for each match.

---

## Alignment with PrometheusRule Alerts (hsvmrule)

Dashboards are the operational counterpart of the alerts authored under `hsvmrule` (see [`hsvmrule-migrate`](https://github.com/HiredScore/gitops/blob/master/.cursor/skills/hsvmrule-migrate/SKILL.md)) and the rules authored under `infra-references/**/helm/values.yaml` (see [`writing-prometheus-rules`](../writing-prometheus-rules/SKILL.md)). When an alert fires, the on-caller follows `annotations.dashboard_url` straight here — so the dashboard's variables and panels **must** match the alert's labels and metrics, or the link is useless.

### Variables ↔ auto-injected alert labels

The label that feeds the dashboard's `$namespace` variable depends on **which authoring path** the alert came from. The same dashboard receives both kinds of alerts via `annotations.dashboard_url`, so both forms are valid — pick the one that matches the alert source.

`hsvmrule` auto-injects these labels onto every rendered alert (bundled and `customGroups` alike):

| Alert label | Source (hsvmrule) | Dashboard variable it must match |
|---|---|---|
| `service` | `.Release.Namespace` | **`$namespace`** (multi-select, regex-matched) — fill via `{{ $labels.service }}` in the URL |
| `cell` | `global.hiredscore.cell` | (optional `$cell` variable if you split per-cell) |
| `cluster` | `global.aws.clusterName` | **`$cluster`** (single-select) — fill via `{{ $labels.cluster }}` in the URL |
| `owner` | rule > `defaultRules.labels.owner` > `global.hiredscore.team` | (used for tagging / folder routing, not a dashboard variable) |

Manually-authored `infra-references` rules (see [`writing-prometheus-rules`](../writing-prometheus-rules/SKILL.md)) expose `cluster`, `cell`, `region`, `namespace`, `pod` via `vmagent` external labels — these are the labels you should template into panel titles, table columns, and dashboard URLs (their `$namespace` is filled via `{{ $labels.namespace }}`). Never key panels off raw `instance`.

### Every alert needs a working `dashboard_url`

Per `writing-prometheus-rules`, every rule **must** have `annotations.dashboard_url`. The URL should:

1. Point to **this dashboard's UID** (`/d/<uid>/<slug>`).
2. Pre-fill `var-cluster` (and `var-namespace` when service-scoped) from the firing alert's labels.
3. Optionally land on a specific panel via `viewPanel=<id>` for the most relevant panel for that alert.

Recommended URL templates to paste into the alert's `annotations.dashboard_url` — pick the form that matches the alert source:

**A. For `hsvmrule`-rendered alerts (gitops services)** — fill `var-namespace` from the auto-injected `service` label:

```text
https://grafana.cplane.omcomcom.com/d/<uid>/<slug>?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.service }}&viewPanel=<panel-id>
```

**B. For direct `PrometheusRule` alerts in `k8s_resources/infra-references/**`** — fill `var-namespace` from the `namespace` label (the rule's `expr` must aggregate by `namespace` to propagate it):

```text
https://grafana.cplane.omcomcom.com/d/<uid>/<slug>?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}&viewPanel=<panel-id>
```

For a generic landing (no specific panel), drop `&viewPanel=<panel-id>`. The dashboard side is identical in both cases — the variable is named `$namespace` regardless of which alert label fills it.

### Bundled hsvmrule groups → required dashboard panels

When a service enables a bundled `hsvmrule.metrics.defaultRules.groups.<key>`, the dashboard for that service **must** include panels that visualize the same metrics the bundled rules alert on. Use this matrix:

| Bundled group | Required dashboard panels (minimum) | Notes |
|---|---|---|
| `httpServiceTemplate` | HealthStatus stat, RPS time series, 5xx ratio, p50/p95/p99 latency (time series + heatmap) | Already covered by Service Summary + Latency + Error rate rows |
| `celeryServiceTemplate` | Active workers stat, tasks/sec time series (per state), task latency `histogram_quantile`, failed-task rate | Throughput + Latency + Error rate |
| `k8sPod` | CPU usage vs limit, memory working-set vs limit, restart count, OOMKilled count (24h), pod count vs HPA max | Saturation + Availability (restarts/OOM degrade availability) |
| `opensearchEngine` | Cluster status (green/yellow/red), JVM heap %, disk free %, indexing/search rate, pending tasks | Filter by `elasticsearch_cluster` matching the same regex as `groups.opensearchEngine.elasticsearch_cluster` |
| `rabbitmq` | Queue depth (ready / unacked), publish rate, deliver rate, consumer count, DLQ depth | Filter by `rabbitmq_cluster` matching the same regex as `groups.rabbitmq.rabbitmq_cluster` |
| `redis` | Memory used / max %, ops/sec, evicted keys rate, connected clients, replication lag | Filter by `target` matching the same regex as `groups.redis.target` |
| `blackbox` | Probe success (per instance), HTTP status code, SSL cert days-to-expiry (`probe_ssl_earliest_cert_expiry - time()`), probe duration | Filter by `instance` matching the same regex as `groups.blackbox.instance` — never default `.*` |

If a service enables `groups.<key>.create: true`, opening the dashboard for that service should immediately show whether the conditions the bundled group alerts on are healthy. If any required panel is missing, add it before merging the chart change.

### Infra vs applicative — a cross-cutting dimension WITHIN the pillar rows

`writing-prometheus-rules` requires every chart to split rules into `<service>-infra-rules` (`owner: ops`) and `<service>-applicative-rules` (service team). This is an **ownership** dimension, not a layout that replaces the pillar-per-row structure defined in "Dashboard row layout (recommended)" above.

Compose the two: **keep the pillar-per-row layout** as the primary structure, and within each pillar row order panels infra-owned-first, then applicative-owned. This gives you triage-by-ownership without losing the pillar reading order.

| Pillar row | Infra-owned panels (first, `owner: ops`) | Applicative-owned panels (after, service team) |
|---|---|---|
| Availability | Exporter `up`, blackbox probe success, pod readiness | End-to-end synthetic / business-flow success ratio |
| Latency | (rarely infra) | `histogram_quantile()` p50/p95/p99 per route / per operation |
| Error rate | (rarely infra) | 5xx ratio, DLQ growth, failed-task rate, business-error counter rate |
| Saturation | CPU vs limit, memory working-set vs limit, network errors, restarts/OOM | Queue depth, replication lag, connection-pool utilization, HPA replicas vs max |
| Throughput | (rarely infra) | RPS / msgs-per-sec / jobs-per-min, per tenant / per route |

Triage rule with this layout: if the infra-owned panels in any pillar row are red and the applicative panels are green, page `ops`; if the applicative panels are red and infra is green, page the service team; if both, page the service team and CC `ops`.

For services with very few applicative metrics (e.g. a pure exporter), the applicative cells in the table above can be empty — the pillar-per-row layout still holds.

---

## PromQL Patterns for Panels

### Rate and counter queries

**Always `rate()` first, then `sum()`** — never aggregate counters before `rate()`:

```promql
# CORRECT
sum(rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])) by (namespace)

# WRONG — destroys counter monotonicity
rate(sum(http_requests_total{cluster="$cluster", namespace=~"$namespace"}) by (namespace) [5m])
```

**Range must be >= 4x scrape interval.** For 60s scrape, use `[5m]` minimum.

### Histogram quantiles

Always include `by (le)` in the inner aggregation — forgetting it produces NaN:

```promql
histogram_quantile(0.95,
  sum(rate(http_request_duration_seconds_bucket{cluster="$cluster", namespace=~"$namespace"}[5m]))
  by (le, namespace)
)
```

### Error rate ratio

```promql
# Avoid division by zero with > 0 guard
sum(rate(http_requests_total{status=~"5..", cluster="$cluster", namespace=~"$namespace"}[5m])) by (namespace)
/
(sum(rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])) by (namespace) > 0)
```

### Predict disk full

```promql
predict_linear(node_filesystem_avail_bytes{cluster="$cluster"}[6h], 24*3600) < 0
```

### Absence alerting

```promql
absent(up{job="my-service", cluster="$cluster"})
```

---

## Dashboard Linking

Link related dashboards for drill-down navigation:

```json
{
  "links": [
    {
      "title": "Service Details",
      "url": "/d/service-details?var-namespace=${__field.labels.namespace}&var-cluster=${cluster}",
      "targetBlank": false
    }
  ]
}
```

Built-in link variables:
- `${__field.labels.<name>}` — label value from current series
- `${__value.raw}` — current data point value
- `${__from}` / `${__to}` — current time range as Unix ms
- `${__url.params}` — pass-through current URL query parameters

Dashboard-level links (top-right corner):

```json
{
  "links": [
    {
      "title": "Runbook",
      "url": "https://wiki.example.com/runbook",
      "icon": "external link",
      "targetBlank": true,
      "type": "link"
    }
  ]
}
```

---

## Annotations

Overlay deployment or incident events on time series panels:

```json
{
  "annotations": {
    "list": [
      {
        "builtIn": 1,
        "datasource": { "type": "grafana", "uid": "-- Grafana --" },
        "enable": true, "hide": true,
        "iconColor": "rgba(0, 211, 255, 1)",
        "name": "Annotations & Alerts",
        "type": "dashboard"
      },
      {
        "datasource": { "type": "prometheus", "uid": "${datasource}" },
        "expr": "changes(kube_deployment_status_observed_generation{namespace=~\"$namespace\", cluster=\"$cluster\"}[5m]) > 0",
        "name": "Deployments",
        "iconColor": "blue",
        "titleFormat": "Deploy: {{deployment}}"
      }
    ]
  }
}
```

---

## Transformations Reference

Use transformations to reshape query results client-side after data is fetched:

| Transformation | Purpose |
|----------------|---------|
| `merge` | Combine multiple queries into one table |
| `organize` | Rename, reorder, or hide columns |
| `calculateField` | Add computed columns (e.g. error %) |
| `filterByValue` | Show only rows matching a condition |
| `sortBy` | Sort results by a column |
| `groupBy` | Group rows and aggregate |
| `labelsToFields` | Convert Prometheus labels to table columns |
| `limit` | Cap the number of rows |

---

## MCP Tools Reference

| Tool | Purpose |
|------|---------|
| `list_datasources` | Find datasource UIDs by type |
| `list_prometheus_metric_names` | Discover available metrics (supports regex filter) |
| `list_prometheus_label_names` | List available labels for a metric |
| `list_prometheus_label_values` | Get values for a specific label |
| `query_prometheus` | Run PromQL queries (instant or range) |
| `search_dashboards` | Find existing dashboards by keyword |
| `get_dashboard_by_uid` | Retrieve full dashboard JSON (use as reference) |
| `get_dashboard_panel_queries` | Extract panel queries from a dashboard |
| `update_dashboard` | Create or update a dashboard |

### Exploring metrics before building panels

Workflow: `list_datasources` → get UID → `list_prometheus_metric_names` (regex filter) → `list_prometheus_label_names` → `list_prometheus_label_values` → `query_prometheus` to test expressions.

---

## Best Practices

### Scoping (CRITICAL)
- **Always include `cluster="$cluster"`** in every PromQL query — primary scope selector
- **Always include `namespace=~"$namespace"`** in every PromQL query — service filter
- **Always use `${datasource}` variable** in every panel and target — never hardcode a datasource UID
- **Use `.*groundcover.*` regex** on the datasource variable to filter to groundcover datasources

### Variables
- **`cluster` must be single-select** (`multi: false`, `includeAll: false`)
- **`namespace` must be multi-select** (`multi: true`, `includeAll: true`)
- **Set `refresh: 1`** on datasource and query variables so they update on dashboard load

### PromQL
- **Always `rate()` first, then `sum()`** — never aggregate counters before `rate()`
- **Include `by (le)` in histogram aggregations** — forgetting it produces NaN
- **Range must be >= 4x scrape interval** — for 60s scrape, use `[5m]` minimum
- **Use `rate()` for dashboards and alerts** — use `irate()` only for spike detection, never for alerting
- **Avoid division by zero** — use `/ (sum(...) > 0)` or `or vector(0)` patterns

### Layout and UX
- **Follow the information hierarchy** — Service Summary table + stats at top, time series in middle, details at bottom
- **Use row panels** to organize sections — keep dashboards scannable
- **Include `mean` and `max` in legend calcs** for time series panels
- **Use table legends** (`displayMode: "table"`) for dashboards with many series
- **Add panel descriptions** — every panel should have a `description` explaining what to look for
- **Add deployment annotations** — overlay deployment events on time series panels
- **Link related dashboards** with panel links using `${__field.labels.<name>}`

### Thresholds and colors
- **Use the standard color palette** for all thresholds: green → blue → yellow → red
- **Never assume threshold values** — always ask the user what values to use

### Dashboard settings
- **Set `refresh: "30s"`** as default auto-refresh interval
- **Use `"from": "now-6h"` as default time range**
- **Use `schemaVersion: 41`** for Grafana 11+
- **UID is permanent** — changing it creates a new dashboard instead of updating
- **Before creating a new dashboard**, search for existing ones to avoid duplicates
- **Tag dashboards meaningfully** — see tagging convention below

### Dashboard Tagging Convention

For the full best practices reference including PromQL patterns, annotations, linking, and transformations, see [references/panel-examples.md](references/panel-examples.md).

Every dashboard **must** include meaningful tags so it can be found later. Tag with: **service/namespace name**, **datasource type** (e.g. `groundcover`, `prometheus`), **metric sources/exporters** used (e.g. `envoy`, `blackbox`, `rabbitmq`), **scope** (e.g. `cells`, `nodes`), and **SRE pillars** covered (any subset of `availability`, `latency`, `error-rate`, `saturation`, `throughput`). Tags must be lowercase and hyphenated. See [references/panel-examples.md](references/panel-examples.md) for the full tagging reference.

Example tag set for an HTTP service dashboard covering all five pillars:

```json
"tags": [
  "service:account-settings",
  "groundcover",
  "envoy",
  "availability",
  "latency",
  "error-rate",
  "saturation",
  "throughput"
]
```

---

## Related Skills

- [`writing-prometheus-rules`](../writing-prometheus-rules/SKILL.md) — authoring `PrometheusRule` alerts and recording rules in `k8s_resources` charts. Every alert it produces should point back here via `annotations.dashboard_url`, and every label it relies on (`cluster`, `cell`, `region`, `namespace`, `pod`, `service`, `owner`, `severity`) should be either a variable or a template substitution on this dashboard.
- [`hsvmrule-migrate`](https://github.com/HiredScore/gitops/blob/master/.cursor/skills/hsvmrule-migrate/SKILL.md) — migrating services from legacy `metrics.prometheusRule` to the `hsvmrule` chart. When a service enables a bundled group (`httpServiceTemplate`, `celeryServiceTemplate`, `k8sPod`, `opensearchEngine`, `rabbitmq`, `redis`, `blackbox`), use the matrix in the "Alignment with PrometheusRule Alerts" section above to confirm the dashboard exposes the matching panels before merging.
- [Production Health](https://confluence.workday.com/display/HSINFRA/Production+Health) — the source-of-truth Confluence page describing the five Workday SRE monitoring pillars (Availability, Latency, Error Rate, Saturation, Throughput) that this skill enforces.
