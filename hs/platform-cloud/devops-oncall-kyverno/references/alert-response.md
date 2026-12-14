# Kyverno Health — Alert Response and Priority Ladder

Synthesized from the mined `alertname: KyvernoDown` / `KyvernoPodNotReady` Slack
alert JSONs and the live `PrometheusRule`/Helm config in
`k8s_resources/infra-references/kyverno/helm/values.yaml`. This is the authoritative
priority ladder for `devops-oncall-kyverno`. Every finding written by
`scripts/kyverno-pod-health.sh` and `scripts/kyverno-webhook-health.sh` carries a
`priority` field that MUST be one of `P0`, `P1`, `P2`, `P3`.

## Why Kyverno health is P0-by-default (blast radius)

Kyverno registers cluster-scoped `ValidatingWebhookConfiguration` /
`MutatingWebhookConfiguration` objects that intercept **every matched admission
request** (Pod/Deployment/etc. create/update) across the whole cluster — not just
`kyverno`-namespace resources. The webhook's `failurePolicy` decides what happens
when the admission-controller backend is unreachable:

| `failurePolicy` | Behavior when Kyverno is down | Blast radius |
|---|---|---|
| **`Fail`** (fail-closed) | The API server **blocks** the admission request (times out waiting for a webhook that never responds) | **Every matched resource create/update cluster-wide is blocked** — this includes normal Pod scheduling if the webhook matches Pods. Outage = cluster-wide admission freeze. |
| `Ignore` (fail-open) | The API server **admits** the request without running the webhook | Policies are silently **not enforced** (no blocking), but also no enforcement of mutate/validate rules — quieter failure mode, lower urgency, but a security/compliance gap. |

**HiredScore's actual configuration is fail-closed (`Fail`):**

- `k8s_resources/infra-references/kyverno/helm/values.yaml` sets
  `features.forceFailurePolicyIgnore.enabled: false` — Kyverno does **not** force
  every policy to `Ignore`; each `ClusterPolicy`/webhook keeps its own
  `failurePolicy`.
- `enforce-argocd-deploy-policy.yaml` (both the `-enforce` and `-audit` rendered
  `ClusterPolicy` objects) explicitly sets **`failurePolicy: Fail`**.
- Kyverno's own `WebhookCallFailures` alert
  (`apiserver_admission_webhook_rejection_count{name=~".*kyverno.*",
  error_type="calling_webhook_error"}`) documents this in its description: *"This
  can cause resource creation timeouts or policy bypass if failurePolicy is set to
  Ignore"* — the corollary is that with the actual `Fail` setting, it causes
  **resource creation timeouts/blocks**, not policy bypass.
- Practical effect: if the `kyverno-admission-controller` Deployment goes to 0
  Available replicas (`KyvernoDown`) while its webhooks are still registered with
  `failurePolicy: Fail`, **new Pods, Deployments, and other matched workload
  resources cluster-wide cannot be created or updated** until either the
  controller recovers or the webhook is manually removed/patched to `Ignore` as an
  emergency mitigation. This is why `KyvernoDown` and `KyvernoPodNotReady` are both
  `severity: critical`, `owner: devops` in the source alert rules.

  > **Caveat (verify per cluster/env before assuming full impact):** the
  > `enforce-argocd-deploy` `ClusterPolicy` (the one most likely to intercept
  > ordinary workload writes) is gated by `policies.enforceArgocd.enabled`, which
  > is `false` in the chart default and — as of this writing — explicitly
  > `false` in `production-values.yaml` too (a documented "Phase 1 relief" state,
  > see the comment in that file). Kyverno's other, always-on mutate policies
  > (`inject-artifactory-pull-secret`, `replace-jenkins-inbound-agent-registry`)
  > and the upstream chart's own policy-report/webhook-management webhooks still
  > register with `failurePolicy: Fail` by chart default. **Always confirm the
  > live `failurePolicy` per webhook with `kyverno-webhook-health.sh`** rather than
  > assuming the worst-case (`enforce-argocd-deploy` active) or best-case
  > (nothing enforced) — the blast radius depends on which webhooks are actually
  > registered on the cluster you're checking.

## Priority ladder

| Priority | Category | Source script | Blocks | Example causes |
|---|---|---|---|---|
| **P0 — Critical** | Admission-controller fully down, OR a `Fail`-closed webhook has 0 ready backend endpoints | `kyverno-pod-health.sh`, `kyverno-webhook-health.sh` | Every admission request matched by that webhook, cluster-wide (if `failurePolicy: Fail`) | 0 Available replicas on `kyverno-admission-controller` (KyvernoDown); pod `CrashLoopBackOff`/`OOMKilled`/Pending; webhook Service has 0 ready endpoints while `failurePolicy: Fail` |
| **P1 — High** | Reduced capacity / degraded HA margin, or a fail-open (`Ignore`) webhook has 0 backend endpoints | `kyverno-pod-health.sh`, `kyverno-webhook-health.sh` | Nothing yet (still tolerant), but one more pod loss becomes P0 | Available < desired replicas (e.g. 1/2 Ready); single pod non-Ready for <10m (KyvernoPodNotReady, promote to P0 once it crosses ~10m or all replicas are down); `Ignore`-mode webhook with 0 endpoints (policies silently bypassed) |
| **P2 — Medium** | Not currently emitted by these scripts | — | — | Reserved for future checks, e.g. sustained admission-review latency (`KyvernoAdmissionReviewLatencyHigh`, P99 > 2s for 10m) |
| **P3 — Low / informational** | Configuration facts, no action needed | `kyverno-webhook-health.sh` | Nothing | A webhook confirmed running `failurePolicy: Fail` (expected/intended state) — logged so on-call can see the blast-radius assumption was verified, not assumed |

## Remediation snippets

### P0 — Admission-controller fully down (KyvernoDown)
1. Confirm cluster/context: `kubectl config current-context`.
2. Check Deployment + pod state:
   `kubectl -n kyverno get deploy kyverno-admission-controller -o wide` and
   `kubectl -n kyverno get pods -l app.kubernetes.io/component=admission-controller -o wide`.
3. If `CrashLoopBackOff`: `kubectl -n kyverno logs --previous <pod> -c kyverno --tail=200` for the fatal/panic line.
4. If `OOMKilled`: check `admissionController.container.resources.limits.memory` (currently `384Mi` in `helm/values.yaml`) against actual usage — `kubectl -n kyverno top pod`.
5. If Pending/unschedulable: `kubectl -n kyverno describe pod <pod>` for scheduling events (node capacity, taints, Karpenter).
6. If recovery takes longer than a few minutes and `failurePolicy: Fail` webhooks are confirmed active (`kyverno-webhook-health.sh`), consider the emergency mitigation below — **get sign-off before doing this in production**, it disables policy enforcement cluster-wide:
   ```bash
   # EMERGENCY ONLY - temporarily fail-open a specific webhook to unblock cluster admission
   kubectl patch validatingwebhookconfiguration <name> \
     --type=json -p '[{"op":"replace","path":"/webhooks/0/failurePolicy","value":"Ignore"}]'
   # Revert to Fail as soon as the admission-controller is healthy again.
   ```
7. Runbook: <https://confluence.workday.com/display/HSINFRA/Kyverno+Alert+Runbooks>. Dashboard: <https://grafana.cplane.omcomcom.com/d/kyverno-monitoring/kyverno-monitoring>.

### P1 — Reduced capacity / single pod not ready (KyvernoPodNotReady)
1. `kubectl -n kyverno get pods -l app.kubernetes.io/component=admission-controller -o wide` — confirm how many of the desired replicas are actually Ready.
2. If exactly one of N replicas is down and the `PodDisruptionBudget` (`minAvailable: 1`) is intact, this is degraded-but-serving — investigate the specific pod (same steps as P0 above) without paging as an outage, but escalate to P0 if it crosses the alert's 10-minute non-Ready threshold or a second replica also drops.
3. If a webhook's Service has 0 ready endpoints but `failurePolicy: Ignore`, policies are being silently bypassed — no traffic is blocked, but flag it as a compliance/security gap and restore the backend promptly.

### P3 — failurePolicy confirmed Fail (informational)
No action. This finding exists so the report can state, per webhook, whether the
worst-case (fail-closed, cluster-wide block) or the fail-open assumption actually
applies on the cluster being checked — do not suppress it silently when writing the
final on-call report; cite it once per webhook as supporting evidence for the P0/P1
blast-radius statement above.

## References

- Alert source: mined `alert-groups-kyverno.md` and per-alert-type Slack JSON samples for
  `KyvernoDown` (production-0004) and `KyvernoPodNotReady` (production-0002).
- PrometheusRule definitions (authoritative PromQL/thresholds):
  `k8s_resources/infra-references/kyverno/helm/values.yaml` (`prometheusRule.rules`).
- Kyverno deployment/policy config: `k8s_resources/infra-references/kyverno/README.md`,
  `k8s_resources/infra-references/kyverno/helm/values.yaml`,
  `k8s_resources/infra-references/kyverno/production-values.yaml`.
- Confluence runbook: <https://confluence.workday.com/display/HSINFRA/Kyverno+Alert+Runbooks>.
- Grafana dashboards: <https://grafana.cplane.omcomcom.com/d/kyverno-monitoring/kyverno-monitoring>,
  <https://grafana.cplane.omcomcom.com/d/kyverno-enforce-argocd/kyverno-enforce-argocd-deploy>.
