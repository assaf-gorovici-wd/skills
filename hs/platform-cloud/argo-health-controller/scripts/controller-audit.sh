#!/usr/bin/env bash
# Deterministic audit of the argocd-application-controller StatefulSet pods on
# a single kube-context. Checks restarts/CrashLoopBackOff, OOMKilled events,
# and resource starvation (CPU throttling / unschedulable-pending state).
# All matches are tagged P0 - a controller outage blocks all syncs cluster-wide.
#
# Usage:
#   scripts/controller-audit.sh --context <kube-context> --output <path/to/controller_health.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
LABEL_SELECTOR="app.kubernetes.io/name=argocd-application-controller"
NAMESPACE="argocd"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)
      CONTEXT="${2:-}"
      shift 2
      ;;
    --output)
      OUTPUT="${2:-}"
      shift 2
      ;;
    --namespace)
      NAMESPACE="${2:-}"
      shift 2
      ;;
    --label-selector)
      LABEL_SELECTOR="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/controller_health.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

PODS_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "$LABEL_SELECTOR" -o json 2>&1)" || {
  jq -n --arg cluster "$CONTEXT" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg err "$PODS_RAW" \
    '{cluster:$cluster, sub_skill:"controller_health", generated_at:$ts, findings:[{priority:"P0", object:"argocd-application-controller", kind:"Pod", reason:"kubectl error listing controller pods", evidence:$err, remediation:"verify kube-context auth and argocd namespace access - if the controller itself is unreachable, treat as an outage"}], counts:{P0:1,P1:0,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

POD_COUNT="$(echo "$PODS_RAW" | jq '.items | length')"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

if [[ "$POD_COUNT" -eq 0 ]]; then
  NOTE=$(jq -n '{priority:"P0", object:"argocd-application-controller", kind:"Pod", reason:"no controller pods found matching label selector", evidence:"0 pods returned for '"$LABEL_SELECTOR"' in namespace '"$NAMESPACE"'", remediation:"verify the StatefulSet exists and is not scaled to 0; check ArgoCD install health"}')
  jq --argjson n "$NOTE" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
else
  echo "$PODS_RAW" | jq -c '.items[]' | while read -r pod; do
    POD_NAME="$(echo "$pod" | jq -r '.metadata.name')"
    PHASE="$(echo "$pod" | jq -r '.status.phase // "Unknown"')"

    # Restarts / CrashLoopBackOff.
    CRASH_INFO="$(echo "$pod" | jq -r '
      [
        (.status.containerStatuses // [])[]
        | select(
            (.state.waiting.reason // "" | test("CrashLoopBackOff")) or
            (.restartCount // 0) > 3
          )
        | "container=" + .name + " restarts=" + (.restartCount|tostring) + " waiting_reason=" + (.state.waiting.reason // "none")
      ] | join("; ")
    ')"
    if [[ -n "$CRASH_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$CRASH_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"controller pod restarting repeatedly / CrashLoopBackOff", evidence:$ev, remediation:"kubectl logs --previous the crashing container for the fatal/panic line; check recent config or resource changes"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi

    # OOMKilled (current or previous terminated state).
    OOM_INFO="$(echo "$pod" | jq -r '
      [
        (.status.containerStatuses // [])[]
        | select(
            (.state.terminated.reason // "" | test("OOMKilled")) or
            (.lastState.terminated.reason // "" | test("OOMKilled"))
          )
        | "container=" + .name + " reason=OOMKilled exitCode=" + ((.state.terminated.exitCode // .lastState.terminated.exitCode // 0)|tostring)
      ] | join("; ")
    ')"
    if [[ -n "$OOM_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$OOM_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"controller container OOMKilled", evidence:$ev, remediation:"raise resources.limits.memory on the argocd-application-controller StatefulSet or reduce controller shard/app load"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi

    # Resource starvation: Pending/Unschedulable phase, or scheduling-related conditions.
    if [[ "$PHASE" == "Pending" ]]; then
      SCHED_INFO="$(echo "$pod" | jq -r '
        [
          (.status.conditions // [])[]
          | select(.type == "PodScheduled" and .status == "False")
          | (.reason // "") + ": " + (.message // "")
        ] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "${SCHED_INFO:-phase=Pending, no PodScheduled=False condition detail available}" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"controller pod Pending/unschedulable (resource starvation)", evidence:$ev, remediation:"check node capacity/taints via kubectl describe pod; verify cluster autoscaler/Karpenter has headroom for this workload"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi
  done

  # CPU throttling via kubectl top (best-effort; not fatal if metrics-server unavailable).
  TOP_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" top pods -l "$LABEL_SELECTOR" --no-headers 2>/dev/null || true)"
  if [[ -n "$TOP_RAW" ]]; then
    while read -r line; do
      [[ -z "$line" ]] && continue
      POD_NAME="$(echo "$line" | awk '{print $1}')"
      CPU_USAGE="$(echo "$line" | awk '{print $2}')"
      # Cross-reference against the pod's CPU limit to flag throttling risk (usage at/above limit).
      LIMIT="$(echo "$PODS_RAW" | jq -r --arg pod "$POD_NAME" '
        .items[] | select(.metadata.name == $pod)
        | (.spec.containers[0].resources.limits.cpu // "")
      ')"
      if [[ -n "$LIMIT" ]]; then
        CPU_NUM="${CPU_USAGE%m}"
        LIMIT_NUM="$LIMIT"
        if [[ "$LIMIT" == *m ]]; then
          LIMIT_NUM="${LIMIT%m}"
        elif [[ "$LIMIT" =~ ^[0-9]+$ ]]; then
          LIMIT_NUM=$((LIMIT * 1000))
        fi
        if [[ "$CPU_NUM" =~ ^[0-9]+$ && "$LIMIT_NUM" =~ ^[0-9]+$ ]] && [[ "$CPU_NUM" -ge "$LIMIT_NUM" ]]; then
          FINDING=$(jq -n --arg pod "$POD_NAME" --arg usage "$CPU_USAGE" --arg limit "$LIMIT" \
            '{priority:"P0", object:$pod, kind:"Pod", reason:"controller CPU usage at/above configured limit (throttling risk)", evidence:("usage=" + $usage + " limit=" + $limit), remediation:"raise resources.limits.cpu on the argocd-application-controller StatefulSet or reduce controller load (sharding, app.resourceTrackingMethod)"}')
          jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
        fi
      fi
    done <<< "$TOP_RAW"
  fi
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    sub_skill: "controller_health",
    generated_at: $ts,
    findings: $findings,
    counts: {
      P0: ($findings | length),
      P1: 0,
      P2: 0,
      P3: 0
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
