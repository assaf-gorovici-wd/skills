#!/usr/bin/env bash
# Deterministic root-cause triage for Pending pods on ONE cluster context.
#
# Mirrors the production alert rule (mined from CriticalPendingPods, see
# references/alert-response.md for the full raw alert):
#   min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0
#
# The alert is namespace-agnostic and severity=critical whenever ANY pod in
# ANY namespace is Pending -- it carries no root-cause information itself.
# "Pending" has many possible causes (insufficient node capacity, taints,
# node/pod affinity, unbound PVCs, image pull failures, resource quotas), so
# this script inspects each Pending pod's scheduling events via `kubectl
# describe`/`kubectl get events` and buckets it into a concrete category --
# never guess the cause from the alert alone.
#
# Usage:
#   scripts/check-pending-pods.sh <kube-context> <output-dir> [namespace]
#
# [namespace] optionally scopes the sweep to one namespace (matches the
# alert's per-namespace grouping); omit to sweep the whole cluster.
#
# Writes <output-dir>/pending_pods.json (always, even on partial failure)
# with shape:
#   {
#     "context": "...", "cluster": "...", "checkedAt": "<ISO8601>",
#     "findings": [ { "priority": "P0|P1|P2", "namespace": "...", "pod": "...",
#                     "ageSeconds": n, "category": "...", "reason": "...",
#                     "evidence": "..." } ],
#     "counts": { "P0": n, "P1": n, "P2": n, "byCategory": {...} }
#   }
#
# Category taxonomy (see references/alert-response.md for remediation per category):
#   insufficient-cpu, insufficient-memory, taints, affinity, pvc-unbound,
#   image-pull, resource-quota, node-capacity-other, unknown
set -uo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <kube-context> <output-dir> [namespace]" >&2
  exit 2
fi

CTX="$1"
OUT_DIR="$2"
NAMESPACE="${3:-}"
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/pending_pods.json"

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  jq -n --arg ctx "$CTX" '{context:$ctx, cluster:"unknown", checkedAt:(now|todate), findings:[{priority:"P1",namespace:"n/a",pod:"n/a",ageSeconds:0,category:"unknown",reason:"missing kubectl/jq on runner",evidence:"tooling unavailable"}], counts:{P0:0,P1:1,P2:0,byCategory:{}}}' > "$OUT_FILE" 2>/dev/null || true
  exit 1
fi

CLUSTER_NAME="$(echo "$CTX" | sed -E 's#^arn:aws:eks:[^:]+:[^:]+:cluster/##')"
NOW_EPOCH="$(date +%s)"
FINDINGS=()

add_finding() {
  local priority="$1" namespace="$2" pod="$3" age="$4" category="$5" reason="$6" evidence="$7"
  FINDINGS+=("$(jq -n --arg p "$priority" --arg ns "$namespace" --arg pod "$pod" --argjson age "$age" \
    --arg cat "$category" --arg r "$reason" --arg e "$evidence" \
    '{priority:$p, namespace:$ns, pod:$pod, ageSeconds:$age, category:$cat, reason:$r, evidence:$e}')")
}

NS_ARGS=(--all-namespaces)
if [[ -n "$NAMESPACE" ]]; then
  NS_ARGS=(-n "$NAMESPACE")
fi

PENDING_JSON="$(kubectl --context "$CTX" "${NS_ARGS[@]}" get pods --field-selector=status.phase=Pending -o json 2>/dev/null || echo '{"items":[]}')"
POD_COUNT="$(echo "$PENDING_JSON" | jq '.items | length')"

if [[ "$POD_COUNT" -eq 0 ]]; then
  jq -n --arg ctx "$CTX" --arg cluster "$CLUSTER_NAME" \
    '{context:$ctx, cluster:$cluster, checkedAt:(now|todate), findings:[], counts:{P0:0,P1:0,P2:0,byCategory:{}}}' > "$OUT_FILE"
  echo "Wrote $OUT_FILE (no Pending pods found)"
  exit 0
fi

# One namespace-wide events fetch per namespace is cheaper than one `describe`
# per pod when many pods are pending in the same namespace (e.g. a capacity
# outage). Cache per-namespace event dumps.
declare -A EVENTS_CACHE

get_events_for_pod() {
  local ns="$1" pod="$2"
  if [[ -z "${EVENTS_CACHE[$ns]+x}" ]]; then
    EVENTS_CACHE[$ns]="$(kubectl --context "$CTX" -n "$ns" get events \
      --field-selector=involvedObject.kind=Pod \
      --sort-by=.lastTimestamp -o json 2>/dev/null || echo '{"items":[]}')"
  fi
  echo "${EVENTS_CACHE[$ns]}" | jq -r --arg pod "$pod" \
    '[.items[] | select(.involvedObject.name==$pod and (.reason=="FailedScheduling" or .reason=="FailedMount" or .reason=="FailedAttachVolume" or .reason=="Failed"))] | sort_by(.lastTimestamp) | last | .message // ""'
}

categorize() {
  local msg="$1"
  local lower
  lower="$(echo "$msg" | tr '[:upper:]' '[:lower:]')"
  if echo "$lower" | grep -qE 'insufficient cpu'; then
    echo "insufficient-cpu"
  elif echo "$lower" | grep -qE 'insufficient memory'; then
    echo "insufficient-memory"
  elif echo "$lower" | grep -qE 'untolerated taint|node\(s\) had taint'; then
    echo "taints"
  elif echo "$lower" | grep -qE "didn't match pod's node affinity|node\(s\) didn't match node selector|didn't match pod affinity|didn't match pod anti-affinity"; then
    echo "affinity"
  elif echo "$lower" | grep -qE 'persistentvolumeclaim|pvc|unbound.*volume|volume.*not.*bound|waitforfirstconsumer'; then
    echo "pvc-unbound"
  elif echo "$lower" | grep -qE 'exceeded quota|forbidden.*quota'; then
    echo "resource-quota"
  elif echo "$lower" | grep -qE 'nodes are available|preemption|max node group size reached|no nodes available'; then
    echo "node-capacity-other"
  elif [[ -z "$msg" ]]; then
    echo "unknown"
  else
    echo "node-capacity-other"
  fi
}

CAPACITY_CATEGORIES="insufficient-cpu insufficient-memory node-capacity-other"
CAPACITY_POD_COUNT=0

while IFS= read -r row; do
  [[ -z "$row" ]] && continue
  ns="$(echo "$row" | jq -r '.namespace')"
  pod="$(echo "$row" | jq -r '.pod')"
  created="$(echo "$row" | jq -r '.creationTimestamp')"
  age_epoch="$(date -d "$created" +%s 2>/dev/null || date -j -f "%Y-%m-%dT%H:%M:%SZ" "$created" +%s 2>/dev/null || echo "$NOW_EPOCH")"
  age=$(( NOW_EPOCH - age_epoch ))

  # Also check for image-pull failures via container waiting reasons -- these
  # do not show as FailedScheduling events (the pod IS scheduled to a node,
  # then fails to start), but the pod can still surface as Pending phase.
  waiting_reason="$(echo "$PENDING_JSON" | jq -r --arg ns "$ns" --arg pod "$pod" \
    '.items[] | select(.metadata.namespace==$ns and .metadata.name==$pod) | (.status.containerStatuses // [])[0].state.waiting.reason // ""')"

  if [[ "$waiting_reason" == "ImagePullBackOff" || "$waiting_reason" == "ErrImagePull" ]]; then
    detail="$(echo "$PENDING_JSON" | jq -r --arg ns "$ns" --arg pod "$pod" \
      '.items[] | select(.metadata.namespace==$ns and .metadata.name==$pod) | (.status.containerStatuses // [])[0].state.waiting.message // ""')"
    add_finding "P1" "$ns" "$pod" "$age" "image-pull" "container waiting: $waiting_reason" "$detail"
    continue
  fi

  event_msg="$(get_events_for_pod "$ns" "$pod")"

  # Scheduling latency <60s with no FailedScheduling event yet is normal
  # queueing, not an incident -- classify low priority, do not chase.
  if [[ -z "$event_msg" && "$age" -lt 60 ]]; then
    add_finding "P2" "$ns" "$pod" "$age" "unknown" "no scheduling event yet, pod age < 60s" "likely still in normal scheduling queue -- re-check in 1-2 minutes"
    continue
  fi

  category="$(categorize "$event_msg")"

  if [[ -z "$event_msg" ]]; then
    add_finding "P2" "$ns" "$pod" "$age" "unknown" "no FailedScheduling/FailedMount event found despite Pending age >= 60s" "inspect manually: kubectl --context $CTX -n $ns describe pod $pod"
    continue
  fi

  priority="P1"
  for c in $CAPACITY_CATEGORIES; do
    if [[ "$category" == "$c" ]]; then
      CAPACITY_POD_COUNT=$((CAPACITY_POD_COUNT + 1))
    fi
  done

  add_finding "$priority" "$ns" "$pod" "$age" "$category" "$event_msg" "kubectl --context $CTX -n $ns describe pod $pod"
done < <(echo "$PENDING_JSON" | jq -c '.items[] | {namespace: .metadata.namespace, pod: .metadata.name, creationTimestamp: .metadata.creationTimestamp}')

# Escalate to P0 if node-capacity issues span 3+ pods -- likely a cluster-wide
# capacity exhaustion (Karpenter not scaling, node group at max, AZ capacity
# shortage) rather than one misconfigured pod. Cross-reference the sibling
# devops-oncall-karpenter skill for autoscaler-controller health in that case.
if [[ "$CAPACITY_POD_COUNT" -ge 3 ]]; then
  REBUILT=()
  for f in "${FINDINGS[@]}"; do
    cat_val="$(echo "$f" | jq -r '.category')"
    is_capacity=false
    for c in $CAPACITY_CATEGORIES; do
      [[ "$cat_val" == "$c" ]] && is_capacity=true
    done
    if [[ "$is_capacity" == true ]]; then
      REBUILT+=("$(echo "$f" | jq '.priority = "P0"')")
    else
      REBUILT+=("$f")
    fi
  done
  FINDINGS=("${REBUILT[@]}")
fi

P0=0; P1=0; P2=0
FINDINGS_JSON="[]"
if [[ ${#FINDINGS[@]} -gt 0 ]]; then
  FINDINGS_JSON="$(printf '%s\n' "${FINDINGS[@]}" | jq -s '.')"
  P0="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P0")] | length')"
  P1="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P1")] | length')"
  P2="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P2")] | length')"
fi
BY_CATEGORY="$(echo "$FINDINGS_JSON" | jq -r 'group_by(.category) | map({key: .[0].category, value: length}) | from_entries')"

jq -n \
  --arg ctx "$CTX" \
  --arg cluster "$CLUSTER_NAME" \
  --argjson findings "$FINDINGS_JSON" \
  --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" \
  --argjson bycat "$BY_CATEGORY" \
  '{
    context: $ctx,
    cluster: $cluster,
    checkedAt: (now | todate),
    findings: $findings,
    counts: { P0: $p0, P1: $p1, P2: $p2, byCategory: $bycat }
  }' > "$OUT_FILE"

echo "Wrote $OUT_FILE (P0=$P0 P1=$P1 P2=$P2, $POD_COUNT Pending pods total)"
