# Groundcover Query Cookbook for FMA

Concrete gcQL and PromQL queries for each FMA phase. All queries target the **`user-groundcover`** MCP server.

Replace `<NAMESPACE>` with the service namespace (usually the service name).

---

## gcQL Syntax Rules (Critical)

- Queries **must** start with a filter or `*` (literal asterisk = match-all). A bare `| pipe` is **invalid**.
- Stats grouping: `stats by (field) count()` — **NOT** `stats count() by field`.
- Sort: `sort by (field desc)` — **NOT** `sort field desc`.
- Always include `| limit N` to bound result size.
- Time range is controlled via `start`/`end`/`period` parameters, never inside the query string.

---

## Phase 1 — Discovery (Architecture Components)

### 1a. Discover deployments, pods, and replicas

**Tool:** `query_entities`

```
kind:Deployment | filter namespace:<NAMESPACE> | fields name, namespace, ready_replicas, replicas | limit 50
```

```
kind:Pod | filter namespace:<NAMESPACE> status_phase:Running | fields name, node_name, status_phase | limit 100
```

### 1b. Discover available trace fields for the service

**Tool:** `search_traces_metadata`

```json
{ "keywords": ["<NAMESPACE>"], "period": "PT30M" }
```

### 1c. Discover available metrics for the service

**Tool:** `search_metrics_metadata`

```json
{ "keywords": ["<NAMESPACE>"], "period": "PT30M" }
```

### 1d. Discover available log fields

**Tool:** `search_logs_metadata`

```json
{ "keywords": ["<NAMESPACE>"], "period": "PT30M" }
```

### 1e. Discover available event fields

**Tool:** `search_events_metadata`

```json
{ "keywords": ["<NAMESPACE>"], "period": "PT30M" }
```

---

## Phase 2 — Dependency Mapping (Service-to-Service)

### 2a. Upstream callers (who calls this service)

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_SERVER | filter span_name!:*ping* | filter span_name!:*health* | stats by (peer.service) count() | limit 50
```

### 2b. Downstream dependencies (what this service calls)

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_CLIENT | filter span_name!:*ping* | filter span_name!:*health* | stats by (peer.service, net.peer.name) count() | limit 50
```

### 2c. Protocols and endpoints

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_name!:*ping* | filter span_name!:*health* | stats by (rpc.system, net.transport, http.method) count() | limit 50
```

---

## Phase 3 — Traffic Rates and Error Rates

### 3a. Request rate per service endpoint

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_SERVER | filter span_name!:*ping* | filter span_name!:*health* | stats by (span_name) count() | limit 50
```

### 3b. Error rate by HTTP status (5xx)

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_SERVER | filter http.status_code:5* | stats by (span_name, http.status_code) count() | limit 50
```

### 3c. gRPC error rate

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter rpc.system:grpc | filter rpc.grpc.status_code!:0 | stats by (span_name, rpc.grpc.status_code) count() | limit 50
```

### 3d. Latency distribution (slowest endpoints)

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_SERVER | filter span_name!:*ping* | filter span_name!:*health* | stats by (span_name) avg(duration_seconds) p95(duration_seconds) p99(duration_seconds) | limit 50
```

---

## Phase 4 — Resource Utilization

### 4a. Discover resource metrics

**Tool:** `query_metrics` (mode: `get_names`)

```json
{
  "mode": "get_names",
  "filter": "cpu",
  "clusters": ["services-production-big"],
  "period": "PT30M",
  "limit": 20
}
```

Repeat with filters: `memory`, `disk`, `network`, `restart`.

### 4b. CPU usage per pod

**Tool:** `query_metrics` (mode: `query_instant`)

```json
{
  "mode": "query_instant",
  "promql": "sum by (pod) (rate(container_cpu_usage_seconds_total{namespace=\"<NAMESPACE>\"}[5m]))",
  "clusters": ["services-production-big"],
  "period": "PT30M"
}
```

### 4c. Memory usage per pod

**Tool:** `query_metrics` (mode: `query_instant`)

```json
{
  "mode": "query_instant",
  "promql": "sum by (pod) (container_memory_working_set_bytes{namespace=\"<NAMESPACE>\"})",
  "clusters": ["services-production-big"],
  "period": "PT30M"
}
```

### 4d. Pod restart count

**Tool:** `query_metrics` (mode: `query_instant`)

Use metric names discovered via `get_names`. Common patterns:

```json
{
  "mode": "query_instant",
  "promql": "sum by (pod) (groundcover_kube_pod_container_status_restarts_total{namespace=\"<NAMESPACE>\"})",
  "clusters": ["services-production-big"],
  "period": "PT1H"
}
```

> Always verify metric names with `get_names` first — native groundcover metrics use the `groundcover_` prefix.

---

## Phase 5 — Failure Signals

### 5a. K8s warning events (OOMKills, crashes, failures)

**Tool:** `query_events` | **Period:** `PT6H`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter type:Warning | sort by (_time desc) | limit 100
```

### 5b. OOMKill events specifically

**Tool:** `query_events` | **Period:** `PT24H`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter reason:OOMKill* | sort by (_time desc) | limit 50
```

### 5c. Event breakdown by reason

**Tool:** `query_events` | **Period:** `PT24H`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter type:Warning | stats by (reason) count() | limit 30
```

### 5d. Active monitor issues

**Tool:** `query_issues` | **Period:** `PT24H`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter silenced:false | sort by (last_firing_start desc) | limit 30
```

### 5e. Monitor issue breakdown by monitor name

**Tool:** `query_issues` | **Period:** `PT7D`

```
* | filter k8s.namespace.name:<NAMESPACE> | stats by (monitor_name) count() | limit 30
```

---

## Phase 6 — High-Latency and Error Deep-Dive

### 6a. Slowest traces (top outliers)

**Tool:** `query_traces` | **Period:** `PT30M`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter span_kind:SPAN_KIND_SERVER | filter span_name!:*ping* | filter span_name!:*health* | sort by (duration_seconds desc) | limit 20
```

### 6b. Error traces with details

**Tool:** `query_traces` | **Period:** `PT1H`

```
* | filter k8s.namespace.name:<NAMESPACE> | filter status_code:STATUS_CODE_ERROR | sort by (_time desc) | limit 30
```

### 6c. Error rate trend over time

**Tool:** `query_metrics` (mode: `query_range`)

```json
{
  "mode": "query_range",
  "promql": "sum(rate(groundcover_span_total{namespace=\"<NAMESPACE>\", status_code=\"STATUS_CODE_ERROR\"}[5m]))",
  "clusters": ["services-production-big"],
  "period": "PT6H",
  "step": "5m"
}
```

> Metric names may differ — always verify with `get_names` using filter `span` or `error` first.

---

## Tips

- **Start narrow, widen if needed:** Begin with `PT15M`–`PT30M` for interactive queries. Use `PT6H`–`PT24H` only for events and issues.
- **Field discovery before deep queries:** Run `* | field_names` or use `search_*_metadata` tools before writing complex filters.
- **Filter health checks early:** Always exclude `/ping` and `/health` from trace analysis to avoid noise.
- **Metric names vary:** Always run `get_names` to discover the actual metric name before writing PromQL. Groundcover native metrics use `groundcover_` prefix.
- **Timestamps:** Traces return in the request timezone; metrics return in UTC.
