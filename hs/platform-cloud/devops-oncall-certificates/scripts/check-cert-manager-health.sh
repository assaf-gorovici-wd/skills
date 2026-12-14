#!/usr/bin/env bash
# Deterministic cert-manager controller/webhook/cainjector health check for a single
# kubectl context. Covers the CertManagerAbsent failure mode (controller missing from
# Prometheus service discovery) at the cluster level, plus the underlying pod state
# that usually causes it.
#
# Usage:
#   scripts/check-cert-manager-health.sh --context <kubectl-context> --out <findings.json>
#
# Writes a JSON document to --out with shape:
#   { "cluster": "<context>", "namespace": "cert-manager", "findings": [ {..} ], "counts": {P0,P1,P2,P3} }
# Each finding has: priority, alert, object, reason, evidence.
# Never modifies cluster state — read-only kubectl get/describe calls only.
set -euo pipefail

CONTEXT=""
OUT=""
NAMESPACE="cert-manager"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <kubectl-context> --out <findings.json> [--namespace cert-manager]" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"

FINDINGS="[]"

add_finding() {
  local priority="$1" alert="$2" object="$3" reason="$4" evidence="$5"
  FINDINGS="$(jq -c \
    --arg priority "$priority" --arg alert "$alert" --arg object "$object" \
    --arg reason "$reason" --arg evidence "$evidence" \
    '. + [{priority:$priority, alert:$alert, object:$object, reason:$reason, evidence:$evidence}]' \
    <<<"$FINDINGS")"
}

# 1. Namespace exists at all
if ! kubectl --context "$CONTEXT" get ns "$NAMESPACE" >/dev/null 2>&1; then
  add_finding "P0" "CertManagerAbsent" "namespace/$NAMESPACE" \
    "namespace missing" "kubectl get ns $NAMESPACE returned non-zero on context $CONTEXT"
  echo "{\"cluster\":\"$CONTEXT\",\"namespace\":\"$NAMESPACE\",\"findings\":$FINDINGS,\"counts\":{\"P0\":1,\"P1\":0,\"P2\":0,\"P3\":0}}" > "$OUT"
  cat "$OUT"
  exit 0
fi

# 2. cert-manager controller/webhook/cainjector pod state
PODS_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -o json 2>/dev/null || echo '{"items":[]}')"

while IFS= read -r pod; do
  NAME="$(jq -r '.metadata.name' <<<"$pod")"
  PHASE="$(jq -r '.status.phase // "Unknown"' <<<"$pod")"
  READY="$(jq -r '[.status.containerStatuses[]?.ready] | all' <<<"$pod")"
  RESTARTS="$(jq -r '[.status.containerStatuses[]?.restartCount] | add // 0' <<<"$pod")"
  WAITING_REASON="$(jq -r '[.status.containerStatuses[]?.state.waiting.reason] | map(select(. != null)) | first // ""' <<<"$pod")"

  if [[ "$WAITING_REASON" == "CrashLoopBackOff" ]]; then
    add_finding "P0" "CertManagerAbsent" "pod/$NAME" "CrashLoopBackOff" \
      "container waiting reason=CrashLoopBackOff, restarts=$RESTARTS"
  elif [[ "$PHASE" != "Running" ]]; then
    add_finding "P0" "CertManagerAbsent" "pod/$NAME" "not Running" \
      "phase=$PHASE"
  elif [[ "$READY" != "true" ]]; then
    add_finding "P1" "CertManagerAbsent" "pod/$NAME" "not Ready" \
      "phase=$PHASE ready=$READY restarts=$RESTARTS"
  elif [[ "$RESTARTS" -gt 5 ]]; then
    add_finding "P2" "CertManagerAbsent" "pod/$NAME" "high restart count" \
      "restarts=$RESTARTS (investigate even though currently Ready)"
  fi
done < <(jq -c '.items[]' <<<"$PODS_JSON")

if [[ "$(jq '.items | length' <<<"$PODS_JSON")" == "0" ]]; then
  add_finding "P0" "CertManagerAbsent" "deployment/cert-manager" "no pods found" \
    "kubectl get pods -n $NAMESPACE returned zero items — controller likely scaled to 0 or namespace evicted"
fi

# 3. Deployment replica health (controller/webhook/cainjector)
for DEPLOY in cert-manager cert-manager-webhook cert-manager-cainjector; do
  DEPLOY_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get deployment "$DEPLOY" -o json 2>/dev/null || echo "")"
  [[ -z "$DEPLOY_JSON" ]] && continue
  DESIRED="$(jq -r '.spec.replicas // 1' <<<"$DEPLOY_JSON")"
  AVAILABLE="$(jq -r '.status.availableReplicas // 0' <<<"$DEPLOY_JSON")"
  if [[ "$AVAILABLE" -lt "$DESIRED" ]]; then
    add_finding "P1" "CertManagerAbsent" "deployment/$DEPLOY" "availableReplicas < spec.replicas" \
      "desired=$DESIRED available=$AVAILABLE"
  fi
done

# 4. Webhook CA secret age (proxy for CertManagerWebhookCAExpiry*, ~1y validity heuristic)
SECRET_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get secret cert-manager-webhook-ca -o json 2>/dev/null || echo "")"
if [[ -n "$SECRET_JSON" ]]; then
  CREATED="$(jq -r '.metadata.creationTimestamp' <<<"$SECRET_JSON")"
  CREATED_EPOCH="$(date -j -f "%Y-%m-%dT%H:%M:%SZ" "$CREATED" +%s 2>/dev/null || date -d "$CREATED" +%s 2>/dev/null || echo 0)"
  NOW_EPOCH="$(date +%s)"
  AGE_DAYS=$(( (NOW_EPOCH - CREATED_EPOCH) / 86400 ))
  if [[ "$AGE_DAYS" -gt 359 ]]; then
    add_finding "P0" "CertManagerWebhookCAExpiryCritical" "secret/cert-manager-webhook-ca" \
      "age > 359 days" "createdAt=$CREATED ageDays=$AGE_DAYS (webhook admission will fail once the self-signed CA expires, blocking all Certificate/Issuer create-update)"
  elif [[ "$AGE_DAYS" -gt 335 ]]; then
    add_finding "P1" "CertManagerWebhookCAExpiryWarning" "secret/cert-manager-webhook-ca" \
      "age > 335 days" "createdAt=$CREATED ageDays=$AGE_DAYS"
  fi
fi

P0="$(jq '[.[] | select(.priority=="P0")] | length' <<<"$FINDINGS")"
P1="$(jq '[.[] | select(.priority=="P1")] | length' <<<"$FINDINGS")"
P2="$(jq '[.[] | select(.priority=="P2")] | length' <<<"$FINDINGS")"
P3="$(jq '[.[] | select(.priority=="P3")] | length' <<<"$FINDINGS")"

jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" \
  --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
  '{cluster:$cluster, namespace:$ns, findings:$findings, counts:{P0:$p0,P1:$p1,P2:$p2,P3:$p3}}' > "$OUT"

cat "$OUT"
