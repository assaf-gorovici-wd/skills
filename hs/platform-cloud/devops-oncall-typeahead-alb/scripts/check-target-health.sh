#!/usr/bin/env bash
# Check AWS ALB target-group health for typeahead-service target groups and
# apply the same thresholds as the production alert rules
# (typeahead-service-rules.rules, gitops/typeahead-service/helm/values.yaml):
#   ALBUnhealthyHostsHigh:          unhealthy count > 1  -> warning
#   ALBUnhealthyHostsHighCritical:  unhealthy count > 2  -> critical
#
# This is the deterministic, ground-truth equivalent of the alert's PromQL
# (`max by(dimension_LoadBalancer)(aws_applicationelb_un_healthy_host_count_sum
# {dimension_TargetGroup=~".*typeahea.*"}) > 2`) but calls `aws elbv2
# describe-target-health` directly instead of going through the CloudWatch ->
# VictoriaMetrics pipeline, so it reflects live state with no metrics lag.
#
# Usage:
#   check-target-health.sh --region <region> --account-id <id> --cell <cell> [--profile <name>] --output-dir <dir>
#
# Writes <output-dir>/target-health.json (array of per-target-group findings,
# each with a `verdict` of ok|warning|critical) and prints a one-line summary.
# Read-only.
set -euo pipefail
export AWS_PAGER=""
export AWS_CLI_AUTO_PROMPT=off

REGION=""
ACCOUNT_ID=""
CELL="unknown"
PROFILE=""
OUTPUT_DIR=""

usage() {
  cat <<EOF
Usage: $(basename "$0") --region <region> --account-id <id> --cell <cell> --output-dir <dir> [--profile <name>]
EOF
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region) REGION="$2"; shift 2 ;;
    --account-id) ACCOUNT_ID="$2"; shift 2 ;;
    --cell) CELL="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -z "$REGION" || -z "$ACCOUNT_ID" || -z "$OUTPUT_DIR" ]] && usage

get_profile() {
  case "$1" in
    992382387429) echo "production" ;;
    273354670651) echo "preprod" ;;
    703671905811) echo "dev-dplane" ;;
    749425658711) echo "legacy" ;;
    *) echo "default" ;;
  esac
}
[[ -z "$PROFILE" ]] && PROFILE="$(get_profile "$ACCOUNT_ID")"

mkdir -p "$OUTPUT_DIR"
OUT="$OUTPUT_DIR/target-health.json"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" >/dev/null 2>&1; then
  echo "ERROR: AWS authentication failed for profile '$PROFILE'. Run: aws sso login --profile $PROFILE" >&2
  jq -n --arg cell "$CELL" --arg error "aws auth failed for profile $PROFILE" \
    '{cell: $cell, error: $error, findings: []}' > "$OUT"
  exit 1
fi

TG_TMP="$(mktemp)"
trap 'rm -f "$TG_TMP"' EXIT
bash "$SCRIPT_DIR/find-typeahead-target-groups.sh" --region "$REGION" --account-id "$ACCOUNT_ID" --profile "$PROFILE" --output "$TG_TMP"

TG_COUNT="$(jq 'length' "$TG_TMP")"
if [[ "$TG_COUNT" -eq 0 ]]; then
  echo "No typeahead target groups found in $REGION for account $ACCOUNT_ID." >&2
  jq -n --arg cell "$CELL" '{cell: $cell, findings: [], counts: {critical: 0, warning: 0, ok: 0}}' > "$OUT"
  exit 0
fi

FINDINGS="[]"
for i in $(seq 0 $((TG_COUNT - 1))); do
  TG_ARN="$(jq -r ".[$i].arn" "$TG_TMP")"
  TG_NAME="$(jq -r ".[$i].name" "$TG_TMP")"
  LB_ARN="$(jq -r ".[$i].loadBalancerArns[0] // \"\"" "$TG_TMP")"

  HEALTH_JSON="$(aws elbv2 describe-target-health \
    --profile "$PROFILE" --region "$REGION" \
    --target-group-arn "$TG_ARN" --output json 2>/dev/null || echo '{"TargetHealthDescriptions":[]}')"

  UNHEALTHY_COUNT="$(echo "$HEALTH_JSON" | jq '[.TargetHealthDescriptions[] | select(.TargetHealth.State != "healthy")] | length')"
  TOTAL_COUNT="$(echo "$HEALTH_JSON" | jq '.TargetHealthDescriptions | length')"
  UNHEALTHY_TARGETS="$(echo "$HEALTH_JSON" | jq -c '[.TargetHealthDescriptions[] | select(.TargetHealth.State != "healthy") | {id: .Target.Id, port: .Target.Port, state: .TargetHealth.State, reason: (.TargetHealth.Reason // "N/A"), description: (.TargetHealth.Description // "N/A")}]')"

  VERDICT="ok"
  if [[ "$UNHEALTHY_COUNT" -gt 2 ]]; then
    VERDICT="critical"
  elif [[ "$UNHEALTHY_COUNT" -gt 1 ]]; then
    VERDICT="warning"
  fi

  FINDING="$(jq -n \
    --arg cell "$CELL" \
    --arg tgName "$TG_NAME" \
    --arg tgArn "$TG_ARN" \
    --arg lbArn "$LB_ARN" \
    --argjson unhealthy "$UNHEALTHY_COUNT" \
    --argjson total "$TOTAL_COUNT" \
    --argjson unhealthyTargets "$UNHEALTHY_TARGETS" \
    --arg verdict "$VERDICT" \
    '{
      cell: $cell,
      targetGroupName: $tgName,
      targetGroupArn: $tgArn,
      loadBalancerArn: $lbArn,
      unhealthyCount: $unhealthy,
      totalCount: $total,
      unhealthyTargets: $unhealthyTargets,
      verdict: $verdict,
      matchedAlert: (if $verdict == "critical" then "ALBUnhealthyHostsHighCritical" elif $verdict == "warning" then "ALBUnhealthyHostsHigh" else null end)
    }')"

  FINDINGS="$(echo "$FINDINGS" | jq --argjson f "$FINDING" '. + [$f]')"
done

echo "$FINDINGS" | jq --arg cell "$CELL" '
  {
    cell: $cell,
    findings: .,
    counts: {
      critical: ([.[] | select(.verdict == "critical")] | length),
      warning: ([.[] | select(.verdict == "warning")] | length),
      ok: ([.[] | select(.verdict == "ok")] | length)
    }
  }
' > "$OUT"

CRIT="$(jq -r '.counts.critical' "$OUT")"
WARN="$(jq -r '.counts.warning' "$OUT")"
OK="$(jq -r '.counts.ok' "$OUT")"
echo "cell=$CELL target-groups=$TG_COUNT critical=$CRIT warning=$WARN ok=$OK -> $OUT"
