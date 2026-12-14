# Wiz Security Sensor — Alert Response & Remediation

Synthesized from the `WizSensorMissingOnNode` production alert's `summary`/`description`
templates and the PrometheusRule source
(`k8s_resources/infra-references/wiz-sensor/helm/values.yaml`), plus 12 mined
Slack alert instances across preprod/production.

## What the alert means

`WizSensorMissingOnNode` fires when a Kubernetes node has been `Ready` for
**30+ minutes** but has no `Running` pod matching `wiz-sensor-.*` in the
`wiz-sensor` namespace on it. Wiz is HiredScore's cloud security / runtime
posture sensor (CNAPP agent) — it must run on **every** node to give Wiz
visibility into workload activity for vulnerability and threat detection.
A gap is a **security posture gap**, not a functional-availability incident:
workloads on the affected node keep running normally, but that node is
blind to Wiz's runtime scanning until the sensor is restored.

- **Severity as configured:** `critical`, owner `ops`.
- **Suppression labels:** `israel_working_days_only` / `israel_working_hours_only`
  are both `true` — this alert is muted outside Israel business hours, so a
  gap that opens late in an Israel working day may not page until the next
  working window. Treat any gap found during an ad-hoc/manual health check
  with the same urgency regardless of when it would have paged.
- **Batching:** Slack bundles every currently-firing node for a cluster into
  one message (`[FIRING:N]`, up to 8 nodes observed in the mined sample on
  `shared-network` clusters) — a burst of many nodes at once on the same
  cluster usually means a **cluster-wide event** (node group scale-up, sensor
  DaemonSet rollout failure, or the DaemonSet/namespace being briefly
  deleted/recreated), not N independent problems.

## Deployment model (how it's supposed to work)

- Deployed via ArgoCD `ApplicationSet` `wiz-sensor`
  (`k8s_resources/applications/common/all/wiz-sensor-application.yaml`) to
  **every** cluster labeled `environment` in `{production, preprod, dev}`
  except those labeled `cellArgocdEnabled: "true"` — this includes cplane
  clusters, dplane cell clusters (`production-0002`, `preprod-0004`, ...),
  `shared-network` clusters, and legacy `services-*` clusters.
- Chart: third-party `wiz-sensor` (from `https://charts.wiz.io/`), wrapped by
  `k8s_resources/infra-references/wiz-sensor/helm` (chart name
  `hs-wiz-sensor`). Deployed to namespace **`wiz-sensor`**.
- Pods are named `wiz-sensor-*` (DaemonSet-managed).
- `daemonset.tolerations: [{operator: "Exists"}]` — a **catch-all**
  toleration is set intentionally so the sensor schedules on every node
  regardless of taints (including tainted node pools). If a real coverage
  gap correlates with a specific taint, that is itself a misconfiguration to
  flag, not expected behavior.
- `priorityClassName: system-node-critical` — the sensor should be able to
  preempt lower-priority pods on resource-saturated nodes.
- Resources: requests `50m`/`100Mi`, limits `320m`/`1000Mi` (sized for
  32-core instance types per the Wiz CPU/memory formula in the values file
  comments).
- Auth: image pulled from Workday Artifactory
  (`docker-images-release.wdpipeline.com`, dev uses
  `docker-release-artifactory.workday.com`) via `artifactory-docker-auth`
  imagePullSecret provisioned by cluster-external-secrets on namespaces
  labeled `use-artifactory: "true"`.

## Likely root causes (ordered by how often each shows up in practice)

1. **New/scaled node, sensor still rolling out** — most common. Karpenter or
   cluster-autoscaler adds a node; the DaemonSet controller needs a moment to
   schedule + the image to pull before the pod is `Running`. This is exactly
   what the `for: 30m` grace period exists to absorb — a gap younger than
   ~30 minutes is very likely to self-resolve and should be classified P2
   (transient), not escalated.
2. **Image pull failure** — `artifactory-docker-auth` secret missing/expired
   in the `wiz-sensor` namespace, or Artifactory registry issue. Symptom:
   pod present in `ImagePullBackOff`/`ErrImagePull`.
3. **CrashLoopBackOff** — sensor starts then dies repeatedly (bad Wiz API
   token in `wiz-sensor-api-token` secret, connectivity to Wiz cloud
   blocked by egress proxy/network policy). Distinct from
   `WizSensorPodDisconnected` (heartbeat-based, separate alert) but can
   co-occur.
4. **True DaemonSet scheduling gap** — no pod object at all on the node.
   Usually means the DaemonSet spec/tolerations changed (regression against
   the catch-all `Exists` toleration), the DaemonSet was deleted/recreated
   during a sync, or ArgoCD pruned the `wiz-sensor` Application on that
   cluster (check `cellArgocdEnabled` label / whether the cluster fell out of
   the ApplicationSet's cluster generator selector).
5. **Namespace/Application entirely missing** — the `wiz-sensor` ArgoCD
   Application never got created (cluster secret missing the
   `environment`/`cellArgocdEnabled` labels the ApplicationSet selector
   expects) or was deleted. This is the P0 case: no DaemonSet object exists
   in the namespace at all.

## Remediation steps

### P0 — DaemonSet/Application missing entirely
1. Confirm the ArgoCD Application exists: `kubectl -n argocd get application wiz-sensor-<cluster-name>` (on the owning cplane cluster) or check the ArgoCD UI for the `wiz-sensor` ApplicationSet's generated app list.
2. If missing, check the target cluster's labels (`environment`, `cellArgocdEnabled`) against the ApplicationSet generator selector in `k8s_resources/applications/common/all/wiz-sensor-application.yaml` — a label drift will silently drop the cluster from generation.
3. If the Application exists but is `OutOfSync`/`Degraded`, resync it via ArgoCD (`argocd app sync wiz-sensor-<cluster-name>` or UI) and re-run coverage check after sync completes.

### P1 — Node Ready, no wiz-sensor pod scheduled at all
1. Confirm DaemonSet exists and its desired/ready counts: `kubectl --context <ctx> -n wiz-sensor get daemonset wiz-sensor -o wide`.
2. Check for a scheduling gap explanation: `kubectl --context <ctx> get node <node> -o json | jq '.spec.taints'` — should be empty or covered by the DaemonSet's catch-all `Exists` toleration; if some other admission/scheduling constraint (e.g. `nodeSelector`, `affinity`) is blocking it, that's a chart/values regression to fix in `k8s_resources/infra-references/wiz-sensor/helm/values.yaml` or a per-cluster override.
3. Check DaemonSet controller events: `kubectl --context <ctx> -n wiz-sensor describe daemonset wiz-sensor` for scheduling/creation failures.
4. If the gap is isolated to one or two nodes and younger than 30 minutes, it is very likely a transient rollout — re-check in 10–15 minutes before escalating.
5. If persistent (multiple checks 15+ minutes apart still show the gap), escalate to the security/ops on-call channel with the node name, cluster, and `kubectl describe daemonset` output.

### P2 — Pod present but not Running (ImagePullBackOff / CrashLoopBackOff / Pending)
1. `kubectl --context <ctx> -n wiz-sensor get pod <pod> -o wide` then `kubectl --context <ctx> -n wiz-sensor describe pod <pod>` for the exact reason.
2. `ImagePullBackOff`/`ErrImagePull`: check `artifactory-docker-auth` secret exists in the `wiz-sensor` namespace and is not expired: `kubectl --context <ctx> -n wiz-sensor get secret artifactory-docker-auth`.
3. `CrashLoopBackOff`: `kubectl --context <ctx> -n wiz-sensor logs <pod> --previous --tail=100` — look for Wiz API auth errors (bad `clientId`/`clientToken` from `wiz-sensor-api-token`, sourced from AWS Secrets Manager key `common/devops/wiz/sensor/credentials`) or network/egress errors reaching the Wiz cloud endpoint.
4. `Pending`: `kubectl --context <ctx> -n wiz-sensor describe pod <pod>` for resource-pressure or scheduling events; the sensor's `priorityClassName: system-node-critical` should preempt lower-priority pods, so persistent `Pending` usually means node-level resource exhaustion beyond what preemption can free.

### General escalation note
This is a **security coverage gap**, not a service outage — escalate through
the security/ops on-call path (per the alert's `owner: ops` label and the
Confluence runbook linked from the alert, `WizSensor-Troubleshooting`
section), not through a customer-facing incident process, unless the same
root cause is also breaking other DaemonSets on the node (which would
indicate a broader node-health problem worth its own investigation).

## References cited in the mined alerts (for context, not required reading)
- Runbook: `https://confluence.workday.com/pages/viewpage.action?pageId=4234619176#WizSensor-Troubleshooting`
- Grafana Explore query button uses datasource `groundcover-eu-<env>-vm` with
  the exact PromQL reproduced in
  `scripts/check-wiz-sensor-coverage.sh`'s header comment.
- Silence URL pattern: `https://vmalertmanager-<cluster-or-cell>.<region>.<env>.omcomcom.com/#/silences/new?filter=%7BawsRegion%3D"<region>"%2C%20cluster%3D"<cluster>"%2C%20namespace%3D"victoria-metrics"%2C%20alertname%3D"WizSensorMissingOnNode"%7D` (note: `namespace` in the silence filter is `victoria-metrics`, the alerting pipeline's own namespace — not `wiz-sensor`, the sensor's namespace).
