# CoreDNS Health — Alert Response and Priority Ladder

Synthesized from the mined `alertname: CoreDNSDown` Slack alert JSON
(1 alert, `production-0004`, `owner: devops`, `severity: critical`,
`alertgroup: core-dns-alerts.rules`) and the live `PrometheusRule`/Helm config in
`k8s_resources/infra-references/core-dns-alerts/helm/values.yaml`. This is the
authoritative priority ladder for `devops-oncall-coredns`. Every finding written by
`scripts/coredns-pod-health.sh` and `scripts/coredns-resolution-test.sh` carries a
`priority` field that MUST be one of `P0`, `P1`, `P2`, `P3`.

## Why CoreDNS health is P0-by-default (blast radius)

CoreDNS is the cluster-wide in-cluster DNS resolver (`kube-system/coredns`, EKS-managed
addon, backed by the `kube-dns` Service). Every workload doing Service-name resolution
(`<service>.<namespace>.svc.cluster.local`) or upstream/external name resolution depends
on it — there is no per-namespace or per-app fallback. A fully-down or fully-failing
CoreDNS is a **cluster-wide outage**, not a single application's problem. This is why
`CoreDNSDown` is `severity: critical`, `owner: devops` in the source alert rule.

**One documented failure mode worth calling out explicitly:** CoreDNS's `ready` plugin
does not probe the `forward` plugin's upstream connectivity — a pod can report
`Ready: true` to Kubernetes (and keep receiving ~1/N of traffic via the `kube-dns`
Service) while still returning `SERVFAIL` for every query
(`CoreDNSReadyButUnhealthyForward` in `helm/values.yaml`). `kubectl get pods` alone will
not surface this; `coredns-resolution-test.sh`'s live query is the check that catches it.

## Priority ladder

| Priority | Category | Source script | Blocks | Example causes |
|---|---|---|---|---|
| **P0 — Critical** | CoreDNS fully down, live DNS query fails, or a pod is CrashLoopBackOff/OOMKilled/Pending | `coredns-pod-health.sh`, `coredns-resolution-test.sh` | All in-cluster and/or external DNS resolution, cluster-wide | 0 Available replicas (`CoreDNSDown`); `nslookup` against the in-cluster target fails/times out; pod `CrashLoopBackOff` (matches `CoreDNSPanicRate`) or `OOMKilled`; pod Pending/unschedulable; a 5s metrics-snapshot SERVFAIL ratio > 5% (rough proxy for `CoreDNSPodSERVFAILRateHigh`, which alerts at >5% over a 3m `rate()` window) |
| **P1 — High** | Reduced capacity, single pod degraded, or upstream/forward-only failure | `coredns-pod-health.sh`, `coredns-resolution-test.sh` | Nothing yet (remaining replicas still serve), but one more pod loss becomes P0 | Available < desired replicas; single pod non-Ready (`Ready` condition false); a 5s SERVFAIL-ratio snapshot > 3% (proxy for `CoreDNSErrorsHigh`, 3% over 5m in production); external-name `nslookup` fails while in-cluster resolution still works (points at `forward`/upstream, matches `CoreDNSForwardLatencyHigh` / `CoreDNSForwardHealthcheckFailureCount`) |
| **P2 — Medium** | Not currently emitted by these scripts | — | — | Reserved for future checks, e.g. sustained P99 request-duration latency (`CoreDNSLatencyHigh`, > 4s for 10m) or forward-latency (`CoreDNSForwardLatencyHigh`) if wired up from a real Prometheus/Groundcover query instead of a 5s snapshot |
| **P3 — Low / informational** | Not currently emitted by these scripts | — | — | Reserved for confirmed-expected state, e.g. a scheduled `cluster-proportional-autoscaler` resize event that transiently drops `available < desired` |

**Note on the metrics-snapshot approximation:** `coredns-pod-health.sh` computes SERVFAIL
ratio from two `:9153/metrics` scrapes ~5 seconds apart (a delta of raw counters), while
the production `CoreDNSErrorsHigh`/`CoreDNSPodSERVFAILRateHigh` alerts use Prometheus
`rate()` over a 5m/3m window. Treat the script's ratio as a same-ballpark oncall signal
to decide whether to look further, not as a replacement for the Grafana dashboard —
always cross-check the dashboard link below before treating a P0/P1 from this snapshot
as confirmed.

## Remediation snippets

### P0 — CoreDNS fully down / zero Available replicas (CoreDNSDown)
1. Confirm cluster/context: `kubectl config current-context`.
2. Check Deployment + pod state: `kubectl -n kube-system get deploy coredns -o wide` and
   `kubectl -n kube-system get pods -l k8s-app=kube-dns -o wide`.
3. If `CrashLoopBackOff`: `kubectl -n kube-system logs --previous <pod> --tail=200` for the
   fatal/panic line (matches `CoreDNSPanicRate`); check recent Corefile/ConfigMap changes.
4. If `OOMKilled`: check the coredns Deployment's memory limit against actual usage
   (`kubectl -n kube-system top pod -l k8s-app=kube-dns`); consider raising the limit or
   reducing cache size.
5. If Pending/unschedulable: `kubectl -n kube-system describe pod <pod>` for scheduling
   events (node capacity, taints, Karpenter) — `kube-system` pods should tolerate most
   taints, so this usually means genuine node/capacity exhaustion.
6. If the EKS-managed addon itself looks broken (not just pods), check the
   `cluster-addons` Terragrunt module for that cluster and the EKS console addon status —
   this is an EKS addon, not a plain in-house Helm chart.
7. Runbook: <https://hiredscore.atlassian.net/wiki/spaces/TechOps/pages/5193170945/CoreDNS#CoreDNSDown>.
   Dashboard: <https://grafana.cplane.omcomcom.com/d/k8s_system_coredns/kubernetes-system-coredns>.

### P0 — Readiness-gap failure (CoreDNSReadyButUnhealthyForward)
1. This is the "Ready but returning SERVFAIL" case — `coredns-pod-health.sh`'s
   metrics-ratio check or `coredns-resolution-test.sh`'s live query is what catches it;
   `kubectl get pods` alone will show everything Ready.
2. `kubectl -n kube-system delete pod <pod>` immediately — the pod is removed from the
   `kube-dns` Service endpoint set as soon as it terminates, and the Deployment recreates
   it elsewhere. Cluster DNS resumes within seconds; the other replicas keep serving.
3. Root-cause candidates: stuck conntrack entries, a secondary-ENI security-group
   mismatch, or a per-ENI VPC DNS rate limit on that node — check the node the deleted
   pod was running on if it recurs.

### P0 — Single-pod SERVFAIL spike (CoreDNSPodSERVFAILRateHigh)
1. Same remediation as the readiness-gap case above: `kubectl -n kube-system delete pod
   <pod>` — a single pod with sustained SERVFAIL almost always means broken upstream
   networking from that pod's network namespace specifically, not a cluster-wide problem.
2. Confirm with the Grafana dashboard filtered to that pod before/after the delete:
   <https://grafana.cplane.omcomcom.com/d/k8s_system_coredns/kubernetes-system-coredns?var-cluster={cluster}>.

### P1 — Reduced capacity / single pod not ready
1. `kubectl -n kube-system get pods -l k8s-app=kube-dns -o wide` — confirm how many
   replicas are actually Ready.
2. If exactly one pod is down and others are healthy, this is degraded-but-serving —
   investigate the specific pod (same steps as P0 above) without paging as a full
   outage, but escalate to P0 if it crosses the alert's `for: 15m` threshold (i.e.
   `CoreDNSDown`'s window) or additional replicas also drop.
3. `cluster-proportional-autoscaler` resizes the coredns Deployment based on cluster
   node/core count — a transient `available < desired` right after a large node-count
   change may be expected; re-check after a minute before escalating.

### P1 — External/upstream resolution failing, in-cluster still works
1. `coredns-resolution-test.sh` distinguishes this from a full outage: the in-cluster
   `nslookup` target succeeds but the external target fails.
2. Check VPC DNS / upstream resolver reachability and the Corefile `forward` block
   (matches `CoreDNSForwardLatencyHigh` / `CoreDNSForwardHealthcheckFailureCount`, the
   latter currently `severity: warning` in `helm/values.yaml`).
3. If only specific pods fail this test when retried, treat as the same per-pod
   networking issue as the readiness-gap case above and delete that pod.

## References

- Alert source: mined `alert-groups-coredns.md` and the `CoreDNSDown` Slack alert JSON for
  `production-0004` (includes the exact PromQL, Grafana Explore URL, and vmalertmanager
  silence URL used in production).
- PrometheusRule definitions (authoritative PromQL/thresholds for all 8 CoreDNS alert
  rules, not just the one mined): `k8s_resources/infra-references/core-dns-alerts/helm/values.yaml`.
- CoreDNS deployment: EKS-managed addon, `kube-system/coredns` Deployment,
  `k8s-app=kube-dns` label selector, `kube-dns` Service — see
  `terragrunt/hiredscore/aws/*/eks/*/cluster-addons/terragrunt.hcl` and
  `terragrunt/global/eks/cluster.yaml` / `terragrunt/cplane/common/eks/cluster.yaml`.
- Confluence runbook: <https://hiredscore.atlassian.net/wiki/spaces/TechOps/pages/5193170945/CoreDNS>.
- Grafana dashboard: <https://grafana.cplane.omcomcom.com/d/k8s_system_coredns/kubernetes-system-coredns>.
