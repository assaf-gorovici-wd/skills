# Triage Hierarchy and Remediation Playbook

This is the authoritative priority ladder for `devops-oncall-argo-apps-health`. Every
finding written by the three sub-skills carries a `priority` field that MUST be one of
`P0`, `P1`, `P2`, `P3`. Use this table (highest to lowest) to order the final report.

| Priority | Category | Source sub-skill | Blocks | Example causes |
|---|---|---|---|---|
| **P0 — Critical** | ArgoCD controller outage | `argo-health-controller` | **All syncs cluster-wide** | `argocd-application-controller` pod `CrashLoopBackOff`, `OOMKilled`, CPU-throttled/unschedulable (Pending), repeated restarts |
| **P1 — High** | ApplicationSet template rendering failure | `argo-health-appset-render` | Spec updates / new child Application creation | Missing generator variables, Go template syntax errors, cluster-generator API connection errors, `ErrorOccurred` condition |
| **P2 — Medium** | Child Application sync failure | `argo-health-app-rca` | That Application's own sync/health | Underlying K8s resource not `Ready`, target Git branch/tag deleted or missing (`ComparisonError`), missing resources |
| **P3 — Low** | Expected / cosmetic diff | `argo-health-app-rca` | Nothing — informational only | Kyverno (or other) mutating admission webhook patches live objects (e.g. injected image digests/labels) causing a perpetual `OutOfSync` diff against the Git-declared manifest |

## Remediation snippets

### P0 — Controller outage
1. Confirm which context/cluster: `kubectl config current-context`.
2. Check pod state: `kubectl -n argocd get pods -l app.kubernetes.io/name=argocd-application-controller -o wide`.
3. If `OOMKilled`: check `resources.limits.memory` on the StatefulSet vs actual usage (`kubectl top pod -n argocd`); consider a memory bump or reducing `--app-resync`/shard count.
4. If `CrashLoopBackOff`: `kubectl -n argocd logs <pod> --previous --tail=200` for the panic/fatal line.
5. If Pending/unschedulable: `kubectl -n argocd describe pod <pod>` for scheduling events (node capacity, taints).
6. Escalate to platform-cloud on-call if the controller does not recover after a restart (`kubectl -n argocd rollout restart statefulset/argocd-application-controller`) — restarting is a mitigation, not a fix; root cause must still be captured in the report.

### P1 — ApplicationSet rendering failure
1. `kubectl -n argocd get applicationset <name> -o json | jq '.status.conditions'` for the exact `ErrorOccurred` message.
2. Missing generator variable: check the generator block (`list`, `clusters`, `git`, `matrix`) for a param referenced in `template` but not produced by the generator.
3. Go template syntax error: the condition message usually includes the failing template line — check `{{` / `}}` balance and `index`/`default` usage.
4. Cluster-generator API connection error: verify the target cluster secret in `argocd` namespace (`kubectl -n argocd get secret -l argocd.argoproj.io/secret-type=cluster`) and connectivity from the cplane cluster.

### P2 — Child Application sync failure
1. Resource not `Ready`: `kubectl -n argocd get application <name> -o json | jq '.status.resources[] | select(.status!="Synced" or .health.status!="Healthy")'`, then inspect that resource directly in its target namespace/cluster.
2. Missing/deleted Git ref: `.status.conditions[] | select(.type=="ComparisonError")` typically shows `reference not found` or `couldn't find remote ref` — confirm with the app owner whether the branch was intentionally deleted (stale Application) or needs re-pointing.
3. For `app-of-apps-*` / `*-appsets` parents: do NOT diagnose the parent wrapper itself — trace to the specific failing child Application(s) it manages and report those.

### P3 — Expected diffs (no action required)
1. Kyverno (or other) mutating webhooks commonly patch `spec.template.spec.containers[].image` (digest pinning) or inject labels/annotations — this causes a permanent, harmless `OutOfSync`.
2. Confirm via `kubectl get application <name> -o json | jq '.status.sync.comparedTo, .status.resources[].diffData'` — if the only diff is webhook-injected fields, tag `P3` and suppress from the critical report; only surface as a one-line count.
3. If a Kyverno policy's expected diff is new/unexpected (never seen before on this Application), still classify as `P3` per this ladder, but recommend the router mention it once in the report body (not as a blocking item) so on-call can confirm it's expected.
