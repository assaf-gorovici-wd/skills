# `argoEventsBusDown` — Alert Reference

Authoritative detail extracted from the production alert payload (`alertgroup: argo-events-infra-rules`). This is the **only** member alert type in the Argo Events (EventBus) group — very low volume (1 alert observed).

## What it detects

An Argo Events **EventBus** (a JetStream-backed NATS messaging bus, exposed as Prometheus scrape targets named `eventbus-<name>-js-svc`) was scraped healthy **1 hour ago** but has **no healthy targets now**, and has stayed down for **10+ minutes**. All Sensors / EventSources bound to that bus are blocked — they cannot trigger downstream Argo Workflows.

This is distinct from:
- **Argo Workflows** `workflow-controller` (reconciliation engine) — different alert group.
- **ArgoCD** `argocd-application-controller` (GitOps sync) — different alert group, see `devops-oncall-argo-apps-health`.

## Detection query (PromQL)

Decoded from the alert's "Query" Grafana Explore link:

```promql
group by (cluster, cell, region, namespace, service) (
  up{job=~"eventbus-.*-js-svc"} offset 1h
  unless on (cluster, service)
  up{job=~"eventbus-.*-js-svc"}
)
== 1
```

Set-difference logic: targets that were `up` 1 hour ago, grouped by `(cluster, service)`, that have **no** matching `up` series right now — i.e. a target that existed and was healthy but has since disappeared from scrape results entirely (not just `up == 0`).

## Alert labels

| Label | Example value | Notes |
|---|---|---|
| `alertname` | `argoEventsBusDown` | |
| `alertgroup` | `argo-events-infra-rules` | |
| `severity` | `critical` | |
| `owner` | `ops` | |
| `service` | `argo-events` | |
| `exported_service` | `eventbus-argowf-trigger-infra-js-svc` | The down EventBus's scrape job name — strip `eventbus-` prefix and `-js-svc` suffix to get the EventBus/StatefulSet name, e.g. `argowf-trigger-infra`. |
| `namespace` | `argoworkflows-trigger-infra` | Namespace the EventBus (and its owning Sensors/EventSources) lives in. |
| `cluster` | `production-0004` | |
| `cell` | `"0004"` | |
| `environment` | `production` | |
| `region` / `awsRegion` | `us-east-1` | |
| `awsAccountId` | `"992382387429"` | |
| `groundcover_ds` | `gc-us-production-vm` | |
| `israel_working_hours_only` | `true` | Alert is suppressed outside Israel working hours — do not assume 24/7 paging. |

One firing message can bundle multiple EventBus targets (the captured sample had 2: `eventbus-argowf-trigger-infra-js-svc` in `argoworkflows-trigger-infra`, and `eventbus-cert-manager-ca-rotator-js-svc` in `wf-cert-manager-ca-rotator`). Treat each `exported_service`/`namespace` pair as its own EventBus to check.

## Alert action links (from Slack message buttons)

| Button | URL pattern |
|---|---|
| Query | `https://grafana.cplane.omcomcom.com/explore?left={"datasource":"groundcover-<ds>","queries":[{"expr":"<PromQL above>"}]}` |
| Silence | `https://vmalertmanager-<cell>.production.omcomcom.com/#/silences/new?filter={awsRegion="<region>", cluster="<cluster>", namespace="<namespace>", alertname="argoEventsBusDown"}` |
| Runbook | `https://confluence.workday.com/display/HSINFRA/Argo+Events+Runbook#argoEventsBusDown` |
| Dashboard | `https://grafana.cplane.omcomcom.com/d/argo-events/argo-events-overview?var-cluster=<cluster>&var-namespace=<namespace>` |
| Logs | `https://app.groundcover.com/logs?backendId=<backend>&src_cluster=<cluster>&filters=["namespace:<namespace>","workload:argo-events"]` |

Substitute the real `cluster`, `cell`, `region`, `namespace`, and Groundcover `backendId` (see `groundcover-mcp-backend` skill for backend resolution) from the firing alert's labels when opening these for a live incident.

## Deployment shape (from `k8s_resources` / `ops-workflows`)

- EventBus kind is **JetStream** (NATS), typically deployed with `replicas: 3` and a persistent volume (`gp3`, `ReadWriteOnce`) per replica — see `infra-references/argo/argoevents/README.md` and `infra-references/argo/argoevents/eventbus/kustomize/base/jetstream.yaml` in `k8s_resources`.
- Each workflow chart in `ops-workflows` can declare its own `eventBus.jetstream` block (e.g. `workflows/argowf-trigger-infra/helm/values.yaml`), which is why EventBus names follow the owning workflow (`argowf-trigger-infra`, `cert-manager-ca-rotator`), not a single shared `default` bus per cluster.
- The underlying StatefulSet is named `eventbus-<eventbus-name>`; pods carry the label `eventbus-name=<eventbus-name>` and pod anti-affinity uses `controller: eventbus-controller`.
- The **`argo-events-controller`** (separate Deployment in the `argo-events` namespace) reconciles all `EventBus`/`EventSource`/`Sensor` custom resources cluster-wide — it is a distinct failure domain from an individual EventBus StatefulSet being down.
- NATS JetStream exposes a monitoring HTTP endpoint on port `8222` (`/healthz`, `/jsz`) inside the bus's main container.

## Troubleshooting (from the alert's own description)

1. `kubectl get statefulset eventbus-<name> -n <namespace>` — check pod scheduling and ready replica count.
2. `kubectl get pvc -n <namespace>` — check PVC binding for the EventBus's volumes.
3. `kubectl logs deploy/argo-events-controller -n argo-events` — check the cluster-wide controller for reconciliation errors affecting this EventBus.
4. Check NATS JetStream health directly on a running pod: `kubectl exec <eventbus-pod> -n <namespace> -c <container> -- wget -qO- http://127.0.0.1:8222/healthz`.

## Priority mapping used by this skill's scripts

| Priority | Condition | Blocks |
|---|---|---|
| **P0** | StatefulSet not found, 0 ready replicas, pod `CrashLoopBackOff`/`ImagePullBackOff`, unbound PVC, or NATS `/healthz` not reporting `"status":"ok"` on a Running pod | All Sensors/EventSources bound to this EventBus — no events flow, downstream Workflows never trigger |
| **P1** | Degraded (some but not all replicas ready) or a pod stuck `Pending` (scheduling issue) | Reduced JetStream redundancy — bus may still be partially functional but is one more failure away from full outage |

## Escalation

If `argo-events-controller` itself is down (separate from any single EventBus), every EventBus/EventSource/Sensor reconciliation cluster-wide is at risk — escalate that as its own P0 distinct from a single EventBus StatefulSet issue, and note it explicitly in the report.
