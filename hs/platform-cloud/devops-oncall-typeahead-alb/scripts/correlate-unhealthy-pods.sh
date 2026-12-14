#!/usr/bin/env bash
# Correlate unhealthy ALB target IPs (from check-target-health.sh output) with
# typeahead-service pods on a given cluster, so an unhealthy-target finding
# can be traced to a specific pod/node instead of stopping at an IP address.
#
# typeahead-service's ingress uses `alb.ingress.kubernetes.io/target-type: ip`
# (see gitops/typeahead-service/helm/values.yaml onechart.ingress.annotations),
# so ALB targets are pod IPs directly — a straight `kubectl get pods -o wide`
# IP match is sufficient (no extra ENI/instance-id indirection needed).
#
# Usage:
#   correlate-unhealthy-pods.sh --context <kube-context> --target-health-file <path> --output-dir <dir> [--namespace typeahead-service]
#
# Writes <output-dir>/pod-correlation.json. Read-only (kubectl get/describe only).
set -euo pipefail

CONTEXT=""
TARGET_HEALTH_FILE=""
OUTPUT_DIR=""
NAMESPACE="typeahead-service"

usage() {
  cat <<EOF
Usage: $(basename "$0") --context <kube-context> --target-health-file <path> --output-dir <dir> [--namespace <ns>]
EOF
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="$2"; shift 2 ;;
    --target-health-file) TARGET_HEALTH_FILE="$2"; shift 2 ;;
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    --namespace) NAMESPACE="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -z "$CONTEXT" || -z "$TARGET_HEALTH_FILE" || -z "$OUTPUT_DIR" ]] && usage

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi

if [[ ! -f "$TARGET_HEALTH_FILE" ]]; then
  echo "target-health file not found: $TARGET_HEALTH_FILE" >&2
  exit 1
fi

mkdir -p "$OUTPUT_DIR"
OUT="$OUTPUT_DIR/pod-correlation.json"

UNHEALTHY_IPS="$(jq -r '[.findings[]? | select(.verdict != "ok") | .unhealthyTargets[]?.id] | unique | .[]' "$TARGET_HEALTH_FILE" 2>/dev/null || true)"

if [[ -z "$UNHEALTHY_IPS" ]]; then
  echo "No unhealthy target IPs in $TARGET_HEALTH_FILE — nothing to correlate." >&2
  jq -n '{findings: []}' > "$OUT"
  exit 0
fi

if ! kubectl config use-context "$CONTEXT" >/dev/null 2>&1; then
  echo "ERROR: failed to switch to context $CONTEXT" >&2
  jq -n --arg ctx "$CONTEXT" '{error: ("kubectl context switch failed: " + $ctx), findings: []}' > "$OUT"
  exit 1
fi

PODS_JSON="$(kubectl --context "$CONTEXT" get pods -n "$NAMESPACE" -o json 2>/dev/null || echo '{"items":[]}')"

FINDINGS="[]"
while IFS= read -r ip; do
  [[ -z "$ip" ]] && continue
  POD_INFO="$(echo "$PODS_JSON" | jq -c --arg ip "$ip" '
    [.items[] | select(.status.podIP == $ip)]
    | .[0]
    | if . == null then null else {
        name: .metadata.name,
        node: .spec.nodeName,
        phase: .status.phase,
        ready: ([.status.containerStatuses[]?.ready] | all),
        restartCount: ([.status.containerStatuses[]?.restartCount] | add // 0),
        containerStatuses: [.status.containerStatuses[]? | {name, ready, restartCount, state}]
      } end
  ')"

  if [[ "$POD_INFO" == "null" ]]; then
    EVENTS="N/A (no matching pod found — target IP may belong to a terminated/rotated pod)"
    FINDING="$(jq -n --arg ip "$ip" --arg events "$EVENTS" '{targetIp: $ip, pod: null, events: $events}')"
  else
    POD_NAME="$(echo "$POD_INFO" | jq -r '.name')"
    EVENTS_JSON="$(kubectl --context "$CONTEXT" get events -n "$NAMESPACE" \
      --field-selector "involvedObject.name=$POD_NAME" \
      --sort-by='.lastTimestamp' -o json 2>/dev/null \
      | jq -c '[.items[-5:][]? | {reason, message, lastTimestamp, type}]' || echo '[]')"
    FINDING="$(jq -n --arg ip "$ip" --argjson pod "$POD_INFO" --argjson events "$EVENTS_JSON" \
      '{targetIp: $ip, pod: $pod, recentEvents: $events}')"
  fi
  FINDINGS="$(echo "$FINDINGS" | jq --argjson f "$FINDING" '. + [$f]')"
done <<< "$UNHEALTHY_IPS"

echo "$FINDINGS" | jq --arg ctx "$CONTEXT" --arg ns "$NAMESPACE" '{context: $ctx, namespace: $ns, findings: .}' > "$OUT"
echo "correlated $(echo "$FINDINGS" | jq 'length') unhealthy target(s) -> $OUT"

