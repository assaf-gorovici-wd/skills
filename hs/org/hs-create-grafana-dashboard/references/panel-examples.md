# Panel Examples

Full JSON examples for common Grafana panel types. All panels reference `${datasource}` — never hardcode a datasource UID. All PromQL queries **must** include `cluster="$cluster"` and `namespace=~"$namespace"` to scope to the selected cluster/cell and service(s).

## Service Summary Table Panel

Full JSON for the required Service Summary table that must appear at `y: 0` on every dashboard. Uses multiple instant queries merged into a single view.

```json
{
  "type": "table",
  "title": "Service Summary",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 6, "w": 24, "x": 0, "y": 0 },
  "fieldConfig": {
    "defaults": {
      "custom": { "align": "center", "cellOptions": { "type": "auto" }, "inspect": false },
      "thresholds": {
        "mode": "absolute",
        "steps": [{ "color": "green", "value": null }]
      }
    },
    "overrides": [
      {
        "matcher": { "id": "byName", "options": "Exporter Up" },
        "properties": [
          { "id": "mappings", "value": [
            { "type": "value", "options": { "1": { "text": "true", "color": "green" }, "0": { "text": "false", "color": "red" } } }
          ]},
          { "id": "custom.width", "value": 100 }
        ]
      },
      {
        "matcher": { "id": "byName", "options": "RPS" },
        "properties": [{ "id": "unit", "value": "reqps" }, { "id": "custom.width", "value": 90 }]
      },
      {
        "matcher": { "id": "byName", "options": "5xx Errors" },
        "properties": [
          { "id": "unit", "value": "reqps" },
          { "id": "custom.width", "value": 100 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "yellow", "value": "<ask_user>" }, { "color": "red", "value": "<ask_user>" }
          ]}}
        ]
      },
      {
        "matcher": { "id": "byName", "options": "4xx Errors" },
        "properties": [
          { "id": "unit", "value": "reqps" },
          { "id": "custom.width", "value": 100 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "blue", "value": "<ask_user>" }, { "color": "yellow", "value": "<ask_user>" }, { "color": "red", "value": "<ask_user>" }
          ]}}
        ]
      },
      {
        "matcher": { "id": "byRegexp", "options": "P(50|95|99)" },
        "properties": [
          { "id": "unit", "value": "s" },
          { "id": "custom.width", "value": 80 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "blue", "value": "<ask_user>" }, { "color": "yellow", "value": "<ask_user>" }, { "color": "red", "value": "<ask_user>" }
          ]}}
        ]
      },
      {
        "matcher": { "id": "byName", "options": "CPU Used / Set" },
        "properties": [
          { "id": "unit", "value": "percent" },
          { "id": "custom.width", "value": 120 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "blue", "value": "<ask_user>" }, { "color": "yellow", "value": "<ask_user>" }, { "color": "red", "value": "<ask_user>" }
          ]}}
        ]
      },
      {
        "matcher": { "id": "byName", "options": "Memory Used / Set" },
        "properties": [
          { "id": "unit", "value": "percent" },
          { "id": "custom.width", "value": 140 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "blue", "value": "<ask_user>" }, { "color": "yellow", "value": "<ask_user>" }, { "color": "red", "value": "<ask_user>" }
          ]}}
        ]
      },
      {
        "matcher": { "id": "byName", "options": "OOM (24h)" },
        "properties": [
          { "id": "unit", "value": "short" },
          { "id": "custom.width", "value": 100 },
          { "id": "thresholds", "value": { "mode": "absolute", "steps": [
            { "color": "green", "value": null }, { "color": "red", "value": 1 }
          ]}}
        ]
      }
    ]
  },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "min(up{namespace=~\"$namespace\", cluster=\"$cluster\"}) by (namespace)",
      "format": "table", "instant": true, "refId": "A"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(http_requests_total{namespace=~\"$namespace\", cluster=\"$cluster\"}[5m])) by (namespace)",
      "format": "table", "instant": true, "refId": "B"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(http_requests_total{namespace=~\"$namespace\", cluster=\"$cluster\", status=~\"5..\"}[5m])) by (namespace)",
      "format": "table", "instant": true, "refId": "C"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(http_requests_total{namespace=~\"$namespace\", cluster=\"$cluster\", status=~\"4..\"}[5m])) by (namespace)",
      "format": "table", "instant": true, "refId": "D"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "histogram_quantile(0.50, sum(rate(http_request_duration_seconds_bucket{namespace=~\"$namespace\", cluster=\"$cluster\"}[5m])) by (le, namespace))",
      "format": "table", "instant": true, "refId": "E"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{namespace=~\"$namespace\", cluster=\"$cluster\"}[5m])) by (le, namespace))",
      "format": "table", "instant": true, "refId": "F"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "histogram_quantile(0.99, sum(rate(http_request_duration_seconds_bucket{namespace=~\"$namespace\", cluster=\"$cluster\"}[5m])) by (le, namespace))",
      "format": "table", "instant": true, "refId": "G"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(groundcover_container_cpu_usage_percent{namespace=~\"$namespace\", cluster=\"$cluster\"}) by (namespace)",
      "format": "table", "instant": true, "refId": "H"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(groundcover_container_memory_used_percent{namespace=~\"$namespace\", cluster=\"$cluster\"}) by (namespace)",
      "format": "table", "instant": true, "refId": "I"
    },
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(increase(kube_pod_container_status_last_terminated_reason{namespace=~\"$namespace\", cluster=\"$cluster\", reason=\"OOMKilled\"}[24h])) by (namespace)",
      "format": "table", "instant": true, "refId": "J"
    }
  ],
  "transformations": [
    { "id": "merge", "options": {} },
    {
      "id": "organize",
      "options": {
        "excludeByName": { "Time": true, "le": true },
        "renameByName": {
          "namespace": "Service",
          "Value #A": "Exporter Up",
          "Value #B": "RPS",
          "Value #C": "5xx Errors",
          "Value #D": "4xx Errors",
          "Value #E": "P50",
          "Value #F": "P95",
          "Value #G": "P99",
          "Value #H": "CPU Used / Set",
          "Value #I": "Memory Used / Set",
          "Value #J": "OOM (24h)"
        }
      }
    }
  ]
}
```

---

## Time Series Panel

```json
{
  "type": "timeseries",
  "title": "Request Rate",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 8, "w": 12, "x": 0, "y": 0 },
  "fieldConfig": {
    "defaults": {
      "unit": "reqps",
      "color": { "mode": "palette-classic" },
      "custom": {
        "drawStyle": "line",
        "fillOpacity": 10,
        "lineWidth": 1,
        "showPoints": "never",
        "spanNulls": false
      },
      "thresholds": {
        "mode": "absolute",
        "steps": [
          { "color": "green", "value": null }
        ]
      }
    }
  },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(my_metric_total{cluster=\"$cluster\", namespace=~\"$namespace\"}[5m])) by (namespace, pod)",
      "legendFormat": "{{namespace}}/{{pod}}",
      "refId": "A"
    }
  ],
  "options": {
    "legend": {
      "calcs": ["mean", "max"],
      "displayMode": "table",
      "placement": "bottom",
      "showLegend": true
    },
    "tooltip": { "mode": "multi", "sort": "desc" }
  }
}
```

## Stat Panel

```json
{
  "type": "stat",
  "title": "Total Requests/sec",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 4, "w": 6, "x": 0, "y": 0 },
  "fieldConfig": {
    "defaults": {
      "unit": "reqps",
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
  },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(my_metric_total{cluster=\"$cluster\", namespace=~\"$namespace\"}[5m]))",
      "refId": "A"
    }
  ],
  "options": {
    "colorMode": "value",
    "graphMode": "area",
    "reduceOptions": { "calcs": ["lastNotNull"], "fields": "", "values": false }
  }
}
```

## Table Panel

```json
{
  "type": "table",
  "title": "Summary Table",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 4, "w": 24, "x": 0, "y": 0 },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(rate(my_metric_total{cluster=\"$cluster\", namespace=~\"$namespace\"}[5m])) by (namespace)",
      "format": "table",
      "instant": true,
      "refId": "A"
    }
  ],
  "transformations": [
    { "id": "merge", "options": {} },
    {
      "id": "organize",
      "options": {
        "excludeByName": { "Time": true },
        "renameByName": { "Value #A": "Requests/sec" }
      }
    }
  ]
}
```

## Gauge Panel

```json
{
  "type": "gauge",
  "title": "CPU Utilization",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 6, "w": 6, "x": 0, "y": 0 },
  "fieldConfig": {
    "defaults": {
      "unit": "percent",
      "min": 0,
      "max": 100,
      "thresholds": {
        "mode": "absolute",
        "steps": [
          { "color": "green", "value": null },
          { "color": "blue", "value": 50 },
          { "color": "yellow", "value": 70 },
          { "color": "red", "value": 90 }
        ]
      }
    }
  },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(groundcover_container_cpu_usage_percent{cluster=\"$cluster\", namespace=~\"$namespace\"}) by (namespace)",
      "refId": "A"
    }
  ],
  "options": {
    "reduceOptions": { "calcs": ["lastNotNull"] },
    "showThresholdLabels": false,
    "showThresholdMarkers": true
  }
}
```

## Bar Gauge Panel

```json
{
  "type": "bargauge",
  "title": "Top Services by RPS",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 8, "w": 12, "x": 0, "y": 0 },
  "fieldConfig": {
    "defaults": {
      "unit": "reqps",
      "thresholds": {
        "mode": "absolute",
        "steps": [
          { "color": "green", "value": null },
          { "color": "yellow", "value": "<ask_user>" },
          { "color": "red", "value": "<ask_user>" }
        ]
      }
    }
  },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "topk(10, sum(rate(http_requests_total{cluster=\"$cluster\", namespace=~\"$namespace\"}[5m])) by (namespace))",
      "legendFormat": "{{namespace}}",
      "instant": true,
      "refId": "A"
    }
  ],
  "options": {
    "reduceOptions": { "calcs": ["lastNotNull"] },
    "orientation": "horizontal",
    "displayMode": "gradient",
    "showUnfilled": true
  }
}
```

## Heatmap Panel

Use for histogram bucket distributions over time (e.g. request duration):

```json
{
  "type": "heatmap",
  "title": "Request Duration Distribution",
  "datasource": { "type": "prometheus", "uid": "${datasource}" },
  "gridPos": { "h": 8, "w": 24, "x": 0, "y": 0 },
  "targets": [
    {
      "datasource": { "type": "prometheus", "uid": "${datasource}" },
      "expr": "sum(increase(http_request_duration_seconds_bucket{cluster=\"$cluster\", namespace=~\"$namespace\"}[5m])) by (le)",
      "format": "heatmap",
      "legendFormat": "{{le}}",
      "refId": "A"
    }
  ],
  "options": {
    "calculate": false,
    "cellGap": 1,
    "color": { "mode": "scheme", "scheme": "Oranges", "steps": 64 },
    "yAxis": { "unit": "s" },
    "tooltip": { "show": true }
  }
}
```

## Row Panel (Section Separator)

```json
{
  "type": "row",
  "title": "Section Title",
  "collapsed": false,
  "gridPos": { "h": 1, "w": 24, "x": 0, "y": 0 },
  "panels": []
}
```

## Grid Positioning (`gridPos`)

- `w`: width in grid units (max 24 per row)
- `h`: height in grid units
- `x`: horizontal position (0–23)
- `y`: vertical position (auto-increment, increases as you add rows)

Common layouts:
- Full width: `w: 24, x: 0`
- Half width side-by-side: `w: 12, x: 0` and `w: 12, x: 12`
- Quarter width: `w: 6` (4 across)

## Common Field Units

| Unit key | Display | Use for |
|----------|---------|---------|
| `reqps` | requests/sec | Request rates |
| `ops` | ops/sec | Operation rates |
| `percent` | % | Percentage values (0-100) |
| `percentunit` | % | Fraction values (0.0-1.0 displayed as %) |
| `ms` | milliseconds | Short durations |
| `s` | seconds | Longer durations |
| `dtdurationms` | duration | Duration in ms (shows as "1h 2m 3s") |
| `Bps` | bytes/sec | Throughput |
| `bytes` | bytes | Storage (auto-scales to KB/MB/GB) |
| `decbytes` | bytes | Decimal bytes (1 KB = 1000 B) |
| `short` | number | Compact number (1.2k, 3.4M) |
| `none` | raw | Raw number |

## Full Dashboard JSON Skeleton

Copy this as the starting point for any new dashboard. Replace `my-dashboard-uid`, `My Dashboard Title`, and `my-service` with actual values.

```json
{
  "uid": "my-dashboard-uid",
  "title": "My Dashboard Title",
  "tags": ["<service-name>", "<datasource-type>", "<metric-source>", "<scope>"],
  "timezone": "",
  "schemaVersion": 40,
  "editable": true,
  "refresh": "30s",
  "time": { "from": "now-6h", "to": "now" },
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
        "datasource": { "type": "prometheus", "uid": "${datasource}" },
        "definition": "label_values(up, cluster)",
        "query": { "query": "label_values(up, cluster)", "refId": "StandardVariableQuery" },
        "refresh": 1,
        "includeAll": false,
        "multi": false
      },
      {
        "name": "namespace",
        "label": "Service",
        "type": "query",
        "datasource": { "type": "prometheus", "uid": "${datasource}" },
        "definition": "label_values(up{cluster=\"$cluster\"}, namespace)",
        "query": { "query": "label_values(up{cluster=\"$cluster\"}, namespace)", "refId": "StandardVariableQuery" },
        "refresh": 1,
        "includeAll": true,
        "multi": true
      }
    ]
  },
  "panels": [],
  "annotations": {
    "list": [
      {
        "builtIn": 1,
        "datasource": { "type": "grafana", "uid": "-- Grafana --" },
        "enable": true,
        "hide": true,
        "iconColor": "rgba(0, 211, 255, 1)",
        "name": "Annotations & Alerts",
        "type": "dashboard"
      }
    ]
  }
}
```

### Dashboard Tagging Convention

Tags make dashboards searchable and filterable in Grafana. Every dashboard **must** include tags from each of these categories:

| Category | What to tag | Examples |
|----------|-------------|---------|
| **Service / namespace** | The Kubernetes namespace(s) or service name(s) the dashboard monitors | `envoy-egress-proxy`, `tenant-mapping-reader`, `ps-hub` |
| **Datasource type** | The datasource used in the dashboard | `groundcover`, `prometheus`, `loki` |
| **Metric sources** | The key metric families or exporters used in panels | `envoy`, `blackbox`, `kube-state-metrics`, `node-exporter`, `rabbitmq` |
| **Scope** | Broad category for the dashboard's domain | `cells`, `nodes`, `ingress-proxy`, `egress-proxy` |

**Example:**

```json
"tags": ["envoy-egress-proxy", "groundcover", "envoy", "cells"]
```

**Rules:**
- Tags must be **lowercase**, **hyphenated** (no spaces, no camelCase)
- Always include at least one tag per category above
- Add the exporter/metric family name when the dashboard relies on a specific exporter (e.g. `blackbox`, `rabbitmq`, `postgres-exporter`)
- Tags should help someone searching Grafana find this dashboard by datasource, metric type, or service name

### Dashboard UID conventions

- Use lowercase, hyphens: `my-service-overview`, `envoy-egress-proxy-groundcover`
- Keep it short and descriptive
- The UID is permanent — changing it creates a new dashboard instead of updating

---

## Best Practices (from [grafana/skills](https://github.com/grafana/skills) and [wshobson/agents](https://github.com/wshobson/agents))

### Information hierarchy

Arrange panels top-to-bottom by importance:

1. **Top** — Service Summary table + stat panels (critical numbers at a glance)
2. **Middle** — Time series panels (key trends: request rate, latency, error rate)
3. **Bottom** — Detailed breakdowns (tables, heatmaps, per-pod views)

### RED method (for services)

Every service dashboard should cover:
- **Rate** — requests per second
- **Errors** — error rate (5xx, 4xx)
- **Duration** — latency percentiles (P50, P95, P99)

### USE method (for resources)

Every resource/infrastructure dashboard should cover:
- **Utilization** — % of resource in use (CPU, memory, disk)
- **Saturation** — queue depth, wait time, throttling
- **Errors** — hardware/resource errors, OOM kills

### PromQL patterns

- **Always `rate()` first, then `sum()`** — never aggregate counters before applying `rate()`, it destroys monotonicity
- **Include `by (le)` in histogram aggregations** — forgetting it makes `histogram_quantile` return NaN
- **Avoid division by zero** — use `/ (sum(...) > 0)` or `or vector(0)` patterns
- **Range must be ≥ 4x scrape interval** — for 60s scrape, use `[5m]` minimum
- **Use `rate()` for dashboards and alerts, `irate()` only for spike detection** — never use `irate()` for alerting

### Panel descriptions

Add a short description to every panel explaining what the metric means and what to look for. Users hovering over the `(i)` icon should understand the panel without external docs.

```json
{
  "description": "5xx error rate as a fraction of total requests. Values above 0.01 indicate a service issue."
}
```

### Dashboard linking

Link related dashboards so users can drill down:

```json
{
  "links": [
    {
      "title": "Service Details",
      "url": "/d/service-details?var-namespace=${__field.labels.namespace}",
      "targetBlank": false
    }
  ]
}
```

Built-in link variables: `${__field.labels.<name>}`, `${__value.raw}`, `${__from}`, `${__to}`

### Annotations

Overlay deployment or incident events on time series panels:

```json
{
  "annotations": {
    "list": [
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

### Transformations

Use transformations to reshape query results client-side:

| Transformation | Purpose |
|----------------|---------|
| `merge` | Combine multiple queries into one table |
| `organize` | Rename, reorder, or hide columns |
| `calculateField` | Add computed columns (e.g. error %) |
| `filterByValue` | Show only rows matching a condition |
| `sortBy` | Sort results by a column |
| `groupBy` | Group rows and aggregate |
| `labelsToFields` | Convert Prometheus labels to table columns |

---

## PromQL Quick Reference

### Instant selectors

```promql
up{cluster="$cluster", namespace=~"$namespace"}
http_requests_total{job=~"api.*", status=~"5.."}
http_requests_total{status!="200"}
```

### Rate and aggregation

```promql
# Per-second rate
rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])

# Sum by label (rate first, then sum)
sum(rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])) by (namespace)

# Increase (total count over window)
increase(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[1h])

# Top-K
topk(5, sum(rate(http_requests_total{cluster="$cluster"}[5m])) by (namespace))
```

### Histogram quantiles

```promql
# P99 — MUST include by (le)
histogram_quantile(0.99,
  sum(rate(http_request_duration_seconds_bucket{cluster="$cluster", namespace=~"$namespace"}[5m]))
  by (le, namespace)
)
```

### Error rate

```promql
sum(rate(http_requests_total{status=~"5..", cluster="$cluster", namespace=~"$namespace"}[5m]))
/
(sum(rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])) > 0) * 100
```

### Resource saturation

```promql
# CPU usage %
100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle", cluster="$cluster"}[5m])) * 100)

# Memory usage
node_memory_MemTotal_bytes{cluster="$cluster"} - node_memory_MemAvailable_bytes{cluster="$cluster"}

# Predict disk full in 24h
predict_linear(node_filesystem_free_bytes{cluster="$cluster"}[6h], 24*3600) < 0
```

### Offset (comparison over time)

```promql
# Compare current rate vs 1 hour ago
rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m])
/
rate(http_requests_total{cluster="$cluster", namespace=~"$namespace"}[5m] offset 1h)
```

### Absence and staleness

```promql
absent(up{job="my-service", cluster="$cluster"})
changes(up{job="my-service", cluster="$cluster"}[5m]) == 0
```
