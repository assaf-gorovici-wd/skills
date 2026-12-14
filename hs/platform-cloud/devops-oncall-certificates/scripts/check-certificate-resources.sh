#!/usr/bin/env bash
# Deterministic check of individual cert-manager Certificate/CertificateRequest
# resources on a single kubectl context. Covers CertManagerCertNotReady and
# CertificateExpiry(Warning) failure modes — i.e. a specific Certificate object,
# not the controller itself (see check-cert-manager-health.sh for that).
#
# Usage:
#   scripts/check-certificate-resources.sh --context <kubectl-context> --out <findings.json> [--namespace <ns-or-all>]
#
# Default namespace is "all" (cluster-wide, cert-manager Certificates can live in
# any namespace, e.g. per-service TLS secrets). Writes the same findings JSON shape
# as check-cert-manager-health.sh so both files can be merged/filtered together.
set -euo pipefail

CONTEXT=""
OUT=""
NAMESPACE="all"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <kubectl-context> --out <findings.json> [--namespace all|<ns>]" >&2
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

if [[ "$NAMESPACE" == "all" ]]; then
  NS_FLAG=(-A)
else
  NS_FLAG=(-n "$NAMESPACE")
fi

CERTS_JSON="$(kubectl --context "$CONTEXT" "${NS_FLAG[@]}" get certificates.cert-manager.io -o json 2>/dev/null || echo '{"items":[]}')"

FINDINGS="[]"
add_finding() {
  local priority="$1" alert="$2" object="$3" reason="$4" evidence="$5"
  FINDINGS="$(jq -c \
    --arg priority "$priority" --arg alert "$alert" --arg object "$object" \
    --arg reason "$reason" --arg evidence "$evidence" \
    '. + [{priority:$priority, alert:$alert, object:$object, reason:$reason, evidence:$evidence}]' \
    <<<"$FINDINGS")"
}

NOW_EPOCH="$(date +%s)"

while IFS= read -r cert; do
  NAME="$(jq -r '.metadata.name' <<<"$cert")"
  NS="$(jq -r '.metadata.namespace' <<<"$cert")"
  READY_COND="$(jq -r '.status.conditions[]? | select(.type=="Ready")' <<<"$cert")"
  READY_STATUS="$(jq -r '.status // "Unknown"' <<<"$READY_COND")"
  READY_REASON="$(jq -r '.reason // "Unknown"' <<<"$READY_COND")"
  NOT_AFTER="$(jq -r '.status.notAfter // ""' <<<"$cert")"

  if [[ "$READY_STATUS" != "True" ]]; then
    add_finding "P1" "CertManagerCertNotReady" "certificate/$NS/$NAME" \
      "Ready condition != True" "status=$READY_STATUS reason=$READY_REASON"
    continue
  fi

  if [[ -n "$NOT_AFTER" ]]; then
    NOT_AFTER_EPOCH="$(date -j -f "%Y-%m-%dT%H:%M:%SZ" "$NOT_AFTER" +%s 2>/dev/null || date -d "$NOT_AFTER" +%s 2>/dev/null || echo 0)"
    DAYS_LEFT=$(( (NOT_AFTER_EPOCH - NOW_EPOCH) / 86400 ))
    if [[ "$DAYS_LEFT" -lt 14 ]]; then
      add_finding "P0" "CertificateExpiry" "certificate/$NS/$NAME" \
        "expires in < 14 days" "notAfter=$NOT_AFTER daysLeft=$DAYS_LEFT"
    elif [[ "$DAYS_LEFT" -lt 30 ]]; then
      add_finding "P1" "CertificateExpiryWarning" "certificate/$NS/$NAME" \
        "expires in < 30 days" "notAfter=$NOT_AFTER daysLeft=$DAYS_LEFT"
    fi
  fi
done < <(jq -c '.items[]' <<<"$CERTS_JSON")

# Stuck CertificateRequests (issuance failing at the CSR/order stage rather than
# the Certificate condition — often the earliest signal of an Issuer/ACME problem).
CR_JSON="$(kubectl --context "$CONTEXT" "${NS_FLAG[@]}" get certificaterequests.cert-manager.io -o json 2>/dev/null || echo '{"items":[]}')"
while IFS= read -r cr; do
  NAME="$(jq -r '.metadata.name' <<<"$cr")"
  NS="$(jq -r '.metadata.namespace' <<<"$cr")"
  READY_COND="$(jq -r '.status.conditions[]? | select(.type=="Ready")' <<<"$cr")"
  READY_STATUS="$(jq -r '.status // "Unknown"' <<<"$READY_COND")"
  READY_REASON="$(jq -r '.reason // "Unknown"' <<<"$READY_COND")"
  if [[ "$READY_STATUS" == "False" && "$READY_REASON" != "Pending" ]]; then
    add_finding "P1" "CertificateRequestFailed" "certificaterequest/$NS/$NAME" \
      "Ready=False and not Pending" "reason=$READY_REASON"
  fi
done < <(jq -c '.items[]' <<<"$CR_JSON")

P0="$(jq '[.[] | select(.priority=="P0")] | length' <<<"$FINDINGS")"
P1="$(jq '[.[] | select(.priority=="P1")] | length' <<<"$FINDINGS")"
P2="$(jq '[.[] | select(.priority=="P2")] | length' <<<"$FINDINGS")"
P3="$(jq '[.[] | select(.priority=="P3")] | length' <<<"$FINDINGS")"

jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" \
  --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
  '{cluster:$cluster, namespace:$ns, findings:$findings, counts:{P0:$p0,P1:$p1,P2:$p2,P3:$p3}}' > "$OUT"

cat "$OUT"
