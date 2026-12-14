#!/usr/bin/env bash
# Deterministic check of the NATS JetStream health endpoint inside each running
# EventBus pod, via the NATS monitoring port (8222/healthz). Classifies a pod
# whose JetStream monitor endpoint does not report healthy as P0 (bus down for
# that replica) and writes strict JSON to the given output path.
#
# Usage:
#   scripts/check-nats-jetstream.sh <context> <namespace> <eventbus-name> <output_json_path>
#
# Tries container names in order (main, nats, eventbus) then falls back to the
# pod's first container, since the exact NATS container name can vary by
# argo-events chart version.
set -euo pipefail

if [[ $# -lt 4 ]]; then
  echo "Usage: $0 <context> <namespace> <eventbus-name> <output_json_path>" >&2
  exit 2
fi

CONTEXT="$1"
NAMESPACE="$2"
EVENTBUS_NAME="$3"
OUT="$4"
MONITOR_PORT=8222
CANDIDATE_CONTAINERS=(main nats eventbus)

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"

POD_NAMES=$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "eventbus-name=${EVENTBUS_NAME}" \
  --field-selector=status.phase=Running -o jsonpath='{.items[*].metadata.name}' 2>/dev/null || true)

FINDINGS="[]"
if [[ -z "$POD_NAMES" ]]; then
  FINDINGS=$(jq -n '[{
    priority: "P0",
    object: "eventbus/'"${EVENTBUS_NAME}"'",
    reason: "No running pods to check JetStream health on",
    evidence: "kubectl get pods -l eventbus-name='"${EVENTBUS_NAME}"' returned zero Running pods"
  }]')
else
  for POD in $POD_NAMES; do
    CONTAINER=""
    AVAILABLE=$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pod "$POD" -o jsonpath='{.spec.containers[*].name}' 2>/dev/null || true)
    for CAND in "${CANDIDATE_CONTAINERS[@]}"; do
      if [[ " $AVAILABLE " == *" $CAND "* ]]; then
        CONTAINER="$CAND"
        break
      fi
    done
    if [[ -z "$CONTAINER" ]]; then
      CONTAINER=$(echo "$AVAILABLE" | awk '{print $1}')
    fi

    HEALTH_JSON=$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$POD" -c "$CONTAINER" -- \
      wget -q -T 5 -O - "http://127.0.0.1:${MONITOR_PORT}/healthz" 2>/dev/null || echo '')

    if [[ -z "$HEALTH_JSON" ]] || ! echo "$HEALTH_JSON" | grep -qi '"status"[[:space:]]*:[[:space:]]*"ok"'; then
      FINDING=$(jq -n --arg pod "$POD" --arg container "$CONTAINER" --arg raw "$HEALTH_JSON" '{
        priority: "P0",
        object: ("pod/" + $pod),
        reason: "NATS JetStream /healthz not OK",
        evidence: ("container=" + $container + " response=" + (if $raw == "" then "<no response>" else $raw end))
      }')
      FINDINGS=$(jq -n --argjson existing "$FINDINGS" --argjson new "$FINDING" '$existing + [$new]')
    fi
  done
fi

jq -n \
  --arg cluster "$CONTEXT" \
  --arg namespace "$NAMESPACE" \
  --arg eventbus "$EVENTBUS_NAME" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    namespace: $namespace,
    eventbus: $eventbus,
    check: "nats_jetstream_health",
    findings: $findings,
    counts: {
      P0: ($findings | map(select(.priority=="P0")) | length),
      P1: ($findings | map(select(.priority=="P1")) | length)
    }
  }' > "$OUT"

echo "wrote $OUT"
