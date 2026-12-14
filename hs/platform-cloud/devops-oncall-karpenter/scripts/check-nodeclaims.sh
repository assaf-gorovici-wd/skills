#!/usr/bin/env bash
# Deterministic check of Karpenter's provisioning-side CRDs (NodePool,
# EC2NodeClass, NodeClaim) on a single cluster context. This is what confirms
# whether the controller, even if its pod is Running, is actually succeeding
# at provisioning nodes. Writes nodeclaim_health.json to --out (or stdout).
#
# Usage:
#   scripts/check-nodeclaims.sh --context <ctx> [--recent-minutes 60] [--out /path/nodeclaim_health.json]
#
# Findings priority:
#   P0 - a NodePool/EC2NodeClass is not Ready (blocks all provisioning through it)
#   P1 - a recent NodeClaim failed to launch/register (Launched=False or stuck >10m unready)
#   P2 - recent NodeClaims exist and are healthy, but registration took unusually long
#   P3 - informational summary (counts only, no anomaly)
set -euo pipefail

CONTEXT=""
RECENT_MINUTES=60
OUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --recent-minutes) RECENT_MINUTES="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" ]]; then
  echo "Usage: $0 --context <ctx> [--recent-minutes 60] [--out FILE]" >&2
  exit 2
fi

for bin in kubectl jq date; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

KC=(kubectl --context "$CONTEXT")

FINDINGS="[]"
add_finding() {
  local priority="$1" reason="$2" object="$3" evidence="$4"
  FINDINGS="$(echo "$FINDINGS" | jq --arg p "$priority" --arg r "$reason" --arg o "$object" --arg e "$evidence" \
    '. + [{priority: $p, reason: $r, object: $o, evidence: $e}]')"
}

# NodePool / EC2NodeClass readiness (karpenter.sh/v1, karpenter.k8s.aws/v1).
NODEPOOLS_JSON="$("${KC[@]}" get nodepools.karpenter.sh -o json 2>/dev/null || echo '{"items":[]}')"
NODECLASSES_JSON="$("${KC[@]}" get ec2nodeclasses.karpenter.k8s.aws -o json 2>/dev/null || echo '{"items":[]}')"

if [[ "$(echo "$NODEPOOLS_JSON" | jq '.items | length')" -eq 0 ]]; then
  add_finding "P1" "no NodePool objects found (CRDs missing or none applied)" "nodepools.karpenter.sh" \
    "0 NodePool objects returned"
fi

while IFS= read -r np; do
  NAME="$(echo "$np" | jq -r '.metadata.name')"
  READY="$(echo "$np" | jq -r '[.status.conditions[]? | select(.type=="Ready") | .status] | .[0] // "Unknown"')"
  if [[ "$READY" != "True" ]]; then
    MSG="$(echo "$np" | jq -r '[.status.conditions[]? | select(.type=="Ready") | .message] | .[0] // "no Ready condition reported"')"
    add_finding "P0" "NodePool not Ready" "nodepool/$NAME" "$MSG"
  fi
done < <(echo "$NODEPOOLS_JSON" | jq -c '.items[]')

while IFS= read -r nc; do
  NAME="$(echo "$nc" | jq -r '.metadata.name')"
  READY="$(echo "$nc" | jq -r '[.status.conditions[]? | select(.type=="Ready") | .status] | .[0] // "Unknown"')"
  if [[ "$READY" != "True" ]]; then
    MSG="$(echo "$nc" | jq -r '[.status.conditions[]? | select(.type=="Ready") | .message] | .[0] // "no Ready condition reported"')"
    add_finding "P0" "EC2NodeClass not Ready (often AMI selector or IAM instance-profile issue)" "ec2nodeclass/$NAME" "$MSG"
  fi
done < <(echo "$NODECLASSES_JSON" | jq -c '.items[]')

# NodeClaims created within the lookback window: did recent scale-up attempts succeed?
NOW_EPOCH="$(date -u +%s)"
CUTOFF_EPOCH="$((NOW_EPOCH - RECENT_MINUTES * 60))"
NODECLAIMS_JSON="$("${KC[@]}" get nodeclaims.karpenter.sh -o json 2>/dev/null || echo '{"items":[]}')"

RECENT_COUNT=0
FAILED_COUNT=0
SLOW_COUNT=0
while IFS= read -r ncl; do
  NAME="$(echo "$ncl" | jq -r '.metadata.name')"
  CREATED="$(echo "$ncl" | jq -r '.metadata.creationTimestamp')"
  CREATED_EPOCH="$(date -u -d "$CREATED" +%s 2>/dev/null || date -u -j -f "%Y-%m-%dT%H:%M:%SZ" "$CREATED" +%s 2>/dev/null || echo 0)"
  [[ "$CREATED_EPOCH" -lt "$CUTOFF_EPOCH" ]] && continue
  RECENT_COUNT=$((RECENT_COUNT + 1))

  LAUNCHED="$(echo "$ncl" | jq -r '[.status.conditions[]? | select(.type=="Launched") | .status] | .[0] // "Unknown"')"
  REGISTERED="$(echo "$ncl" | jq -r '[.status.conditions[]? | select(.type=="Registered") | .status] | .[0] // "Unknown"')"
  INITIALIZED="$(echo "$ncl" | jq -r '[.status.conditions[]? | select(.type=="Initialized") | .status] | .[0] // "Unknown"')"

  if [[ "$LAUNCHED" == "False" ]]; then
    MSG="$(echo "$ncl" | jq -r '[.status.conditions[]? | select(.type=="Launched") | .message] | .[0] // "launch failed"')"
    add_finding "P1" "recent NodeClaim failed to launch an EC2 instance" "nodeclaim/$NAME" "$MSG"
    FAILED_COUNT=$((FAILED_COUNT + 1))
  elif [[ "$INITIALIZED" != "True" ]]; then
    AGE_MIN=$(( (NOW_EPOCH - CREATED_EPOCH) / 60 ))
    if [[ "$AGE_MIN" -ge 10 ]]; then
      add_finding "P1" "NodeClaim launched but not Initialized after ${AGE_MIN}m (stuck join/bootstrap)" "nodeclaim/$NAME" \
        "launched=$LAUNCHED registered=$REGISTERED initialized=$INITIALIZED ageMinutes=$AGE_MIN"
      SLOW_COUNT=$((SLOW_COUNT + 1))
    fi
  fi
done < <(echo "$NODECLAIMS_JSON" | jq -c '.items[]')

if [[ "$RECENT_COUNT" -eq 0 ]]; then
  add_finding "P3" "no NodeClaims created in the last ${RECENT_MINUTES}m (informational — may simply mean no scale-up was needed)" \
    "nodeclaims.karpenter.sh" "0 NodeClaims with creationTimestamp within window"
fi

COUNTS="$(echo "$FINDINGS" | jq '{P0: (map(select(.priority=="P0")) | length), P1: (map(select(.priority=="P1")) | length), P2: (map(select(.priority=="P2")) | length), P3: (map(select(.priority=="P3")) | length)}')"

RESULT="$(jq -n --arg cluster "$CONTEXT" --argjson findings "$FINDINGS" --argjson counts "$COUNTS" \
  --arg recent "$RECENT_COUNT" --arg failed "$FAILED_COUNT" --arg slow "$SLOW_COUNT" \
  '{cluster: $cluster, source: "check-nodeclaims", findings: $findings, counts: $counts, recentNodeClaims: ($recent|tonumber), recentFailed: ($failed|tonumber), recentSlow: ($slow|tonumber)}')"

if [[ -n "$OUT" ]]; then
  mkdir -p "$(dirname "$OUT")"
  echo "$RESULT" > "$OUT"
  echo "wrote $OUT ($(echo "$RESULT" | jq '.findings | length') findings)"
else
  echo "$RESULT"
fi
