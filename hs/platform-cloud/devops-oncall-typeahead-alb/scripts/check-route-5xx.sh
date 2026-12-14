#!/usr/bin/env bash
# Check typeahead-service 5xx error rate at two layers:
#   1. ALB layer (deterministic, via CloudWatch): HTTPCode_Target_5XX_Count /
#      RequestCount for the typeahead target group — mirrors the
#      ALB5xxErrorsHighCriticalPercentage rule (> 2%, gitops values.yaml).
#   2. App/route layer (OTEL, per-route): Service5xxErrorRatePerRouteHigh has
#      no AWS-API equivalent — its metric (http_server_request_duration_seconds_count)
#      only lives in VictoriaMetrics/Groundcover. This script does NOT query it
#      live (no assumed live MCP/query access); instead it builds the exact
#      PromQL + Grafana Explore URL the alert itself uses, and greps recent
#      pod logs for 5xx status codes on the affected route as a cheap,
#      deterministic proxy signal.
#
# Usage:
#   check-route-5xx.sh --region <region> --account-id <id> --cell <cell> \
#     --target-group-arn <arn> --output-dir <dir> [--context <kube-context>] \
#     [--namespace typeahead-service] [--http-route /v2/query/skills] [--profile <name>]
#
# Writes <output-dir>/route-5xx.json. Read-only.
set -euo pipefail
export AWS_PAGER=""
export AWS_CLI_AUTO_PROMPT=off

REGION=""
ACCOUNT_ID=""
CELL="unknown"
TG_ARN=""
OUTPUT_DIR=""
CONTEXT=""
NAMESPACE="typeahead-service"
HTTP_ROUTE=""
PROFILE=""

usage() {
  cat <<EOF
Usage: $(basename "$0") --region <region> --account-id <id> --cell <cell> --target-group-arn <arn> --output-dir <dir> [options]

Optional:
  --context      kubectl context, enables log-grep proxy signal for --http-route
  --namespace    k8s namespace (default: typeahead-service)
  --http-route   route path to focus on, e.g. /v2/query/skills
  --profile      AWS CLI profile override (default: auto from account-id)
EOF
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region) REGION="$2"; shift 2 ;;
    --account-id) ACCOUNT_ID="$2"; shift 2 ;;
    --cell) CELL="$2"; shift 2 ;;
    --target-group-arn) TG_ARN="$2"; shift 2 ;;
    --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
    --context) CONTEXT="$2"; shift 2 ;;
    --namespace) NAMESPACE="$2"; shift 2 ;;
    --http-route) HTTP_ROUTE="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -z "$REGION" || -z "$ACCOUNT_ID" || -z "$TG_ARN" || -z "$OUTPUT_DIR" ]] && usage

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
OUT="$OUTPUT_DIR/route-5xx.json"

# TargetGroup ARN suffix (e.g. "targetgroup/typeahead-0001/abcdef1234") is the
# CloudWatch dimension value ELB expects, not the full ARN.
TG_DIMENSION="$(echo "$TG_ARN" | sed -E 's#^arn:aws:elasticloadbalancing:[^:]+:[^:]+:##')"
LB_ARN_TAIL="$(echo "$TG_DIMENSION" | cut -d'/' -f1-3 2>/dev/null || true)"

get_past_time() {
  local minutes_ago=$1
  if [[ "$(uname)" == "Darwin" ]]; then
    date -u -v-"${minutes_ago}"M +"%Y-%m-%dT%H:%M:%SZ"
  else
    date -u -d "${minutes_ago} minutes ago" +"%Y-%m-%dT%H:%M:%SZ"
  fi
}
NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
START_10M="$(get_past_time 10)"

ALB_5XX="N/A"
ALB_REQS="N/A"
ALB_5XX_PCT="N/A"
ALB_VERDICT="unknown"

if aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" >/dev/null 2>&1; then
  SUM_5XX_JSON="$(aws cloudwatch get-metric-statistics \
    --profile "$PROFILE" --region "$REGION" \
    --namespace "AWS/ApplicationELB" \
    --metric-name "HTTPCode_Target_5XX_Count" \
    --dimensions "Name=TargetGroup,Value=$TG_DIMENSION" \
    --start-time "$START_10M" --end-time "$NOW" --period 600 --statistics Sum \
    --output json 2>/dev/null || echo '{"Datapoints":[]}')"
  SUM_REQ_JSON="$(aws cloudwatch get-metric-statistics \
    --profile "$PROFILE" --region "$REGION" \
    --namespace "AWS/ApplicationELB" \
    --metric-name "RequestCountPerTarget" \
    --dimensions "Name=TargetGroup,Value=$TG_DIMENSION" \
    --start-time "$START_10M" --end-time "$NOW" --period 600 --statistics Sum \
    --output json 2>/dev/null || echo '{"Datapoints":[]}')"

  ALB_5XX="$(echo "$SUM_5XX_JSON" | jq -r '[.Datapoints[].Sum] | add // 0')"
  ALB_REQS="$(echo "$SUM_REQ_JSON" | jq -r '[.Datapoints[].Sum] | add // 0')"
  if [[ "$ALB_REQS" != "0" ]]; then
    ALB_5XX_PCT="$(echo "$ALB_5XX $ALB_REQS" | awk '{ if ($2 > 0) printf "%.2f", ($1/$2)*100; else print "0.00" }')"
  else
    ALB_5XX_PCT="0.00"
  fi
  ALB_VERDICT="ok"
  (( $(echo "$ALB_5XX_PCT > 2" | bc -l 2>/dev/null || echo 0) )) && ALB_VERDICT="critical"
else
  echo "WARNING: AWS auth failed for profile '$PROFILE' — skipping CloudWatch ALB 5xx check." >&2
fi

# Build the exact PromQL + Grafana Explore link used by Service5xxErrorRatePerRouteHigh,
# scoped to a route if provided (matches gitops/typeahead-service/helm/values.yaml
# typeahead-service-otel-rules.rules.Service5xxErrorRatePerRouteHigh.expr).
ROUTE_FILTER=""
[[ -n "$HTTP_ROUTE" ]] && ROUTE_FILTER=", http_route=\"$HTTP_ROUTE\""
OTEL_PROMQL="sum by (http_route) (rate(http_server_request_duration_seconds_count{namespace=\"typeahead-service\", http_response_status_code=~\"5..\"$ROUTE_FILTER}[5m])) / clamp_min(sum by (http_route) (rate(http_server_request_duration_seconds_count{namespace=\"typeahead-service\"$ROUTE_FILTER}[5m])), 1e-9) > 0.02"

LOG_GREP_RESULT="not run (no --context provided)"
if [[ -n "$CONTEXT" ]] && command -v kubectl >/dev/null 2>&1; then
  if kubectl config use-context "$CONTEXT" >/dev/null 2>&1; then
    ROUTE_GREP="${HTTP_ROUTE:-}"
    RECENT_5XX="$(kubectl --context "$CONTEXT" logs -n "$NAMESPACE" -l app.kubernetes.io/name=typeahead --tail=2000 --since=15m 2>/dev/null \
      | grep -E '"status":?\s*"?5[0-9]{2}' || true)"
    if [[ -n "$ROUTE_GREP" ]]; then
      RECENT_5XX="$(echo "$RECENT_5XX" | grep -F "$ROUTE_GREP" || true)"
    fi
    LOG_GREP_COUNT="$(echo "$RECENT_5XX" | grep -c . || true)"
    LOG_GREP_RESULT="${LOG_GREP_COUNT:-0} matching 5xx log line(s) in last 15m"
  else
    LOG_GREP_RESULT="kubectl context switch failed: $CONTEXT"
  fi
fi

jq -n \
  --arg cell "$CELL" \
  --arg tgArn "$TG_ARN" \
  --arg lbArnTail "$LB_ARN_TAIL" \
  --arg alb5xx "$ALB_5XX" \
  --arg albReqs "$ALB_REQS" \
  --arg alb5xxPct "$ALB_5XX_PCT" \
  --arg albVerdict "$ALB_VERDICT" \
  --arg httpRoute "${HTTP_ROUTE:-}" \
  --arg otelPromql "$OTEL_PROMQL" \
  --arg logGrepResult "$LOG_GREP_RESULT" \
  '{
    cell: $cell,
    targetGroupArn: $tgArn,
    loadBalancerArnTail: $lbArnTail,
    albLayer: {
      last10mSum5xx: $alb5xx,
      last10mSumRequests: $albReqs,
      pct5xx: $alb5xxPct,
      verdict: $albVerdict,
      matchedAlert: (if $albVerdict == "critical" then "ALB5xxErrorsHighCriticalPercentage" else null end)
    },
    otelRouteLayer: {
      httpRoute: $httpRoute,
      promql: $otelPromql,
      note: "Not queried live — this is the Service5xxErrorRatePerRouteHigh alert PromQL for manual verification in Grafana/Groundcover (no live MCP query performed by this script).",
      logGrepProxySignal: $logGrepResult
    }
  }' > "$OUT"

echo "cell=$CELL alb_5xx_pct=$ALB_5XX_PCT verdict=$ALB_VERDICT -> $OUT"
