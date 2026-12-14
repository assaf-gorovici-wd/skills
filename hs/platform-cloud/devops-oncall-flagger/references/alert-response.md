# FlaggerMetricsMissing — Alert Response Reference

Source of truth for the exact detection query, links, and deployment topology behind
the `FlaggerMetricsMissing` alert. Extracted from the alert's raw Slack payload and
from `k8s_resources/infra-references/flagger/helm/values.yaml`.

## Alert definition

```yaml
# k8s_resources/infra-references/flagger/helm/values.yaml (prometheusRule.groups.flagger-5m.rules.FlaggerMetricsMissing)
expr: absent(flagger_info{namespace="flagger"}) == 1
for: 10m
labels:
  owner: ops
  severity: critical
annotations:
  summary: Flagger metrics missing
  description: >
    Flagger metrics are missing which means that the controller is not
    running or not reachable.
```

- **Alertgroup:** `flagger-5m.rules` (5m evaluation interval).
- **Labels seen in production:** `namespace=flagger`, `owner=ops`, `severity=critical`,
  plus per-cluster labels `cluster`, `cell`, `awsRegion`, `awsAccountId`,
  `groundcover_ds`.
- **Datasource:** VictoriaMetrics per-cell (`groundcover_ds` label, e.g.
  `gc-us-production-vm`), queried through Groundcover/Grafana Explore.

## Exact PromQL used by the alert's own "Query"/"Dashboard" links

```
absent(flagger_info{namespace="flagger"}) == 1
```

Grafana Explore URL pattern (per cell, `groundcover-<cell-datasource>` datasource):

```
https://grafana.cplane.omcomcom.com/explore?left={"datasource":"groundcover-<ds>","queries":[{"expr":"absent(flagger_info%7Bnamespace%3D%5C"flagger%5C"%7D)+%3D%3D+1","refId":"A"}],"range":{"from":"<epoch_ms>","to":"now"}}
```

Silence URL pattern (per cluster, via that cell's vmalertmanager):

```
https://vmalertmanager-<cell>.<environment>.omcomcom.com/#/silences/new?filter={awsRegion="<region>", cluster="<cluster>", namespace="flagger", alertname="FlaggerMetricsMissing"}
```

Logs (Groundcover, per cluster/backend):

```
https://app.groundcover.com/logs?backendId=<backend-id>&src_cluster=<cluster>&filters=["namespace:flagger"]
```

## Deployment topology

Flagger is deployed **once per dplane cell cluster** (not per-service, not on cplane)
via the `flagger` `ApplicationSet` in `k8s_resources/applications/common/mixed/flagger-application.yaml`:

- Targets every cluster labeled `role=dplane` and `environment` in
  `legacy|production|preprod|dev` that is **not** managed by a per-cell ArgoCD
  (`cellArgocdEnabled != "true"`).
- Chart source: `infra-references/flagger/helm` in `k8s_resources`, `releaseName:
  flagger`, namespace `flagger`.
- Runs with `leaderElection.enabled: true`, `replicaCount: 2` — a Flagger outage
  usually means **both** replicas are down, not a single-pod blip.
- `flagger.metricsServer` points at the cell's own VictoriaMetrics
  (`http://vmsingle-victoria-metrics.victoria-metrics.svc.cluster.local:8428`) —
  Flagger's own controller metrics are exposed for Prometheus/VM to scrape via a
  `ServiceMonitor` (`serviceMonitor.enabled: true`), separate from the metrics
  server Flagger queries for canary analysis.

Individual **application** Helm charts (e.g. `gitops/screenit`,
`gitops/account-settings`) configure their own `flagger.canary` block (service
port/name, `progressDeadlineSeconds`, `analysis` thresholds) which the app's own
`onechart`-based chart renders into a `Canary` custom resource
(`canaries.flagger.app`) **in the application's own namespace** — these `Canary`
resources are what Flagger's controller watches and drives; they are a separate
concern from the controller's own `FlaggerMetricsMissing` health.

## Root cause classes (in priority order)

1. **Controller pod down** — `CrashLoopBackOff`, `OOMKilled`, or `Pending`/unschedulable
   on both `flagger` deployment replicas in the `flagger` namespace. Most common after
   a resource limit bump-needed event or a bad image tag on `docker-images-release...
   /fluxcd/flagger`.
2. **Scrape misconfiguration** — controller pod is healthy but the `ServiceMonitor` or
   its backing `Service` in the `flagger` namespace is missing/mislabeled, so
   VictoriaMetrics never scrapes `flagger_info` in the first place.
3. **Scrape target unreachable** — pod is `Running`/`Ready` but the `/metrics` HTTP
   endpoint on the controller container doesn't respond or doesn't expose
   `flagger_info` (e.g. `NetworkPolicy` blocking the VM scraper, wrong port after a
   chart change).

## Remediation

1. Confirm the affected cluster from the alert's `cluster`/`cell` labels, then run
   `scripts/check-flagger-health.sh --context <cluster>`.
2. **P0 controller-down:** `kubectl --context <ctx> -n flagger get pods -o wide`;
   `kubectl --context <ctx> -n flagger logs <pod> --previous --tail=200` for the
   crash reason; if `OOMKilled`, bump `resources.limits.memory` in
   `k8s_resources/infra-references/flagger/helm/values.yaml` (`flagger.resources`)
   for that cluster's values overlay and re-sync via ArgoCD.
3. **P0 scrape-misconfig:** `kubectl --context <ctx> -n flagger get servicemonitor,svc
   -o yaml` — confirm labels match what the cell's VictoriaMetrics/vmagent
   `serviceMonitorSelector` expects; compare against a healthy cell's `flagger`
   namespace as a reference.
4. **P1 self-metrics-broken:** check for a recently-applied `NetworkPolicy` in the
   `flagger` namespace, and confirm the container port in `flagger.resources`/chart
   values still matches the `Service`/`ServiceMonitor` target port.
5. **P2 canary-rollout (informational):** a `Failed` `Canary` is a symptom of the
   controller outage impacting real rollouts, not a separate root cause — mention it
   in the report so on-call knows which app rollouts stalled, but do not chase it as
   the primary fix.
6. Once the controller pod is `Running`/`Ready` and scraping resumes,
   `flagger_info{namespace="flagger"}` reappears and the alert self-resolves after
   the next `flagger-5m.rules` evaluation (no manual alert resolution needed).
