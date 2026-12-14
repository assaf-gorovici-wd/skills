# Unhealthy Application — Groundcover query catalog

gcQL and PromQL snippets used by the **Unhealthy Application** branch of `integration-investigate`. Substitute `<namespace>`, `<workload>`, `<env>`, and `<window>` with the values from the focus step (`namespace` is **required**; default `window` is `1h` for live state and `24h` for trend).

> **Backend** — every query below assumes the Groundcover `X-Backend-Id` was locked in preconditions §2 (`groundcover-mcp-backend`). Never run these against a different backend than the one tied to the incident's cell/region/environment.

> **Container scope** — for the integration workers (`hs_export`, `squid`, `hs_workflows`, `ats_actions`), the main application container is named **`integration`**. Add `container="integration"` to PromQL filters when correlating crash/usage metrics with resource decisions; for plain Kubernetes signals (`kube_pod_*`) the label is `pod` (regex `pod=~"<workload>.*"`).

## 1. Pod discovery (`query_entities`)

List pods in the namespace and rank by abnormal state. The first query is the workhorse — it returns one row per pod with the fields needed to fill the §2 discovery table.

```text
kind:Pod namespace:<namespace> | fields name, workload, status_phase, containers_ready, restart_count, waiting_reason, last_terminated_reason | limit 200
```

Only pods that are **not** healthy (use after the broad list to focus the report):

```text
kind:Pod namespace:<namespace> status_phase:!=Running | fields name, workload, status_phase, waiting_reason, last_terminated_reason | limit 100
```

```text
kind:Pod namespace:<namespace> containers_ready:false | fields name, workload, status_phase, restart_count, waiting_reason | limit 100
```

Field-name discovery if the cluster/version exposes different keys:

```text
kind:Pod namespace:<namespace> | field_names
```

### Workload-level health (Deployments / StatefulSets / DaemonSets)

A workload with `ready_replicas < replicas` is the fastest way to find the degraded one even when individual pods look fine in the live snapshot.

```text
kind:Deployment namespace:<namespace> | fields name, ready_replicas, replicas, available_replicas | limit 100
```

```text
kind:StatefulSet namespace:<namespace> | fields name, ready_replicas, replicas | limit 100
```

```text
kind:DaemonSet namespace:<namespace> | fields name, number_ready, desired_number_scheduled | limit 100
```

The live snapshot can flag a transient state — a rolling deployment, image pull warm-up, or a single replica restart. Before treating it as the incident, confirm the workload has been short of healthy replicas **sustainedly** over the window. A `min_over_time(... available)` whose value sits below `replicas` for most of the window — or a non-zero `max_over_time(... unavailable)` — confirms it isn't a deployment rollout.

```promql
min_over_time(
  kube_deployment_status_replicas_available{
    namespace="<namespace>",
    deployment="<workload>"
  }[<window>]
)
```

```promql
max_over_time(
  kube_deployment_status_replicas_unavailable{
    namespace="<namespace>",
    deployment="<workload>"
  }[<window>]
)
```

## 2. Namespace events (`query_events`)

Group warnings by reason to see the dominant failure mode in the namespace over the incident window. `BackOff` covers both `CrashLoopBackOff` and `ImagePullBackOff` — drill into a specific pod to disambiguate.

```text
* | filter k8s.namespace.name:<namespace> type:Warning | stats by (reason) count() | sort by (count desc) | limit 20
```

Latest warning events (read the messages for context):

```text
* | filter k8s.namespace.name:<namespace> type:Warning | sort by (_time desc) | limit 50
```

Filtered to a single workload's pods (involved-object name matches the workload prefix):

```text
* | filter k8s.namespace.name:<namespace> type:Warning involved_object.name:<workload>* | sort by (_time desc) | limit 50
```

Common `reason` values to look for: `BackOff`, `Failed`, `FailedScheduling`, `Unhealthy`, `OOMKilling`, `FailedMount`, `FailedAttachVolume`, `NodeNotReady`, `Evicted`.

## 3. Logs for a degraded workload (`query_logs`)

Error logs first; widen to warnings only if errors are empty. Substitute `<window>` for `period` (e.g. `PT1H`, `PT24H`).

```text
* | filter k8s.namespace.name:<namespace> workload:<workload> level:error | sort by (_time desc) | limit 100
```

```text
* | filter k8s.namespace.name:<namespace> workload:<workload> level:warning | sort by (_time desc) | limit 100
```

Error ratio per pod inside the workload (useful when only some replicas are unhealthy):

```text
* | filter k8s.namespace.name:<namespace> workload:<workload>
  | stats by (pod) count() as total, count() if (level:error) as errors
  | math errors / total * 100 as error_pct keep_existing
  | filter error_pct > 1
  | sort by (error_pct desc)
  | limit 20
```

Field-name discovery if the workload uses non-standard log labels:

```text
* | filter k8s.namespace.name:<namespace> workload:<workload> | field_names
```

## 4. Restart, readiness, and crash metrics (`query_metrics`)

These are the canonical Prometheus / Groundcover series that confirm the failure mode classification in §3.

### Restarts (Kubernetes state)

Total restarts per pod in the incident window:

```promql
sum by (pod) (
  increase(
    kube_pod_container_status_restarts_total{
      namespace="<namespace>",
      pod=~"<workload>.*"
    }[<window>]
  )
)
```

Aggregated across the workload (one number to put in the findings):

```promql
sum(
  increase(
    kube_pod_container_status_restarts_total{
      namespace="<namespace>",
      pod=~"<workload>.*"
    }[<window>]
  )
)
```

### Readiness (intermittent vs persistent)

A series whose minimum is `0` over the window has been **not ready** at least once. Compare avg vs min to distinguish flapping from persistent failure.

```promql
min_over_time(
  kube_pod_container_status_ready{
    namespace="<namespace>",
    pod=~"<workload>.*"
  }[<window>]
)
```

```promql
avg_over_time(
  kube_pod_container_status_ready{
    namespace="<namespace>",
    pod=~"<workload>.*"
  }[<window>]
)
```

### Waiting reasons (CrashLoopBackOff / ImagePullBackOff / …)

Reports which `reason` the container is stuck in **right now** — `1` means at least one container is in that state. Useful as a current-state probe alongside the `query_entities` snapshot.

```promql
max by (reason, pod) (
  kube_pod_container_status_waiting_reason{
    namespace="<namespace>",
    pod=~"<workload>.*"
  }
) > 0
```

### Container crashes (Groundcover)

Total crash events in the window, grouped by reason — this is how you decide whether the unhealthy app is actually an **OOM** in disguise (and should jump to the escape hatch in §4 of the SKILL).

```promql
sum by (crash_reason) (
  increase(
    groundcover_container_crash_count{
      namespace="<namespace>",
      workload="<workload>",
      container="integration"
    }[<window>]
  )
)
```

OOM-specific count (drop into the SKILL §4 escape-hatch decision):

```promql
sum(
  increase(
    groundcover_container_crash_count{
      crash_reason="OOMKilled",
      namespace="<namespace>",
      workload="<workload>",
      container="integration"
    }[<window>]
  )
)
```

### Memory / CPU pressure (escape-hatch signals only)

These are **enough to decide whether to switch branches**, not enough to recommend resource changes — `validate-account-resources` owns the full analysis. Filter on `container="integration"` to ignore sidecars.

```promql
max_over_time(
  groundcover_container_memory_used_percent{
    namespace="<namespace>",
    workload="<workload>",
    container="integration"
  }[<window>]
)
```

Pair the throttling query with peak CPU usage — the SKILL §4 escape hatch fires only when **both** signals are elevated; throttling alone can spike briefly without sustained saturation.

```promql
max_over_time(
  groundcover_container_cpu_usage_percent{
    namespace="<namespace>",
    workload="<workload>",
    container="integration"
  }[<window>]
)
```

```promql
avg_over_time(
  groundcover_container_cpu_throttled_rate_millis{
    namespace="<namespace>",
    workload="<workload>",
    container="integration"
  }[<window>]
)
```

## 5. Cross-pod summary (one query per workload)

When the workload has many replicas, this single gcQL on logs gives a per-pod error breakdown plus the most recent error line — usually faster than chasing individual pod logs.

```text
* | filter k8s.namespace.name:<namespace> workload:<workload>
  | stats by (pod)
      count() as total,
      count() if (level:error) as errors,
      row_max(_time, content) as latest_error
  | math errors / total * 100 as error_pct keep_existing
  | filter errors > 0
  | sort by (errors desc)
  | limit 20
```

## 6. Label hints

| Surface | Common labels |
|---------|---------------|
| `query_entities` (Pod / Deployment / …) | `name`, `namespace`, `workload`, `status_phase`, `containers_ready`, `restart_count`, `waiting_reason`, `last_terminated_reason`, `ready_replicas`, `replicas` |
| `query_events` | `k8s.namespace.name`, `type`, `reason`, `involved_object.name`, `involved_object.kind`, `message`, `_time` |
| `query_logs` | `k8s.namespace.name`, `workload`, `pod`, `service.name`, `level`, `content`, `_time` |
| `kube_pod_*` (PromQL) | `namespace`, `pod`, `container`, `reason` |
| `groundcover_container_*` (PromQL) | `namespace`, `workload`, `pod`, `container`, `crash_reason`, `env`, `cluster` |

Drop filters that return empty series — label availability varies by cluster and scrape config.
