# Typeahead ALB + Route-Error Alert Response Guidance

Synthesized from the raw `summary`/`description` fields and PromQL in the mined
alert JSONs for `ALBUnhealthyHostsHighCritical` and `Service5xxErrorRatePerRouteHigh`
(production) and the live rule definitions in
[`gitops/typeahead-service/helm/values.yaml`](../../../../../gitops/typeahead-service/helm/values.yaml)
(`hsvmrule.metrics.defaultRules.customGroups`).

## Alert catalog

All alerts below belong to `owner=ops`, evaluated on `interval: 5m` (ALB group) or
`5m`/`30m` `for:` windows (OTEL group), production `us-east-1` only.

### ALB target-group health (`typeahead-service-rules.rules`)

| Alert | Severity | PromQL | Threshold |
|---|---|---|---|
| `ALBUnhealthyHostsHigh` | warning | `max by(dimension_LoadBalancer)(aws_applicationelb_un_healthy_host_count_sum{dimension_TargetGroup=~".*typeahea.*"})` | `> 1` for 5m |
| `ALBUnhealthyHostsHighCritical` | critical | same metric | `> 2` for 5m |
| `ALB5xxErrorsHighCriticalPercentage` | critical | `increase(aws_applicationelb_httpcode_target_5_xx_count_sum{dimension_TargetGroup=~".*type.*", dimension_LoadBalancer=~".*prodpub.*"}[1m]) / 4 / increase(aws_applicationelb_request_count_per_target_sum{...}[1m]) * 100` | `> 2%` for 5m |
| `TypeaheadLatencyCritical` / `Warning` | critical/warning | `max by(dimension_LoadBalancer)(aws_applicationelb_target_response_time_average{dimension_TargetGroup=~".*typeahea.*"})` | `> 2s` / `> 0.5s` |
| `HighRequestCount` / `Critical` | warning/critical | `aws_applicationelb_request_count_average{dimension_TargetGroup=~".*typeahea.*"}` | `> 50` / `> 150` |

**Scope confirmed from mined alerts:** all 5 sampled `ALBUnhealthyHostsHighCritical`
alerts carry `dimension_TargetGroup=~".*typeahea.*"` in the underlying rule and fired
with the identical `dimension_LoadBalancer` (`app/k8s-albinternal-2eb5a023d5/9171634ce2c15c6c`)
across 5 different production cells (`0001`, `0003`, `0004`, `0005`, `0006`) within a
~7-minute window — this reads as **one correlated incident on a shared internal ALB**
serving multiple cells' typeahead target groups, not independent per-cell noise. The
target-group regex is typeahead-specific (not a generic "any ALB" alert), which is why
this skill is scoped to typeahead-service rather than named generically.

### Per-route application errors (`typeahead-service-otel-rules.rules`)

| Alert | Severity | Metric | Threshold |
|---|---|---|---|
| `Service4xxErrorRatePerRouteHigh` | warning | per-route 4xx rate (excl. 400/404/422) | `> 5%` for 30m |
| `Service5xxErrorRatePerRouteHigh` | critical | per-route 5xx rate, `http_server_request_duration_seconds_count{namespace="typeahead-service"}` | `> 2%` for 10m |
| `ServiceLatencyP50/P99HighPerRoute` | warning/critical | per-route p50/p99 latency on 2xx | `> 100ms` / `> 500ms` / `> 2s` |
| `ServiceRpsDrop` | warning | 5m RPS vs 1h baseline | `< 50%` of baseline (baseline `> 0.1 rps`) |
| `Service404RateSpike` | warning | 5m 404 rate vs 1h baseline | `> 3x` baseline |

The one mined `Service5xxErrorRatePerRouteHigh` sample fired on route
`/v2/query/skills` on the legacy `services-production-big` cluster (cell `0000`) —
a single, isolated occurrence (not a widespread pattern like the ALB alerts).

## Response playbook

1. **Identify scope** — is this one cell or several? Multiple `ALBUnhealthyHostsHighCritical`
   alerts firing near-simultaneously across cells sharing the same `dimension_LoadBalancer`
   usually means a platform-wide event (node group rollout, AZ issue, shared ALB config
   change) rather than N independent app bugs. Check `scripts/check-target-health.sh`
   output per cell to confirm whether the same load balancer/target-group pattern recurs.
2. **ALB layer (`ALBUnhealthyHostsHigh[Critical]`)** — run
   `scripts/check-target-health.sh` for the affected cell(s). If `unhealthyCount > 2`,
   correlate with `scripts/correlate-unhealthy-pods.sh` to find the actual pod(s) behind
   the failing target IPs and inspect readiness/liveness probe failures
   (`readinessProbe: /health`, `livenessProbe: /ping` — see
   [`gitops/typeahead-service/helm/values.yaml`](../../../../../gitops/typeahead-service/helm/values.yaml)).
   Common causes: pod OOMKilled/CrashLoopBackOff, node drain/rollout, HPA scale-down
   racing with ALB deregistration delay, or a bad deploy failing `/health`.
3. **ALB-level 5xx (`ALB5xxErrorsHighCriticalPercentage`)** — run
   `scripts/check-route-5xx.sh` to get the CloudWatch-derived ALB 5xx percentage
   (deterministic, no metrics-pipeline lag). A spike here usually tracks with the
   unhealthy-host finding above (ALB serving 5xx while draining unhealthy targets)
   rather than being independent.
4. **Per-route OTEL 5xx (`Service5xxErrorRatePerRouteHigh`)** — this metric only exists
   in VictoriaMetrics/Groundcover (no AWS API equivalent). `scripts/check-route-5xx.sh`
   builds the exact PromQL + a log-grep proxy signal, but for definitive per-route
   numbers open the Grafana Explore link from the alert (`title_link` /
   `Query :mag:` button) or query Groundcover MCP live. Correlate the specific
   `http_route` label with recent deploys or upstream dependency issues (OpenSearch —
   see `devops-oncall-opensearch` skill — is typeahead's only external dependency).
5. **Silence responsibly** — only silence via the alert's own `Silence :no_bell:` link
   (`vmalertmanager-<cell>.production.omcomcom.com/#/silences/new?filter={...}`) after
   confirming root cause or during a known maintenance window; never blanket-silence
   `alertname="ALBUnhealthyHostsHighCritical"` across all cells if only one is affected.

## Key resource identifiers

| Field | Value |
|---|---|
| k8s namespace | `typeahead-service` (see `onechart.namespace.create`, `extensions.fullnameOverride`) |
| Internal ingress class | `alb-internal` — `alb.ingress.kubernetes.io/target-type: ip`, `healthcheck-path: /health` |
| Public ingress class | `alb` (separate ALB, `alb.ingress.kubernetes.io/group.name`, internet-facing) |
| Target-group name match | `.*typeahea.*` (case-insensitive substring, matches truncated AWS-generated names) |
| Production account | `992382387429` (profile `production`) |
| Legacy account (`services-production-big`, cell `0000`) | `749425658711` (profile `legacy`) |
| Region | `us-east-1` only for all mined alerts |
| Confluence runbook (OTEL alerts only) | `https://confluence.workday.com/display/HSTECHOPS/HTTP+service+alerts` — the ALB group has `runbook_url: ""` (suppressed) since these are CloudWatch-derived with no dedicated Confluence page |
