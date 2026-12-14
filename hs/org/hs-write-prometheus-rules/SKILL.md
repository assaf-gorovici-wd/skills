---
name: hs-write-prometheus-rules
description: "Authors PrometheusRule alerts and recording rules for k8s_resources Helm charts. Enforces the five Workday SRE monitoring pillars (Availability, Latency, Error Rate, Saturation, Throughput) as the required alert coverage model, required annotations (summary, description, runbook_url, dashboard_url with var-cluster/var-namespace), human-friendly identifiers (cluster/cell/region/pod/namespace/service over raw instance IPs), non-null `labels.severity` (critical|warning|info) and `labels.owner` on every rule (infra group is always `owner: ops`; applicative group is owned by the service team), and the infra-vs-applicative group split (exporter availability + CPU + RAM + network always live in infra; data-content metrics like `rabbitmq_queue_messages` or `pg_stat_user_tables_*` live in applicative). Use when creating, editing, or reviewing any PrometheusRule, alerting rule, recording rule, alert annotations, or alertmanager-routed rule in this repo."
---

# Writing PrometheusRules (k8s_resources)

Use this skill whenever authoring or editing rules under any
`infra-references/**/helm/values.yaml` (`prometheusRule.groups[].rules`) or any
`templates/prometheusRule.yaml`. The same rules apply to alerts authored under
`metrics.prometheusRule` (onechart-style) and `observability.prometheusRule`.

---

## Scope: This Skill vs `hsvmrule`

There are **two** alert authoring paths in this org. Pick the right one before
opening the file — the rules differ.

| Where the alert lives | Repo / chart | Use this skill | Use `hsvmrule-migrate` |
| --- | --- | --- | --- |
| `k8s_resources/infra-references/**/helm/values.yaml` (direct `prometheusRule`) | `k8s_resources` (infra charts) | **YES** | no |
| `k8s_resources/**/templates/prometheusRule.yaml` | `k8s_resources` (infra charts) | **YES** | no |
| `gitops/**/helm/values.yaml` under `hsvmrule.metrics.defaultRules.customGroups` | `gitops` (service charts via `hsvmrule`) | reference only — annotation/label rules still apply | **YES** (primary skill) |
| Legacy `gitops/**` under `metrics.prometheusRule` (onechart-style) | `gitops` (being deprecated) | partial — migrate to `hsvmrule` instead | **YES** (migration target) |

**Rule of thumb:** if the file path contains `infra-references/`, you're in
this skill's territory. If the file is a service `values.yaml` in `gitops/`,
use [`hsvmrule-migrate`](https://github.com/HiredScore/gitops/blob/master/.cursor/skills/hsvmrule-migrate/SKILL.md)
— `hsvmrule` auto-injects `service` / `cell` / `cluster` / `owner` labels from
globals, so the per-rule label rules below get partially handled for you.

---

## Workday SRE Monitoring Pillars (the coverage model)

Per Workday SRE-readiness guidance (see the
[Production Health](https://confluence.workday.com/display/HSINFRA/Production+Health)
page), every production service must be alerted along five pillars. The
"infra vs applicative" group split below maps onto these pillars as follows:

| # | Pillar | Where it goes | What an alert in this pillar typically looks like |
| --- | --- | --- | --- |
| 1 | **Availability** | Infra (exporter `up`/`<exporter>_up == 0`) **and** applicative (probe-based / synthetic / end-to-end success ratio) | `up{job="…"} == 0`, `probe_success == 0`, multi-burn-rate SLO on `successful / total` |
| 2 | **Latency** | Applicative (per-route / per-operation latency SLO) | `histogram_quantile(0.95, …) > <SLO>` with `for: 10m`, or multi-burn-rate on latency SLO |
| 3 | **Error rate** | Applicative (5xx ratio, failed tasks, DLQ growth) | `sum(rate(…{status=~"5.."}[5m])) / sum(rate(…[5m])) > 0.01`, or burn-rate against error-budget |
| 4 | **Saturation** | Infra (CPU/RAM/network) **and** applicative (queue depth, replication lag, pool utilization) | `container_memory_working_set_bytes / container_spec_memory_limit_bytes > 0.85`, `rabbitmq_queue_messages_ready > <threshold>` |
| 5 | **Throughput** | Applicative (abnormal-drop or abnormal-spike) | `sum(rate(my_requests_total[5m])) < <floor>` (drop) or `> <ceiling>` (spike), often relative to a baseline via `predict_linear`/`avg_over_time` |

**Minimum coverage per chart:**

- Infra group → all four mandatory infra alerts (covers Availability + Saturation by default; see "Infra group" below).
- Applicative group → at least one alert per applicable pillar. For a
  user-facing service that means **Latency**, **Error rate**, and
  **Throughput** alerts in addition to the data-content alerts you'd normally
  write. For a pure data backend (e.g. a postgres exporter), Throughput may
  legitimately be absent — call that out in the PR if you skip it.

A chart that ships a `PrometheusRule` but doesn't cover its applicable pillars
is **not Production-Health-ready** and should be marked as such in the chart
README until the gaps are closed.

---

## Hard Requirements (every alert)

Every `alert` rule **MUST** include all of these. If any are missing, fix them
before finalizing.

1. `expr` — the PromQL.
2. `for` — duration (use `0m` only for truly instant signals; prefer `2m`+).
3. `labels.severity` — **REQUIRED, never null/empty**. Exactly one of
   `critical`, `warning`, `info`. Quote it as a string.
4. `labels.owner` — **REQUIRED, never null/empty**. Owning team
   (e.g. `devops`, `platform_data`, `ops`). Quote it as a string.
5. `annotations.summary` — short one-line title (see naming rules below).
6. `annotations.description` — multi-line `|` block with context + action.
7. `annotations.runbook_url` — link to the runbook (Confluence or GitHub `*.md`).
8. `annotations.dashboard_url` — link to the relevant Grafana dashboard.

### `severity` and `owner` are non-negotiable

Both labels must appear on **every single rule** in **every group** (infra and
applicative alike). They drive Alertmanager routing — a missing or empty value
silently breaks paging.

Forbidden values (treat as missing):

```yaml
severity:                # null
severity: ""             # empty string
severity: null
severity: none
severity: tbd
owner:                   # null
owner: ""
owner: null
owner: unknown
owner: tbd
```

When converting or reviewing rules, scan with:

```bash
# Any rule whose severity/owner is empty, missing, or placeholder.
# Use rg's -g glob (handles ** recursively regardless of shell settings) —
# do NOT pass `infra-references/**/helm/values.yaml` as a shell argument:
# without `shopt -s globstar` bash expands `**` as a single `*` and silently
# misses any values.yaml nested deeper than one level.
rg -nU '^\s*-\s+alert:|^\s{8,}[A-Z][A-Za-z0-9]+:\s*$' -A 12 \
  -g 'helm/values.yaml' infra-references/ \
  | rg -e 'severity:\s*$' -e 'severity:\s*""' -e 'severity:\s*null' \
       -e 'owner:\s*$'    -e 'owner:\s*""'    -e 'owner:\s*null'
```

If anything matches, fix it before merging. Owner defaults:

- **Infra group rules → `owner: ops`** (always; this is a hard rule, not a default).
- **Applicative group rules → owning service team** (e.g. `platform_data`,
  `devops`). Ask the service team if unsure — never leave it blank.

### Optional but recommended labels

- `service: <service-name>` — for routing in Alertmanager.
- `israel_working_hours_only: "true"` / `israel_working_days_only: "true"` —
  suppress non-urgent alerts outside business hours (used heavily in dev).

---

## Group Layout: Split Infra and Applicative

Every chart's `prometheusRule.groups` **MUST** be split into (at least) two
groups so on-call routing and dashboards can treat them differently:

| Group | Purpose | Required `owner` |
| --- | --- | --- |
| `<service>-infra-rules` | Health of the **process / pod / exporter** itself | **`ops`** (mandatory) |
| `<service>-applicative-rules` | Signals about the **data the service handles** | service team (e.g. `platform_data`, `devops`) |

If a chart has many applicative concerns, you may further split applicative
into multiple groups (e.g. `<service>-applicative-replication-rules`,
`<service>-applicative-locks-rules`). Infra stays as a single group.

### Infra group — ALWAYS include all four

These four alerts are the minimum for **any** chart that ships a
PrometheusRule. Do not ship a PrometheusRule without them.

1. **Exporter / target availability** — `up == 0` or `<exporter>_up == 0`
   (e.g. `pg_up`, `rabbitmq_up`, `redis_up`). The "is the thing reporting?"
   signal.
2. **CPU** — container CPU throttling or usage vs limit
   (`container_cpu_cfs_throttled_periods_total` rate, or
   `rate(container_cpu_usage_seconds_total) / container_spec_cpu_quota`).
3. **RAM** — container memory vs limit
   (`container_memory_working_set_bytes / container_spec_memory_limit_bytes`),
   plus optionally `kube_pod_container_status_last_terminated_reason="OOMKilled"`.
4. **Network** — pod/container network errors or drops
   (`rate(container_network_receive_errors_total[5m])`,
   `rate(container_network_transmit_errors_total[5m])`, drops counterparts).

All four **MUST** be `owner: ops` (no exceptions — infra is owned by the ops
team for paging/routing). Severity is `warning` by default, `critical` for
total exporter unavailability.

### Applicative group — domain signals only

Anything that says something about **the data flowing through the service**
goes here. Rule of thumb: if the metric name describes the service's business
state (queues, tables, rows, jobs, transactions, locks, replication lag), it is
applicative.

Examples:

| Metric | Group |
| --- | --- |
| `rabbitmq_queue_messages`, `rabbitmq_queue_messages_unacknowledged` | applicative |
| `pg_stat_user_tables_n_tup_del`, `pg_stat_database_deadlocks`, `pg_replication_lag_seconds` | applicative |
| `redis_db_keys`, `redis_evicted_keys_total` | applicative |
| `events_processed_total{status="failure"}` | applicative |
| `pg_up`, `rabbitmq_up`, `redis_up`, `up` | infra |
| `container_memory_working_set_bytes`, `container_cpu_*`, `container_network_*` | infra |

### Layout example

```yaml
prometheusRule:
  enabled: true
  groups:
    pg-exporter-infra-rules:
      interval: 1m
      rules:
        # All rules in this group MUST have labels.owner: ops
        postgresExporterDown:                # pg_up == 0
          labels: { severity: critical, owner: ops }
          # ...
        postgresExporterCPUThrottled:        # container_cpu_cfs_throttled_*
          labels: { severity: warning,  owner: ops }
        postgresExporterMemoryNearLimit:     # working_set / limit
          labels: { severity: warning,  owner: ops }
        postgresExporterNetworkErrors:       # container_network_*_errors_total
          labels: { severity: warning,  owner: ops }

    pg-exporter-applicative-rules:
      interval: 1m
      rules:
        # All rules in this group MUST have labels.owner: <service team>
        postgresqlTooManyConnections:        # pg_stat_activity_count
          labels: { severity: warning,  owner: platform_data }
        postgresqlDeadLocks:                 # pg_stat_database_deadlocks
          labels: { severity: warning,  owner: platform_data }
        postgresqlReplicationLag:            # pg_replication_lag_seconds
          labels: { severity: warning,  owner: platform_data }
        postgresqlTableNotAutoVacuumed:      # pg_stat_user_tables_*
          labels: { severity: warning,  owner: platform_data }
```

When converting an existing chart that has one big group, **move** the rules
into the two groups above rather than duplicating them.

---

## Identify the Target: cluster, cell, region (always)

External labels `cluster`, `cell`, `region`, `environment`, `awsRegion`,
`awsAccountId` are injected by `vmagent`/`vmsingle` (see
`infra-references/victoria-metrics/helm/values.yaml`). They are present on
every series — **use them**.

In `summary` and `description`, always tell the on-caller **where** the problem
is. In order of preference:

1. `{{ $labels.cluster }}` — always include it.
2. `{{ $labels.cell }}` and `{{ $labels.region }}` — include when meaningful
   (multi-cell or multi-region services).
3. The most specific resource label available: `pod`, `namespace`, `container`,
   `service`, `deployment`, `node`, `persistentvolumeclaim`, `device`, `job`.

### Avoid raw `instance`

`{{ $labels.instance }}` typically resolves to `IP:port` and is unreadable on
Slack/PagerDuty. Replace it with a human-friendly identifier whenever one exists
in the metric's label set.

| Don't | Do |
| --- | --- |
| `summary: "Pod down (instance {{ $labels.instance }})"` | `summary: "Pod {{ $labels.pod }} down on cluster {{ $labels.cluster }}"` |
| `summary: "Postgres down (instance {{ $labels.instance }})"` | `summary: "Postgres down — namespace {{ $labels.namespace }} on cluster {{ $labels.cluster }} ({{ $labels.region }})"` |
| `description: "host={{ $labels.instance }}"` | `description: "node={{ $labels.node }} pod={{ $labels.pod }} ns={{ $labels.namespace }} cluster={{ $labels.cluster }}"` |

If the only available identifier truly is `instance`, **aggregate first** so a
nicer label is preserved:

```promql
sum by (pod, namespace, cluster, cell, region) (rate(my_metric_total[5m]))
```

---

## Annotation Templates

### Summary (one line, < 100 chars)

Pattern: `<What is wrong> on <where>` — where `<where>` always names the
cluster (and cell/region when relevant).

```yaml
summary: "Argo SQS consumer is down on cluster {{ $labels.cluster }} (cell {{ $labels.cell }})"
summary: "Postgres replication lag > 5s — namespace {{ $labels.namespace }} on cluster {{ $labels.cluster }}"
summary: "Envoy P95 latency > 500ms on cluster {{ $labels.cluster }} ({{ $labels.region }})"
```

### Description (multi-line, with action)

Use a YAML `|` block, include identifying labels and a Troubleshoot/Action line.

```yaml
description: |
  {{ $value | humanize }} {{ $labels.kind | default "events" }} affected.
  Pod: {{ $labels.pod }}  Namespace: {{ $labels.namespace }}
  Cluster: {{ $labels.cluster }}  Cell: {{ $labels.cell }}  Region: {{ $labels.region }}
  Troubleshoot: see runbook section "X"; check Grafana dashboard linked above.
```

### Runbook + Dashboard URLs

- `runbook_url`: prefer Confluence (`https://confluence.workday.com/...`) or a
  `DEVOPS_HANDOFF.md` anchor (`#<alertname-lowercase>`).
- `dashboard_url`: prefer Grafana `https://grafana.cplane.omcomcom.com/d/<uid>/<slug>`,
  pre-filled with the firing alert's labels (canonical template defined in the
  next subsection). Pick a dashboard whose variables include `cluster` (and
  ideally `cell`, `region`, `namespace`) so the on-caller lands with the right
  scope already selected.

```yaml
annotations:
  runbook_url: "https://github.com/HiredScore/<repo>/blob/master/DEVOPS_HANDOFF.md#myalertname"
  dashboard_url: "https://grafana.cplane.omcomcom.com/d/<uid>/<slug>?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}"
```

#### `dashboard_url` contract (round-trip with the dashboard skill)

`dashboard_url` is not a decoration — the on-caller follows it as the next
action. To make the link useful, the URL **must**:

1. Point to a real Grafana dashboard whose templating block exposes (at
   minimum) `cluster` and `namespace` variables built per
   [`grafana-dashboards-creation`](../grafana-dashboards-creation/SKILL.md).
2. Pre-fill those variables from the firing alert's labels via the canonical
   query-param template below.
3. Optionally land on the most relevant panel via `&viewPanel=<panel-id>` so
   the on-caller doesn't have to hunt.

Canonical template (paste into `annotations.dashboard_url`):

```yaml
dashboard_url: "https://grafana.cplane.omcomcom.com/d/<uid>/<slug>?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}&viewPanel=<panel-id>"
```

For an alert that doesn't have a single most-relevant panel, drop
`&viewPanel=<panel-id>`:

```yaml
dashboard_url: "https://grafana.cplane.omcomcom.com/d/<uid>/<slug>?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}"
```

If the alert's labels don't include `cluster`/`namespace` (e.g. a
cluster-wide infra alert), make sure your `expr` aggregates by them so they
get propagated — `writing-prometheus-rules` already requires
`sum by (cluster, cell, region, …) (…)` for exactly this reason.

If the dashboard doesn't exist yet, **author it first** (or at least define
the UID + slug + variables) before merging the alert. A `dashboard_url`
that 404s is worse than no link at all.

---

## Where the Rules Go

Two valid YAML shapes exist in this repo. Match the chart you're editing.

### Shape A — `groups` is a **map** (most charts)

Used by `prometheus-postgres-exporter`, `argocd`, etc. The template ranges
`$name, $groupConfig := .Values.prometheusRule.groups`.

```yaml
prometheusRule:
  enabled: true
  groups:
    my-service-rules:
      interval: 1m
      rules:
        myAlertCamelCase:
          expr: up{job="my-service"} == 0
          for: 5m
          labels:
            severity: critical
            owner: devops
            service: my-service
          annotations:
            summary: "my-service down on cluster {{ $labels.cluster }}"
            description: |
              Pod {{ $labels.pod }} in {{ $labels.namespace }} is not up
              on cluster {{ $labels.cluster }}.
            runbook_url: "https://confluence.workday.com/display/DEV/MyService+Runbook"
            dashboard_url: "https://grafana.cplane.omcomcom.com/d/<uid>/my-service?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}"
```

### Shape B — `rules` is a **list** (envoy ingress/egress, some others)

Used by `infra-references/ingress-proxy`, `egress-proxy`. The template ranges
`$rule := $groupConfig.rules` and uses `$rule.alert` / `$rule.record`.

```yaml
observability:
  prometheusRule:
    enabled: true
    groups:
      my-service-rules:
        interval: 1m
        rules:
          - alert: myAlertCamelCase
            expr: up{job="my-service"} == 0
            for: 5m
            labels:
              severity: critical
              owner: devops
            annotations:
              summary: "my-service down on cluster {{ $labels.cluster }}"
              description: |
                ...
              runbook_url: "..."
              dashboard_url: "..."
```

**Decide which shape to use** by reading the chart's
`templates/prometheusRule.yaml` first. Don't guess.

### Recording rules (Shape B only)

```yaml
- record: my_service:errors:rate5m
  expr: sum by (cluster, cell, region, namespace) (rate(my_errors_total[5m]))
```

---

## Naming

- **Alert name**: `camelCase`, prefixed with the subsystem
  (e.g. `envoyHighP95Latency`, `postgresqlDown`, `argoConsumerCrashLoopBackOff`).
- **Group name**: `<service>-rules` or `<service>-rules-<window>` (e.g.
  `argo-consumer-rules-10m`).
- **Recording metric**: `<service>:<aggregation>:<window>`
  (e.g. `envoy:requests:rate5m`).

---

## Severity Guide

| Severity | When to use |
| --- | --- |
| `critical` | User-visible outage, data loss risk, paging required. |
| `warning` | Degradation, capacity headroom, paged in business hours. |
| `info` | Notification only — not paged. Rare; consider not alerting at all. |

---

## Validation (always run before finishing)

Two checks are mandatory for **every** PrometheusRule change. **Never** edit
`values.yaml` and call it done — you must render the chart and lint the
resulting rule file.

### 1. Always render via `helm template`

`prometheusRule.groups` in `values.yaml` is consumed by the chart's
`templates/prometheusRule.yaml`. Editing values without rendering means you
never see what Kubernetes will actually receive (Sprig errors, indentation
bugs, missing keys, wrong shape map-vs-list).

Render the affected chart and write the output to a tmp file you'll feed to
`promtool`:

```bash
helm template <release> <chart-path> -f <chart-path>/values.yaml \
  > /tmp/prometheusrule.rendered.yaml
```

Then extract just the `PrometheusRule` document(s) — `promtool check rules`
expects the **inner** `groups:` shape, not the full `kind: PrometheusRule`
wrapper. Either split with `yq`:

```bash
# Yields the .spec of every PrometheusRule in the rendered output, one doc per file.
yq -s '"/tmp/prometheusrule-" + (document_index|tostring) + ".yaml"' \
  '. | select(.kind == "PrometheusRule") | .spec' \
  /tmp/prometheusrule.rendered.yaml
```

or hand-extract the `spec:` block into `/tmp/prometheusrule-spec.yaml`.

### 2. Always lint queries with `promtool`

#### `promtool check rules` — syntax + structure

Validates PromQL syntax in every `expr`, required fields, label/annotation
shape, and recording-rule naming. It is the single source of truth for "does
this file actually parse?" — a green `make lint`/CI run does **not** replace
this.

```bash
promtool check rules /tmp/prometheusrule-spec.yaml
# Expected: "SUCCESS: <N> rules found"
```

#### How to get a working `promtool` (ordered fallback)

Walk this ladder top-to-bottom and stop at the **first** option that works.
Always pull `prom/prometheus:latest` from **upstream Docker Hub** — **never
from Workday Artifactory** for this image.

1. **`promtool` is on `$PATH`** → just run it.
2. **`docker` is installed and the daemon is up** → run via container:
   ```bash
   docker run --rm -v /tmp:/tmp prom/prometheus:latest \
     promtool check rules /tmp/prometheusrule-spec.yaml
   ```
3. **`docker` not installed → try `podman`** (same image and flags; also the
   right choice when you're already inside a container and docker-in-docker
   is unavailable):
   ```bash
   podman run --rm -v /tmp:/tmp prom/prometheus:latest \
     promtool check rules /tmp/prometheusrule-spec.yaml
   ```
4. **Neither `docker` nor `podman` daemon running → start one** before
   reaching for installs. On macOS pick whichever is already installed:
   ```bash
   # macOS — Docker Desktop
   open -a Docker

   # macOS — Podman
   podman machine start

   # Linux — Docker
   sudo systemctl start docker

   # Linux — Podman (rootless typically needs no daemon; if it does:)
   systemctl --user start podman.socket
   ```
   Wait for the runtime to be ready (`docker info` / `podman info` exits 0),
   then re-run step 2 or 3.
5. **Neither runtime is installed at all → install `promtool` directly via
   Homebrew** (last resort, only when containers are not an option):
   ```bash
   brew install prometheus     # provides the `promtool` binary on macOS/Linuxbrew
   promtool check rules /tmp/prometheusrule-spec.yaml
   ```

Detection helper you can paste into a script or run by hand:

```bash
if command -v promtool >/dev/null; then
  RUN=(promtool)
elif command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  RUN=(docker run --rm -v /tmp:/tmp prom/prometheus:latest promtool)
elif command -v podman >/dev/null && podman info >/dev/null 2>&1; then
  RUN=(podman run --rm -v /tmp:/tmp prom/prometheus:latest promtool)
else
  echo "No promtool, no running docker/podman — start one or 'brew install prometheus'." >&2
  exit 1
fi
"${RUN[@]}" check rules /tmp/prometheusrule-spec.yaml
```

#### `promtool query instant` — does the expression actually return data?

Syntax-OK is necessary but not sufficient. For every non-trivial alert, run
the `expr` against a real Prometheus / VictoriaMetrics endpoint to confirm
the series exist and the aggregation produces the labels you template into
`summary`/`description` (`cluster`, `cell`, `region`, `pod`, `namespace`,
…). A query that returns 0 rows in a healthy environment usually means the
metric name, `job` label, or `by(...)` set is wrong.

```bash
# Replace <PROM_URL> with the env you're targeting (e.g. dev VictoriaMetrics).
promtool query instant <PROM_URL> \
  'sum by (cluster, cell, region, namespace) (up{job="my-service"}) == 0'
```

If `promtool` isn't on `$PATH`, follow the **same fallback ladder above**
(docker → podman → start the daemon → `brew install prometheus`) and prefix
the binary path accordingly — e.g. `docker run --rm prom/prometheus:latest
promtool query instant <PROM_URL> '<expr>'`. Volume mounts aren't needed for
`query instant` since input is the URL + expression on the command line.

If you cannot reach a Prometheus endpoint, at minimum run the query in
Grafana's Explore against the dashboard's datasource and paste the result
count + a screenshot/timestamp into the PR.

---

## Authoring Checklist

Copy this list and verify before finishing:

```
- [ ] Confirmed scope: this skill (infra-references/PrometheusRule), **not** an `hsvmrule` service chart (would belong to `hsvmrule-migrate`)
- [ ] Identified the chart's PrometheusRule shape (map vs list) by reading templates/prometheusRule.yaml
- [ ] Groups split into <service>-infra-rules and <service>-applicative-rules
- [ ] Infra group includes all four: exporter availability, CPU, RAM, network
- [ ] Every rule in the infra group has `labels.owner: ops`
- [ ] Applicative group contains only data-content metrics (no `up`, no `container_*`)
- [ ] Every rule in the applicative group has `labels.owner: <service team>` (not `ops`)
- [ ] SRE pillar coverage: applicable applicative pillars are alerted on — Latency (e.g. p95 SLO), Error rate (e.g. 5xx ratio), Throughput (drop/spike). Skipping a pillar is justified in the PR description.
- [ ] Alert name is camelCase and subsystem-prefixed (e.g. `postgresqlDown`)
- [ ] expr aggregates by (cluster, cell, region, ...nice_labels) — no bare `instance`
- [ ] for >= 2m (or justified shorter)
- [ ] labels.severity present, non-null, non-empty, in {critical, warning, info}
- [ ] labels.owner present, non-null, non-empty (e.g. devops, platform_data, ops)
- [ ] labels.service set when the alert is service-specific
- [ ] summary names the cluster (and cell/region when meaningful)
- [ ] description is a `|` block with identifying labels + action
- [ ] annotations.runbook_url present and resolvable
- [ ] annotations.dashboard_url present, uses the `var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}` template, and points to a dashboard whose templating block actually exposes those variables (built per `grafana-dashboards-creation`)
- [ ] No `{{ $labels.instance }}` in user-visible text unless no other label exists
- [ ] Rendered the chart with `helm template` (never edited values.yaml without rendering)
- [ ] `promtool check rules` passes on the rendered PrometheusRule .spec — used the fallback ladder in order: local promtool → docker → podman → start docker/podman daemon → `brew install prometheus` (image is upstream `prom/prometheus:latest`, **never** Workday Artifactory)
- [ ] `promtool query instant <PROM_URL> '<expr>'` (or Grafana Explore equivalent) confirms each non-trivial alert returns the expected series and labels
```

---

## Anti-Patterns

**Bad — DO NOT COPY:**

```yaml
- alert: serviceDown
  expr: up == 0
  for: 0m
  labels:
    severity:        # null — FORBIDDEN
    owner: ""        # empty — FORBIDDEN
  annotations:
    summary: "down (instance {{ $labels.instance }})"
    description: "down"
```

Why it's bad: `severity` is null, `owner` is empty, no `runbook_url`, no
`dashboard_url`, raw `instance`, no cluster context, no actionable
description, `for: 0m` will flap.

**Correct — use this shape instead:**

```yaml
- alert: serviceDownOnCluster
  expr: |
    sum by (job, namespace, service, cluster, cell, region) (up{job="my-service"}) == 0
  for: 5m
  labels:
    severity: critical
    owner: devops
    service: my-service
  annotations:
    summary: "my-service down on cluster {{ $labels.cluster }} (cell {{ $labels.cell }}, {{ $labels.region }})"
    description: |
      No healthy targets for job `my-service` in namespace {{ $labels.namespace }}
      on cluster {{ $labels.cluster }} for 5+ minutes.
      Troubleshoot: check pods in namespace, look at recent deploys, see runbook.
    runbook_url: "https://confluence.workday.com/display/DEV/MyService+Runbook#down"
    dashboard_url: "https://grafana.cplane.omcomcom.com/d/my-service/my-service?var-cluster={{ $labels.cluster }}&var-namespace={{ $labels.namespace }}"
```

---

## Related Skills

- [`grafana-dashboards-creation`](../grafana-dashboards-creation/SKILL.md) — the other side of `dashboard_url`. Every alert here should point at a dashboard authored there, with templating variables (`datasource`, `cluster`, `namespace`) that match the labels this skill aggregates by. The five Workday SRE pillars used in the coverage model above are codified end-to-end in that skill's dashboard-side guidance (the "Workday SRE Monitoring Pillars (REQUIRED coverage)" section and the "Alignment with PrometheusRule Alerts (hsvmrule)" matrix — both added under [HSDEV-45638](https://jira2.workday.com/browse/HSDEV-45638) / [PR #114](https://github.com/HiredScore/hs-ai-knowledge/pull/114), which lands alongside this PR under the same epic).
- [`hsvmrule-migrate`](https://github.com/HiredScore/gitops/blob/master/.cursor/skills/hsvmrule-migrate/SKILL.md) — for **service** alerts in `gitops/**` (not infra alerts in `k8s_resources/**`). The annotation and label requirements from this skill still apply to anything authored under `hsvmrule.metrics.defaultRules.customGroups`, but `service` / `cell` / `cluster` / `owner` get auto-injected from globals — do **not** hand-write them per rule there.
- [Production Health](https://confluence.workday.com/display/HSINFRA/Production+Health) — the source-of-truth Confluence page defining the five Workday SRE monitoring pillars (Availability, Latency, Error Rate, Saturation, Throughput) that the coverage model in this skill enforces.
