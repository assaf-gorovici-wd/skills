#!/usr/bin/env bash
# Deterministic check of the Karpenter controller Deployment/pods/logs on a
# single cluster context. Writes controller_health.json to --out (or stdout).
# Never infers root cause beyond what kubectl/grep evidence shows.
#
# Usage:
#   scripts/check-controller-health.sh --context <ctx> [--namespace kube-system] \
#     [--release karpenter] [--out /path/controller_health.json]
#
# Findings priority:
#   P0 - no Ready pods at all (deployment scaled to 0, all pods CrashLoop/OOM/Pending)
#   P1 - degraded: some pods unhealthy, IAM/permission errors in logs, image pull errors
#   P2 - elevated restart count but currently Ready (recovered on its own)
#   P3 - informational (e.g. recent rollout/ArgoCD sync correlates with the alert window)
set -euo pipefail

NAMESPACE="kube-system"
RELEASE="karpenter"
OUT=""
CONTEXT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --release) RELEASE="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" ]]; then
  echo "Usage: $0 --context <ctx> [--namespace kube-system] [--release karpenter] [--out FILE]" >&2
  exit 2
fi

for bin in kubectl jq; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

KC=(kubectl --context "$CONTEXT" -n "$NAMESPACE")

# Pod label convention: upstream Karpenter Helm chart sets
# app.kubernetes.io/name=karpenter regardless of release name; the alert's
# PromQL matched on pod=~"karpenter-.*" (see references/alert-response.md).
PODS_JSON="$("${KC[@]}" get pods -l app.kubernetes.io/name=karpenter -o json 2>/dev/null || echo '{"items":[]}')"
POD_COUNT="$(echo "$PODS_JSON" | jq '.items | length')"

DEPLOY_JSON="$("${KC[@]}" get deployment "$RELEASE" -o json 2>/dev/null || echo 'null')"

FINDINGS="[]"
add_finding() {
  local priority="$1" reason="$2" object="$3" evidence="$4"
  FINDINGS="$(echo "$FINDINGS" | jq --arg p "$priority" --arg r "$reason" --arg o "$object" --arg e "$evidence" \
    '. + [{priority: $p, reason: $r, object: $o, evidence: $e}]')"
}

if [[ "$DEPLOY_JSON" == "null" ]]; then
  add_finding "P0" "karpenter Deployment not found" "deployment/$RELEASE" \
    "kubectl get deployment $RELEASE -n $NAMESPACE returned no object"
else
  DESIRED="$(echo "$DEPLOY_JSON" | jq '.spec.replicas // 0')"
  READY="$(echo "$DEPLOY_JSON" | jq '.status.readyReplicas // 0')"
  AVAILABLE="$(echo "$DEPLOY_JSON" | jq '.status.availableReplicas // 0')"
  if [[ "$DESIRED" -eq 0 ]]; then
    add_finding "P0" "karpenter Deployment scaled to zero replicas" "deployment/$RELEASE" \
      "spec.replicas=0 (someone/something scaled it down)"
  elif [[ "$READY" -eq 0 ]]; then
    add_finding "P0" "no ready karpenter controller replicas" "deployment/$RELEASE" \
      "spec.replicas=$DESIRED readyReplicas=$READY availableReplicas=$AVAILABLE"
  elif [[ "$READY" -lt "$DESIRED" ]]; then
    add_finding "P1" "karpenter Deployment degraded (partial availability)" "deployment/$RELEASE" \
      "spec.replicas=$DESIRED readyReplicas=$READY availableReplicas=$AVAILABLE"
  fi
fi

if [[ "$POD_COUNT" -eq 0 ]]; then
  add_finding "P0" "no karpenter pods found by label selector" "pods -l app.kubernetes.io/name=karpenter" \
    "0 pods matched in namespace $NAMESPACE"
else
  while IFS= read -r pod_row; do
    NAME="$(echo "$pod_row" | jq -r '.metadata.name')"
    PHASE="$(echo "$pod_row" | jq -r '.status.phase // "Unknown"')"
    RESTARTS="$(echo "$pod_row" | jq '[.status.containerStatuses[]?.restartCount // 0] | add // 0')"
    WAITING_REASON="$(echo "$pod_row" | jq -r '[.status.containerStatuses[]?.state.waiting.reason] | map(select(. != null)) | .[0] // ""')"
    TERMINATED_REASON="$(echo "$pod_row" | jq -r '[.status.containerStatuses[]?.lastState.terminated.reason] | map(select(. != null)) | .[0] // ""')"
    READY_COND="$(echo "$pod_row" | jq -r '[.status.conditions[]? | select(.type=="Ready") | .status] | .[0] // "Unknown"')"

    if [[ "$PHASE" != "Running" || "$READY_COND" != "True" ]]; then
      SEV="P0"
      REASON="pod not Running/Ready (phase=$PHASE, waiting=${WAITING_REASON:-none})"
      [[ "$POD_COUNT" -gt 1 ]] && SEV="P1"
      add_finding "$SEV" "$REASON" "pod/$NAME" \
        "phase=$PHASE ready=$READY_COND waitingReason=${WAITING_REASON:-none} lastTerminatedReason=${TERMINATED_REASON:-none} restarts=$RESTARTS"
    elif [[ "$RESTARTS" -ge 5 ]]; then
      add_finding "P2" "elevated restart count but currently Ready" "pod/$NAME" \
        "restarts=$RESTARTS lastTerminatedReason=${TERMINATED_REASON:-none} (recovered)"
    fi

    # Log scan: panics and IAM/permission errors are the two most common root
    # causes behind "no healthy scrape targets" once the pod IS Running.
    LOG_TAIL="$("${KC[@]}" logs "$NAME" --tail=300 2>/dev/null || true)"
    if [[ -z "$LOG_TAIL" ]]; then
      LOG_TAIL="$("${KC[@]}" logs "$NAME" --previous --tail=300 2>/dev/null || true)"
    fi
    if echo "$LOG_TAIL" | grep -qiE 'AccessDenied|is not authorized to perform|UnauthorizedOperation|InvalidClientTokenId'; then
      EVID="$(echo "$LOG_TAIL" | grep -iE 'AccessDenied|is not authorized to perform|UnauthorizedOperation|InvalidClientTokenId' | tail -1)"
      add_finding "P1" "IAM/permission error in controller logs (check IRSA role and controller-policy scope)" "pod/$NAME" "$EVID"
    fi
    if echo "$LOG_TAIL" | grep -qiE 'panic:|fatal error:'; then
      EVID="$(echo "$LOG_TAIL" | grep -iE 'panic:|fatal error:' | tail -1)"
      add_finding "P0" "controller panic/fatal error in logs" "pod/$NAME" "$EVID"
    fi
    if echo "$LOG_TAIL" | grep -qiE 'leader election lost|failed to acquire lease'; then
      EVID="$(echo "$LOG_TAIL" | grep -iE 'leader election lost|failed to acquire lease' | tail -1)"
      add_finding "P2" "leader election churn (informational unless persistent)" "pod/$NAME" "$EVID"
    fi
  done < <(echo "$PODS_JSON" | jq -c '.items[]')
fi

COUNTS="$(echo "$FINDINGS" | jq '{P0: (map(select(.priority=="P0")) | length), P1: (map(select(.priority=="P1")) | length), P2: (map(select(.priority=="P2")) | length), P3: (map(select(.priority=="P3")) | length)}')"

RESULT="$(jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" --argjson counts "$COUNTS" \
  '{cluster: $cluster, namespace: $ns, source: "check-controller-health", findings: $findings, counts: $counts}')"

if [[ -n "$OUT" ]]; then
  mkdir -p "$(dirname "$OUT")"
  echo "$RESULT" > "$OUT"
  echo "wrote $OUT ($(echo "$RESULT" | jq '.findings | length') findings)"
else
  echo "$RESULT"
fi
