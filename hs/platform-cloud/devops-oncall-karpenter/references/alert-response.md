# karpenterControllerDown — Alert Response Reference

Authoritative source: two `karpenterControllerDown` firings on `production-cicd`
(us-east-1, cell `none`), ~1.8h apart, same incident, mined from the raw
alert JSON this reference was built from.

## Alert definition

| Field | Value |
|---|---|
| `alertname` | `karpenterControllerDown` |
| `alertgroup` | `karpenter-infra-rules.rules` |
| `severity` | `critical` |
| `owner` | `ops` |
| `namespace` | `kube-system` |
| `service` | `service=karpenter` |
| Firing duration | 5+ minutes |
| Summary | "Karpenter controller is down on cluster `<cluster>` (`<region>`)" |
| Description | "No healthy Karpenter controller scrape targets in namespace `kube-system`" |

## Exact PromQL (from the alert's "Query" action)

```promql
sum by (cluster, cell, region, namespace) (
  up{namespace="kube-system", pod=~"karpenter-.*"}
) == 0
```

This fires when **every** scraped Karpenter controller pod target reports
`up == 0` (Prometheus/VictoriaMetrics cannot scrape `/metrics` at all) — it is a
scrape-health signal, not a business-logic signal. A pod can be `Running` from
`kubectl`'s point of view yet still trip this alert if its metrics port is
unreachable (e.g. it deadlocked, or a NetworkPolicy/sidecar issue blocks the
scrape) — this skill's `check-controller-health.sh` checks pod `Ready`
conditions and logs, which is a superset of what the raw `up` metric captures.

## Labels carried on every firing

`alertname`, `alertgroup`, `awsAccountId`, `awsRegion`, `cell`, `cluster`,
`environment`, `groundcover_ds`, `namespace=kube-system`, `owner=ops`,
`region`, `service=karpenter`, `severity=critical`.

## Operator links (templated per-firing; substitute your cluster/region)

- **Grafana dashboard:** `https://grafana.cplane.omcomcom.com/d/kubernetes-autoscaling-mixin-kover-jkwq/kubernetes-autoscaling-karpenter-overview?var-cluster=<cluster>&var-namespace=kube-system&var-datasource=<groundcover_ds>`
- **Silence:** `https://vmalertmanager-<cluster>.omcomcom.com/#/silences/new?filter={awsRegion="<region>", cluster="<cluster>", namespace="kube-system", alertname="karpenterControllerDown"}`
- **Alertmanager filter:** `https://vmalertmanager-<cluster>.omcomcom.com/#/alerts?filter={alertname="karpenterControllerDown"}`
- **Groundcover logs:** `https://app.groundcover.com/logs?backendId=<backend>&src_cluster=<cluster>&filters=["namespace:kube-system","workload:karpenter"]`
- **Runbook (Confluence):** `https://confluence.workday.com/display/HSINFRA`

Only follow these links yourself if the user explicitly asks you to open a
browser/URL — otherwise treat them as reference material for what an
on-call human would click, and rely on `kubectl`/scripts for your own triage.

## How Karpenter is deployed (from `k8s_resources` / `terragrunt`)

- Deployed by ArgoCD (`karpenter-<cluster>` Application) into **`kube-system`**
  from `infra-references/karpenter/helm` (chart `hs-karpenter`, wraps the
  upstream `oci://public.ecr.aws/karpenter` chart), Helm release name
  `karpenter`. Per-cluster overlays live at `clusters/<cluster>/karpenter/values.yaml`.
- Pod label selector used by the alert (`pod=~"karpenter-.*"`) corresponds to
  the upstream chart's `app.kubernetes.io/name=karpenter` pods in `kube-system`.
- Node provisioning is configured via `karpenter.sh/v1` **NodePool** and
  `karpenter.k8s.aws/v1` **EC2NodeClass** CRDs, rendered per-cluster from
  `nodePools:` / `ec2NodeClasses:` keys in that cluster's `values.yaml`
  (deep-merged over the fleet base in `infra-references/karpenter/helm/values.yaml`).
- The controller authenticates to AWS via **IRSA**: ServiceAccount
  `kube-system:karpenter` annotated with
  `eks.amazonaws.com/role-arn: arn:aws:iam::<account>:role/<cluster>-karpenter-controller-role`.
  The role/policy are provisioned in `terragrunt` under
  `.../eks/<cluster>/iam-roles/karpenter-controller-role/` and
  `.../iam-policies/karpenter-controller-policy/` (templated from
  `templates/karpenter-controller-policy.json.tmpl` — EC2 RunInstances,
  CreateFleet, TerminateInstances, pricing/describe calls, SSM parameter
  reads for AMIs, and IAM `PassRole` for the node role). An `AccessDenied` /
  "not authorized to perform" error in controller logs almost always traces
  back to a drifted or under-scoped version of this policy.
- Spot interruption handling is a separate SQS-backed component
  (`karpenter-interruption` terragrunt module / `interruptionQueue` Helm
  value) — not covered by this alert, but mentioned in the alert's own
  "Impact" text ("no node provisioning AND no spot/interruption handling").

## Blast radius and downstream symptom triage

If the Karpenter controller is down (this alert), **new pods that need a new
node to be provisioned will stay `Pending`** — because nothing is watching
for unschedulable pods and calling the EC2 API to launch capacity. That
downstream symptom (Pending pods, generic causes) is triaged by the sibling
skill **`devops-oncall-pod-scheduling`** — use that skill to diagnose *why a
specific pod* is Pending across all causes (resource requests, taints,
affinity, PDBs, quota, **and** Karpenter unavailability).

**This skill (`devops-oncall-karpenter`) answers the precondition question:**
is the Karpenter controller itself healthy and successfully turning NodeClaims
into Ready nodes? Run this skill first when `karpenterControllerDown` fires,
or when `devops-oncall-pod-scheduling` traces a Pending-pod cluster back to
"no new nodes being provisioned" — the fix belongs here, not in the generic
pod-scheduling triage.

## Remediation snippets

### P0 — Controller Deployment/pods down
1. Confirm context: `kubectl config current-context` (or pass `--context` explicitly — never rely on ambient context).
2. `kubectl -n kube-system get deployment karpenter` — is `spec.replicas` 0 (manually/accidentally scaled down) or is it non-zero with `readyReplicas` 0?
3. `kubectl -n kube-system get pods -l app.kubernetes.io/name=karpenter -o wide` for phase/restarts.
4. `CrashLoopBackOff`/`OOMKilled`: `kubectl -n kube-system logs <pod> --previous --tail=200` for the panic/fatal/OOM line; check `resources.limits` vs actual usage.
5. `Pending`/unschedulable: `kubectl -n kube-system describe pod <pod>` for scheduling events — Karpenter itself runs on a static/system node group, not one it provisions, so this points at that system node group's own capacity.
6. Recent ArgoCD sync: `kubectl -n argocd get application karpenter-<cluster> -o json | jq '.status.operationState, .status.sync'` — a bad Helm values change or chart bump is a common trigger; consider reverting via ArgoCD history if the timing lines up.

### P1 — Degraded / IAM-permission errors
1. `AccessDenied` / "is not authorized to perform" in logs: cross-check the controller-policy terragrunt module for that cluster (`.../iam-policies/karpenter-controller-policy/`) — has a new EC2 action been added upstream (chart bump) that the policy hasn't caught up with?
2. Confirm the IRSA annotation on the ServiceAccount still matches the deployed role ARN: `kubectl -n kube-system get sa karpenter -o jsonpath='{.metadata.annotations}'`.
3. NodePool/EC2NodeClass not `Ready`: `kubectl get nodepool <name> -o json | jq '.status.conditions'` / `kubectl get ec2nodeclass <name> -o json | jq '.status.conditions'` — common causes are a stale `amiSelectorTerms` match (no AMI found) or a missing/renamed instance profile.
4. NodeClaim stuck (`Launched=True`, `Initialized=False` for 10+ minutes): usually a node bootstrap/join failure — check the EC2 instance's system log via the AWS console, or `kubectl describe nodeclaim <name>` for the last status message.

### P2/P3 — Recovered or informational
1. Elevated restart count but currently `Ready`, or leader-election churn: note it in the report as a one-line informational item; only escalate if it recurs across multiple runs of this skill.
2. No recent NodeClaims in the lookback window: informational — may simply mean no scale-up was needed; do not treat as an anomaly on its own.
