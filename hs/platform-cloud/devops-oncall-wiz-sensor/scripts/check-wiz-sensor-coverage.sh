#!/usr/bin/env bash
# Deterministically reproduce, via kubectl, the same coverage gap that the
# WizSensorMissingOnNode Prometheus/VictoriaMetrics rule detects with PromQL:
#
#   kube_node_status_condition{condition="Ready", status="true"} == 1
#   unless on (cluster, node)
#   (
#     kube_pod_info{namespace="wiz-sensor", pod=~"wiz-sensor-.*"}
#     and on (cluster, namespace, pod)
#     kube_pod_status_phase{phase="Running"} == 1
#   )
#
# i.e.: every node that is Ready but has no Running wiz-sensor-* pod
# scheduled on it. The alert fires after a 30m grace period (`for: 30m`) —
# this script does not enforce that grace period itself (it has no access to
# "how long has this been true"); the caller should treat a bare gap as
# suspect and only escalate to P0/P1 if it persists across a re-run ~30m
# apart, mirroring the rule's `for:` clause.
#
# Source of truth for the rule: k8s_resources
# infra-references/wiz-sensor/helm/values.yaml (prometheusRule.groups.wiz-sensor.rules.WizSensorMissingOnNode).
# DaemonSet chart: charts.wiz.io wiz-sensor, deployed to namespace "wiz-sensor",
# tolerations: `- operator: Exists` (catch-all — should schedule on every
# node regardless of taints), priorityClassName: system-node-critical.
#
# Usage:
#   scripts/check-wiz-sensor-coverage.sh <context> <output_json_path>
#
# Writes a single JSON object to <output_json_path> (always — even on
# partial kubectl failures, so downstream filtering never breaks on a
# missing file) with per-node findings and a `counts` object.
set -uo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <context> <output_json_path>" >&2
  exit 2
fi

CTX="$1"
OUT="$2"
NAMESPACE="wiz-sensor"
DAEMONSET_NAME="wiz-sensor"

mkdir -p "$(dirname "$OUT")"

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  jq -n --arg cluster "$CTX" \
    '{cluster: $cluster, error: "kubectl or jq not found in PATH", findings: [], counts: {P0:0,P1:0,P2:0,P3:0}}' \
    > "$OUT" 2>/dev/null || echo "{\"cluster\":\"$CTX\",\"error\":\"kubectl/jq missing\",\"findings\":[],\"counts\":{\"P0\":0,\"P1\":0,\"P2\":0,\"P3\":0}}" > "$OUT"
  exit 0
fi

fail() {
  jq -n --arg cluster "$CTX" --arg err "$1" \
    '{cluster: $cluster, error: $err, findings: [], counts: {P0:0,P1:0,P2:0,P3:0}}' \
    > "$OUT"
  exit 0
}

# --- 1. Ready nodes -----------------------------------------------------
READY_NODES_JSON="$(kubectl --context "$CTX" get nodes -o json 2>/dev/null)" \
  || fail "kubectl get nodes failed (auth/connectivity)"

READY_NODES="$(echo "$READY_NODES_JSON" | jq -r '
  [.items[] | select(
    (.status.conditions[]? | select(.type=="Ready" and .status=="True")) != null
  ) | .metadata.name] // []
')" || fail "failed to parse node list"

# --- 2. wiz-sensor DaemonSet rollout status -----------------------------
DS_JSON="$(kubectl --context "$CTX" get daemonset -n "$NAMESPACE" "$DAEMONSET_NAME" -o json 2>/dev/null)"
DS_MISSING=false
if [[ -z "$DS_JSON" ]]; then
  DS_MISSING=true
  DS_JSON='{}'
fi

DS_DESIRED="$(echo "$DS_JSON" | jq -r '.status.desiredNumberScheduled // 0')"
DS_READY="$(echo "$DS_JSON" | jq -r '.status.numberReady // 0')"
DS_AVAILABLE="$(echo "$DS_JSON" | jq -r '.status.numberAvailable // 0')"
DS_MISSCHEDULED="$(echo "$DS_JSON" | jq -r '.status.numberMisscheduled // 0')"
DS_TOLERATIONS="$(echo "$DS_JSON" | jq -c '.spec.template.spec.tolerations // []')"

# --- 3. Running wiz-sensor-* pods, mapped to node -----------------------
PODS_JSON="$(kubectl --context "$CTX" get pods -n "$NAMESPACE" -o json 2>/dev/null)" \
  || fail "kubectl get pods -n $NAMESPACE failed"

RUNNING_NODES="$(echo "$PODS_JSON" | jq -r '
  [.items[]
    | select(.metadata.name | test("^wiz-sensor-"))
    | select(.status.phase == "Running")
    | .spec.nodeName
  ] // []
')" || RUNNING_NODES='[]'

ALL_PODS_BY_NODE="$(echo "$PODS_JSON" | jq -c '
  [.items[] | select(.metadata.name | test("^wiz-sensor-")) | {
    node: .spec.nodeName,
    pod: .metadata.name,
    phase: .status.phase,
    reason: (.status.containerStatuses[0].state.waiting.reason // .status.reason // null),
    restarts: ([.status.containerStatuses[]?.restartCount] | add // 0)
  }]
')"

# --- 4. Coverage gap = Ready nodes NOT in RUNNING_NODES ------------------
GAP_NODES="$(jq -n --argjson ready "$READY_NODES" --argjson running "$RUNNING_NODES" '
  $ready - $running
')"

# --- 5. Per-gap-node detail: taints + any wiz-sensor pod present at all --
FINDINGS="[]"
GAP_COUNT="$(echo "$GAP_NODES" | jq 'length')"

if [[ "$GAP_COUNT" -gt 0 ]]; then
  while IFS= read -r node; do
    [[ -z "$node" ]] && continue
    NODE_JSON="$(kubectl --context "$CTX" get node "$node" -o json 2>/dev/null || echo '{}')"
    TAINTS="$(echo "$NODE_JSON" | jq -c '.spec.taints // []')"
    NODE_POD="$(echo "$ALL_PODS_BY_NODE" | jq -c --arg n "$node" '[.[] | select(.node == $n)] | first // null')"

    # Classify: if a pod exists on the node but isn't Running -> scheduling/
    # image/crash issue (P2, likely transient). If no pod object exists at
    # all on a Ready node -> true DaemonSet scheduling gap (P1, matches the
    # production alert severity=critical once it persists past for:30m).
    if [[ "$NODE_POD" == "null" ]]; then
      PRIORITY="P1"
      REASON="no_wiz_sensor_pod_scheduled"
    else
      PHASE="$(echo "$NODE_POD" | jq -r '.phase')"
      RSN="$(echo "$NODE_POD" | jq -r '.reason // "unknown"')"
      PRIORITY="P2"
      REASON="pod_present_not_running:${PHASE}:${RSN}"
    fi

    FINDINGS="$(jq -n --argjson findings "$FINDINGS" \
      --arg node "$node" --arg priority "$PRIORITY" --arg reason "$REASON" \
      --argjson taints "$TAINTS" --argjson pod "$NODE_POD" \
      --arg cluster "$CTX" '
      $findings + [{
        cluster: $cluster,
        node: $node,
        priority: $priority,
        reason: $reason,
        taints: $taints,
        pod: $pod,
        alertname: "WizSensorMissingOnNode",
        alertgroup: "wiz-sensor.rules"
      }]
    ')"
  done <<< "$(echo "$GAP_NODES" | jq -r '.[]')"
fi

# DaemonSet-level P0: chart missing entirely, or desired==0 on a cluster
# that has Ready nodes (misscheduled/blocked everywhere), or misscheduled>0.
if [[ "$DS_MISSING" == true ]]; then
  FINDINGS="$(jq -n --argjson findings "$FINDINGS" --arg cluster "$CTX" '
    $findings + [{
      cluster: $cluster, node: null, priority: "P0",
      reason: "wiz_sensor_daemonset_not_found_in_namespace_wiz-sensor",
      taints: [], pod: null, alertname: "WizSensorMissingOnNode",
      alertgroup: "wiz-sensor.rules"
    }]
  ')"
elif [[ "$DS_MISSCHEDULED" -gt 0 ]]; then
  FINDINGS="$(jq -n --argjson findings "$FINDINGS" --arg cluster "$CTX" --arg n "$DS_MISSCHEDULED" '
    $findings + [{
      cluster: $cluster, node: null, priority: "P0",
      reason: ("daemonset_misscheduled_count_" + $n),
      taints: [], pod: null, alertname: "WizSensorMissingOnNode",
      alertgroup: "wiz-sensor.rules"
    }]
  ')"
fi

COUNTS="$(echo "$FINDINGS" | jq '
  reduce .[] as $f ({P0:0,P1:0,P2:0,P3:0}; .[$f.priority] += 1)
')"

jq -n \
  --arg cluster "$CTX" \
  --argjson findings "$FINDINGS" \
  --argjson counts "$COUNTS" \
  --arg ds_desired "$DS_DESIRED" --arg ds_ready "$DS_READY" \
  --arg ds_available "$DS_AVAILABLE" --arg ds_missing "$DS_MISSING" \
  --argjson tolerations "$DS_TOLERATIONS" \
  '{
    cluster: $cluster,
    daemonset: {
      namespace: "wiz-sensor",
      name: "wiz-sensor",
      missing: ($ds_missing == "true"),
      desiredNumberScheduled: ($ds_desired | tonumber),
      numberReady: ($ds_ready | tonumber),
      numberAvailable: ($ds_available | tonumber),
      tolerations: $tolerations
    },
    findings: $findings,
    counts: $counts
  }' > "$OUT"
