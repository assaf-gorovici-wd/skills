# Pod Scheduling (CriticalPendingPods) — Alert & Remediation Reference

Authoritative alert definition and root-cause playbook for
`devops-oncall-pod-scheduling`. Source: alert-groups mining of
`CriticalPendingPods` (1 observed alert)
and the raw alert JSON's `raw_attachment` (verbatim query/dashboard/silence
URLs) — do not re-derive these from memory.

## Alert definition (verbatim)

```promql
min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0
```

| Field | Value |
|---|---|
| **alertname** | `CriticalPendingPods` |
| **severity** | `critical` |
| **owner** | `ops` |
| **alertgroup** | `pods` |
| **Summary template** | `Pending pods in namespace {namespace}` |
| **Description template** | `There are {count} pending pods in namespace {namespace}.` |
| **Grouping labels** | `namespace`, `cluster`, `environment`, `cell`, `awsRegion`, `awsAccountId` |
| **Runbook** | [Kubernetes infrastructure alerts](https://confluence.workday.com/display/HSTECHOPS/Kubernetes+infrastructure+alerts) |
| **Grafana explore query** | `https://grafana.cplane.omcomcom.com/explore?left={"datasource":"groundcover-us-dev-vm","queries":[{"expr":"min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0","refId":"A"}],...}` |
| **Silence template** | `https://vmalertmanager.<region>.<env>.cplane.omcomcom.com/#/silences/new?filter={awsRegion="<region>", cluster="<cluster>", namespace="<namespace>", alertname="CriticalPendingPods"}` |

**Observed sample:** single firing in `dev` / `cplane-dev-us-west-2` / namespace
`cer-status-consumer`, 1 pending pod. The rule is namespace-agnostic and
carries **no root-cause information** — it only signals that at least one pod
in a namespace has been in `Pending` phase. This is why `check-pending-pods.sh`
must inspect real scheduling events per pod rather than assume a cause from
the alert alone.

## Root-cause categories and remediation

Every finding written by `scripts/check-pending-pods.sh` carries a `category`
field. Priorities: **P0** (3+ pods hit a capacity category on the same
cluster — likely cluster-wide exhaustion), **P1** (concrete root cause on a
handful of pods), **P2** (transient/normal queueing or unexplained — needs a
human to `describe` manually, not paged on by this script).

### `insufficient-cpu` / `insufficient-memory`

**Signal:** `FailedScheduling` event contains `Insufficient cpu` or
`Insufficient memory`.

**Meaning:** no node in the cluster currently has enough allocatable CPU/RAM
to fit the pod's requests.

**Remediation:**
1. Check current node capacity: `kubectl --context <ctx> top nodes` and
   `kubectl --context <ctx> describe nodes | grep -A5 "Allocated resources"`.
2. If the cluster runs **Karpenter** (confirmed present across
   `k8s_resources/infra-references/karpenter/*` and per-cluster
   `karpenter/values.yaml` overlays), a scale-up should be in progress
   automatically — check for a pending `NodeClaim`:
   `kubectl --context <ctx> get nodeclaims -o wide` and
   `kubectl --context <ctx> describe nodeclaim <name>` for provisioning
   errors (AZ capacity, instance-type quota, EC2NodeClass misconfig).
3. If Karpenter itself looks unhealthy (controller down, no `NodeClaim`
   created despite Pending pods, repeated provisioning errors), **hand off to
   the sibling `devops-oncall-karpenter` skill** for controller-level RCA —
   this skill only detects the symptom (pods can't schedule), not
   autoscaler-controller health.
4. If no autoscaler is expected on this cluster/node pool (e.g. a fixed
   node group), check for a recent deploy that raised replica counts or
   resource requests, or an AWS-side EC2 capacity/quota limit in that
   region/AZ.

### `taints`

**Signal:** event contains `untolerated taint` / `node(s) had taint`.

**Meaning:** every candidate node has a taint the pod does not tolerate
(e.g. dedicated node pools, spot-only taints, `NoSchedule` maintenance
taints).

**Remediation:**
1. `kubectl --context <ctx> get nodes -o json | jq '.items[].spec.taints'`
   to see what's actually tainted.
2. Compare against the pod's `spec.tolerations` — either the pod is
   missing a toleration it should have (Helm values regression) or it was
   never meant to run on the tainted pool and its scheduling constraints
   changed unexpectedly.
3. Do **not** remove a taint to unblock a single pod without confirming why
   it was added (e.g. GPU/dedicated pools, cordoned-for-maintenance nodes).

### `affinity`

**Signal:** event contains `didn't match Pod's node affinity/selector` or
`didn't match pod affinity/anti-affinity rules`.

**Meaning:** `nodeSelector`/`nodeAffinity` requires a node label nothing
matches, or a `podAntiAffinity` rule can't be satisfied with current pod
placement (e.g. one-per-AZ / one-per-node rules on a shrunk cluster).

**Remediation:**
1. `kubectl --context <ctx> describe pod <pod> -n <ns> | grep -A10 Affinity`
   and compare against `kubectl --context <ctx> get nodes --show-labels`.
2. For anti-affinity: check if the cluster recently lost nodes/AZs (a
   Karpenter consolidation event or node group scale-down) making the
   existing anti-affinity rule impossible to satisfy — this is a capacity
   problem in disguise; cross-reference the `insufficient-*` remediation.
3. For a stale `nodeSelector`, check whether the labeling convention changed
   (e.g. a node-pool rename) and fix the Helm values, not the live pod spec.

### `pvc-unbound`

**Signal:** event contains `persistentvolumeclaim` / `unbound... volume` /
`WaitForFirstConsumer`.

**Meaning:** the pod's PVC has not bound to a PersistentVolume yet.

**Remediation:**
1. `kubectl --context <ctx> -n <ns> get pvc` — check `STATUS` (`Pending`
   means the StorageClass has no provisioner match or capacity, `Bound`
   with the pod still Pending points elsewhere).
2. `kubectl --context <ctx> -n <ns> describe pvc <name>` for provisioner
   events (EBS CSI driver errors, AZ mismatch with `WaitForFirstConsumer`
   binding mode, volume size/type limits).
3. `WaitForFirstConsumer` StorageClasses only provision once a consuming
   pod is scheduled — if the pod itself can't schedule for an unrelated
   reason (e.g. capacity), the PVC will show `Pending` as a downstream
   symptom, not the root cause; check the pod's other scheduling
   constraints first.

### `image-pull`

**Signal:** container `waiting.reason` is `ImagePullBackOff` or
`ErrImagePull` (pod IS scheduled to a node, then fails to start — this can
still surface transiently as `Pending` phase before transitioning to
`ContainerCreating`/`CrashLoopBackOff`).

**Meaning:** the node can't pull the image — wrong tag/digest, registry
auth failure, or registry unreachable from that node/VPC.

**Remediation:**
1. `kubectl --context <ctx> -n <ns> describe pod <pod>` for the exact
   registry error message (`manifest unknown`, `unauthorized`, `dial tcp`
   timeout).
2. Confirm the image reference and tag exist in Artifactory
   (`hs-search-artifactory-docker` skill) and that the node's
   `imagePullSecrets`/IRSA role can authenticate.
3. Network-path issue (registry unreachable): check egress proxy health
   (`envoy-egress-proxy-oncaller` skill) if the node routes through it.

### `resource-quota`

**Signal:** event contains `exceeded quota` / `forbidden ... quota`.

**Meaning:** the namespace's `ResourceQuota` object rejected the pod at
admission (not a node-capacity problem — the pod never gets a scheduling
decision at all in some quota-rejection cases, but still surfaces as
`Pending` until resolved).

**Remediation:**
1. `kubectl --context <ctx> -n <ns> get resourcequota -o yaml` to see the
   limit that was hit (`used` vs `hard`).
2. Either the namespace's workloads grew (legitimate — raise the quota via
   the namespace's Helm chart / gitops values) or something is leaking
   replicas/requests (investigate before raising the limit).
3. **Note:** `ResourceQuota` objects are not a common pattern across this
   estate as of this writing — if you find one blocking scheduling, also
   flag it as noteworthy/unusual in the report, not just routine.

### `node-capacity-other`

**Signal:** event contains a generic `0/N nodes are available` summary that
didn't match any of the more specific phrases above (e.g. multiple
overlapping predicate failures, `max node group size reached`, no
capacity in any AZ for the requested instance type).

**Remediation:** read the full raw event message
(`evidence` field / `kubectl describe pod`) — it enumerates every predicate
that failed across every node; treat it as a superset of the categories
above and re-triage manually if it's ambiguous. Cross-reference
`devops-oncall-karpenter` if a NodePool/EC2NodeClass provisioning failure is
implicated.

### `unknown`

**Signal:** no `FailedScheduling`/`FailedMount` event found at all.

**Meaning:** either the pod is brand new and still in the normal scheduling
queue (age < 60s — not an incident), or the events have already rolled off
(K8s events default TTL is ~1h) and the pod has been stuck longer without a
fresh triggering event.

**Remediation:** re-run the check in 1-2 minutes if age < 60s. Otherwise
`kubectl --context <ctx> -n <ns> describe pod <pod>` directly (the `Events`
section on a fresh `describe` call can surface state the cached
`get events` list missed) and check `kubectl get pod <pod> -o yaml` for
`status.conditions` (`PodScheduled: False` with a `reason`/`message`).
