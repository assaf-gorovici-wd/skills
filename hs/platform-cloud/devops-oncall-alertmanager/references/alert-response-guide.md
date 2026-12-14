# Alertmanager Self-Monitoring — Alert Reference & Remediation

Source: mined `raw_attachment.actions` fields from real Slack notifications
for `AlertmanagerClusterDown`, `AlertmanagerClusterFailedToSendAlerts`, and
`AlertmanagerMembersInconsistent`
(10 alerts total), cross-checked against `k8s_resources/infra-references/
victoria-metrics/helm/values.yaml`. All three fire from rule group
`alertmanager.rules`, `namespace=victoria-metrics`,
`service=vmalertmanager-victoria-metrics`, `severity=critical`, `owner=ops`.

Deployment facts (confirmed in gitops/k8s_resources):
- Managed by the **VictoriaMetrics operator** `VMAlertmanager` CRD, rendered
  via the `victoria-metrics-k8s-stack` Helm chart (`alertmanager:` block).
- **Replicas:** 2 per cell (`alertmanager.spec.replicaCount: 2`).
- **Namespace:** `victoria-metrics` on every cell (cplane and dplane).
- **Pod names:** `vmalertmanager-victoria-metrics-0`, `-1` (StatefulSet-style
  ordinals, operator-managed — not a StatefulSet you edit directly).
- **HTTP API port:** `9093` (confirmed in helm values). Gossip/mesh port
  `9094` is the upstream default, **not explicitly set** in this repo —
  verify with `kubectl -n victoria-metrics get pod vmalertmanager-victoria-metrics-0 -o jsonpath='{.spec.containers[0].args}'`
  if you need to confirm live.
- **External URL pattern:** `https://vmalertmanager-<cell>.<env>.omcomcom.com`
  (e.g. `vmalertmanager-0007.production.omcomcom.com`), and for cplane:
  `https://vmalertmanager-production.cplane.omcomcom.com`.
- The org relaxes the upstream default `for:` duration to **30m** for
  `AlertmanagerClusterDown` / `AlertmanagerMembersInconsistent` (to avoid
  false pages from routine Karpenter node consolidation/pod churn).

---

## AlertmanagerClusterDown

- **Summary:** "Half or more of the Alertmanager instances within the same
  cluster are down."
- **Description template:** "50% of Alertmanager instances within the
  `{{cluster}}` cluster have been up for less than half of the last 5m."
- **Mined PromQL** (decoded from the Slack "Query"/"Dashboard" button URLs):

  ```promql
  (
    count by (namespace,service,cluster) (
      avg_over_time(up{job="vmalertmanager-victoria-metrics",namespace="victoria-metrics"}[5m]) < 0.5
    )
    /
    count by (namespace,service,cluster) (
      up{job="vmalertmanager-victoria-metrics",namespace="victoria-metrics"}
    )
  ) >= 0.5
  ```

- **What it means operationally:** at least half of the 2 replicas have been
  scraped as "down" (Prometheus `up` metric) for most of the last 5 minutes —
  i.e. the pod is crashing, not scheduled, or its metrics port is
  unreachable. With only 2 replicas, this fires as soon as **1 pod** is
  persistently down.
- **Remediation:**
  1. `kubectl -n victoria-metrics get pods -l app.kubernetes.io/name=vmalertmanager` (or filter by name prefix `vmalertmanager-victoria-metrics-`) — check `STATUS`/`RESTARTS`.
  2. `CrashLoopBackOff`/`Error`: `kubectl -n victoria-metrics logs <pod> --previous --tail=200` for the panic/fatal line (commonly a malformed `AlertmanagerConfig`/`VMAlertmanagerConfig` — check `alertmanager_config_last_reload_successful`).
  3. `Pending`/unschedulable: `kubectl -n victoria-metrics describe pod <pod>` for scheduling events (node capacity/taints — common right after a Karpenter consolidation cycle, which is why `for:` is relaxed to 30m).
  4. If config is bad: fix and re-apply the `VMAlertmanagerConfig`/secret, or roll back the last change (`k8s_resources` PR history for that cell).
  5. Mitigate: `kubectl -n victoria-metrics rollout restart statefulset/vmalertmanager-victoria-metrics` (or delete the specific bad pod) — this is a mitigation, not a root-cause fix; capture the cause before closing out.
  6. **Escalation:** if both replicas are down, **all alert delivery for that cell is blocked** — escalate immediately (Slack/PagerDuty for that cell's other alerts will silently stop firing too).

## AlertmanagerMembersInconsistent

- **Summary:** "A member of an Alertmanager cluster has not found all other
  cluster members."
- **Description template:** "Alertmanager `{{namespace}}/{{pod}}` has only
  found `{{N}}` members of the `{{service}}` cluster." (`N` was always `2`
  in the mined samples — i.e. the *expected* count, meaning this pod counted
  itself as seeing only 2 total when it should count itself + peers
  correctly; treat `N` as "found members reported by this Alertmanager
  instance", not necessarily "members missing".)
- **Mined PromQL:**

  ```promql
  # Without max_over_time, failed scrapes could create false negatives, see
  # https://www.robustperception.io/alerting-on-gauges-in-prometheus-2-0 for details.
  max_over_time(alertmanager_cluster_members{job="vmalertmanager-victoria-metrics",namespace="victoria-metrics"}[5m])
  < on (namespace,service,cluster) group_left
  count by (namespace,service,cluster) (
    max_over_time(alertmanager_cluster_members{job="vmalertmanager-victoria-metrics",namespace="victoria-metrics"}[5m])
  )
  ```

- **What it means operationally:** each Alertmanager pod exposes a
  `alertmanager_cluster_members` gauge = the number of gossip peers it
  currently sees (including itself). This alert fires per-pod when that
  gauge is lower than the total replica count in the StatefulSet — i.e. the
  cluster has split (gossip mesh partition), most commonly during/after a
  rolling restart, pod eviction, or network policy/CNI hiccup between the 2
  pods. Mined data (7 alerts): concentrated in cell `0007` (57% of
  occurrences), always exactly the expected replica count of `2`, all
  production, both `us-east-1` and `eu-central-1`.
- **Operational risk:** a gossip split does NOT stop each pod from receiving
  and evaluating alerts, but it breaks **notification deduplication** — the
  same alert can be sent to Slack multiple times (once per isolated
  Alertmanager instance) since silences/inhibitions aren't shared across a
  split cluster.
- **Remediation:**
  1. Query each pod's own view directly (avoids relying on the alerting
     pipeline that is itself degraded): `kubectl -n victoria-metrics exec vmalertmanager-victoria-metrics-<N> -c alertmanager -- wget -qO- http://127.0.0.1:9093/api/v2/status` and inspect `.cluster.peers` (list) and `.cluster.status` (`ready`/`settling`/`disabled`).
  2. If pods can't see each other: check for a recent rollout (`kubectl -n victoria-metrics rollout status statefulset/vmalertmanager-victoria-metrics`) — transient during a rolling update is expected and should self-heal within a couple of minutes as gossip re-converges.
  3. If it persists beyond ~10 minutes without an ongoing rollout: check `NetworkPolicy` objects in `victoria-metrics` namespace for anything blocking pod-to-pod traffic on the gossip port (9094 TCP+UDP by default), and check for cross-AZ network issues (`kubectl get events -n victoria-metrics`).
  4. Mitigate: restart the pod that is out of sync (`kubectl -n victoria-metrics delete pod <lagging-pod>`) to force it to rejoin gossip fresh.
  5. **Escalation:** low urgency unless it persists >30m or coincides with duplicate/missed notifications reported by other teams — then escalate as a delivery-reliability issue.

## AlertmanagerClusterFailedToSendAlerts

- **Summary:** "All Alertmanager instances in a cluster failed to send
  notifications to a critical integration."
- **Description template:** "The minimum notification failure rate to
  `{{integration}}` sent from any instance in the `{{cluster}}` cluster is
  50%." (mined `integration` label value: `slack` in all samples; label
  `fingerprint` is non-null for this alert type, unlike the other two.)
- **Mined PromQL** (decoded; note the query's literal threshold is `> 0.01`
  even though the rendered description text says "50%" — the upstream
  `kube-prometheus-stack`/`victoria-metrics-k8s-stack` default rule template
  reports the *minimum across instances* being non-trivial (>1%) as evidence
  that *all* instances are failing, while the human-readable description
  uses a simplified "50%" framing; treat the query below as authoritative
  for what actually fires):

  ```promql
  min(
    (
      rate(alertmanager_notifications_failed_total{job="vmalertmanager-victoria-metrics",container="alertmanager",namespace="victoria-metrics",integration=~".*"}[15m])
      / ignoring(reason) group_left()
      rate(alertmanager_notifications_total{job="vmalertmanager-victoria-metrics",container="alertmanager",namespace="victoria-metrics",integration=~".*"}[15m])
    ) > 0
  ) by (namespace,service,integration,cluster) > 0.01
  ```

  This org also carries a custom rule with an explicit 10% threshold
  (`k8s_resources/infra-references/victoria-metrics/helm/values.yaml`,
  `alertManagerInfrastructure.alertmanagerFailedToSendAlerts`):

  ```promql
  sum(increase(alertmanager_notifications_failed_total[5m])) by (cluster, namespace, integration)
  /
  sum(increase(alertmanager_notification_requests_total[5m])) by (cluster, namespace, integration)
  > 0.1
  ```

- **What it means operationally:** notifications to the named integration
  (in practice, the Slack webhook/API used for `ops_critical` and other
  routes) are failing from every replica — this is the highest-impact
  failure mode because **on-call stops receiving pages entirely** for that
  cell even though Alertmanager itself is otherwise healthy.
- **Common causes:** Slack webhook URL rotated/revoked, Slack API rate
  limiting, expired/invalid `VMAlertmanagerConfig` secret referencing the
  webhook, outbound network/egress-proxy issue from the cell to
  `hooks.slack.com`/`slack.com` (see `envoy-egress-proxy-oncaller` skill if
  the cell's egress proxy is implicated), or a malformed receiver config
  causing every send to be rejected.
- **Remediation:**
  1. Confirm via direct metrics scrape (bypasses the alerting pipeline):
     `kubectl -n victoria-metrics exec vmalertmanager-victoria-metrics-0 -c alertmanager -- wget -qO- http://127.0.0.1:9093/metrics | grep alertmanager_notifications`.
  2. Check config reload state: same `/metrics` output, `alertmanager_config_last_reload_successful` — `0` means the last config change didn't even apply, which is a common precursor.
  3. `kubectl -n victoria-metrics logs vmalertmanager-victoria-metrics-<N> -c alertmanager --tail=200 | grep -i notify` for the exact HTTP status/error Alertmanager got back from Slack (401/403 = revoked/rotated credential; 429 = rate limited; connection refused/timeout = network/egress issue).
  4. Verify the webhook secret is current: `kubectl -n victoria-metrics get secret <alertmanager-config-secret> -o jsonpath='{.data}'` (do not print decoded secret values into chat/logs) and compare rotation date against the Slack app's webhook history.
  5. If egress/network: test connectivity directly from a pod in the namespace: `kubectl -n victoria-metrics exec vmalertmanager-victoria-metrics-0 -c alertmanager -- wget -S -T 5 -O- https://hooks.slack.com` (expect an HTTP response, even an error one — a timeout means network is the problem).
  6. **Escalation:** treat as **P0** — declare an incident if delivery has been failing >10 minutes, since this cell is effectively blind to all its other critical alerts until fixed.

---

## Cross-cutting notes

- All three alerts share `fingerprint: null` except
  `AlertmanagerClusterFailedToSendAlerts`, which carries a real fingerprint
  — useful for correlating repeated firings of the *same* underlying
  failure (e.g. the same stale webhook) versus independent incidents.
- Observed cell distribution (from the mined sample of 10 alerts): production
  cells `0001`, `0004`, `0005`, `0007` (us-east-1 and eu-central-1) plus
  preprod `0006` for the failed-to-send case — not fleet-wide, but not
  isolated to one cell either. Do not assume a single cell is uniquely
  fragile; check whichever cell(s) the on-call scope covers.
- Silence URL pattern for manual suppression while investigating (do not use
  as a substitute for remediation):
  `https://vmalertmanager-<cell>.<env>.omcomcom.com/#/silences/new?filter={awsRegion="<region>", cluster="<cell-cluster>", namespace="victoria-metrics", alertname="<AlertName>"}`.
