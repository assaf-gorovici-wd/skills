#!/usr/bin/env bash
# Deterministic request-layer health check of a single AWS OpenSearch domain:
# CloudWatch 4xx/5xx/threadpool-rejection/latency metrics over the last hour,
# with the 4xx rate computed against OpenSearchRequests. Fixed thresholds -
# see SKILL.md for the table.
#
# Usage:
#   scripts/throttle-errors.sh --domain <name> --profile <aws-profile> \
#     --region <aws-region> --output <path/to/throttle_health.json>
set -euo pipefail

DOMAIN=""
PROFILE=""
REGION=""
OUTPUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --profile) PROFILE="${2:-}"; shift 2 ;;
    --region) REGION="${2:-}"; shift 2 ;;
    --output) OUTPUT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$DOMAIN" || -z "$PROFILE" || -z "$REGION" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --domain <name> --profile <aws-profile> --region <aws-region> --output <path/to/throttle_health.json>" >&2
  exit 2
fi

if ! command -v aws >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "aws CLI and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

write_error() {
  local err="$1"
  jq -n --arg domain "$DOMAIN" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg err "$err" \
    '{domain:$domain, sub_skill:"throttle_health", generated_at:$ts, findings:[{priority:"P1", object:$domain, kind:"OpenSearchDomain", reason:"sub-skill error - could not complete throttle/error-rate check", evidence:$err, remediation:"verify AWS credentials/profile and that the domain exists in this region, then re-run"}], counts:{P0:0,P1:1,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" --query Account --output text 2>&1)" || write_error "get-caller-identity failed: $ACCOUNT"

END_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
START_TIME="$(date -u -v-1H +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)"

METRIC_QUERIES=$(cat <<EOF
[
  {"Id":"req_4xx","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"4xx","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Sum"},"ReturnData":true},
  {"Id":"req_5xx","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"5xx","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Sum"},"ReturnData":true},
  {"Id":"requests","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"OpenSearchRequests","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Sum"},"ReturnData":true},
  {"Id":"write_rejected","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"ThreadpoolWriteQueue","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"search_rejected","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"ThreadpoolSearchQueue","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"search_latency","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"SearchLatency","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Average"},"ReturnData":true},
  {"Id":"indexing_latency","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"IndexingLatency","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Average"},"ReturnData":true},
  {"Id":"indexing_rate","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"IndexingRate","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Sum"},"ReturnData":true}
]
EOF
)

CW_RAW="$(aws cloudwatch get-metric-data --profile "$PROFILE" --region "$REGION" \
  --metric-data-queries "$METRIC_QUERIES" \
  --start-time "$START_TIME" --end-time "$END_TIME" --output json 2>&1)" || write_error "get-metric-data failed: $CW_RAW"

METRIC_VAL() {
  echo "$CW_RAW" | jq -r --arg id "$1" --arg stat "$2" '
    (.MetricDataResults[]? | select(.Id==$id) | .Values) as $v
    | if ($v|length)==0 then null
      elif $stat=="max" then ($v|max)
      elif $stat=="sum" then ($v|add)
      elif $stat=="min" then ($v|min)
      else (($v|add)/($v|length))
      end
  '
}

FOURXX_SUM="$(METRIC_VAL req_4xx sum)"
FIVEXX_SUM="$(METRIC_VAL req_5xx sum)"
REQUESTS_SUM="$(METRIC_VAL requests sum)"
WRITE_REJECTED_MAX="$(METRIC_VAL write_rejected max)"
SEARCH_REJECTED_MAX="$(METRIC_VAL search_rejected max)"
SEARCH_LATENCY_AVG="$(METRIC_VAL search_latency avg)"
INDEXING_LATENCY_AVG="$(METRIC_VAL indexing_latency avg)"
INDEXING_RATE_SUM="$(METRIC_VAL indexing_rate sum)"

FOURXX_PCT="null"
if [[ "${REQUESTS_SUM:-null}" != "null" ]] && [[ "${FOURXX_SUM:-null}" != "null" ]] && awk -v r="$REQUESTS_SUM" 'BEGIN{exit !(r>0)}'; then
  FOURXX_PCT=$(awk -v f="$FOURXX_SUM" -v r="$REQUESTS_SUM" 'BEGIN{printf "%.3f", (f/r)*100}')
fi

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  local priority="$1" reason="$2" evidence="$3" remediation="$4"
  local n
  n=$(jq -n --arg p "$priority" --arg d "$DOMAIN" --arg r "$reason" --arg e "$evidence" --arg m "$remediation" \
    '{priority:$p, object:$d, kind:"OpenSearchDomain", reason:$r, evidence:$e, remediation:$m}')
  jq --argjson n "$n" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

is_gt() { awk -v a="$1" -v b="$2" 'BEGIN{ if (a=="null") exit 1; exit !(a>b) }'; }

if is_gt "${FIVEXX_SUM:-0}" 0; then
  add_finding "P0" "server-side 5xx errors" "5xx sum=${FIVEXX_SUM} over last 1h" "check OpenSearch application logs and node health; escalate as active outage"
fi

if is_gt "${WRITE_REJECTED_MAX:-0}" 0 || is_gt "${SEARCH_REJECTED_MAX:-0}" 0; then
  add_finding "P0" "threadpool rejections" "ThreadpoolWriteQueue max=${WRITE_REJECTED_MAX:-0} ThreadpoolSearchQueue max=${SEARCH_REJECTED_MAX:-0} over last 1h" "identify hotspotted node via _cat/thread_pool; consider index rollover or client reconnect"
fi

if [[ "$FOURXX_PCT" != "null" ]]; then
  if is_gt "$FOURXX_PCT" 2; then
    add_finding "P0" "severe 4xx throttling" "4xx rate=${FOURXX_PCT}% (4xx sum=${FOURXX_SUM}, requests sum=${REQUESTS_SUM}) over last 1h" "rule out AWS-side capacity change via CloudTrail; check for IAM concurrent-identity throttle signature in app logs"
  elif is_gt "$FOURXX_PCT" 0.5; then
    add_finding "P1" "sustained 4xx above baseline (possible IAM concurrent-identity throttle)" "4xx rate=${FOURXX_PCT}% (baseline ~0.17%) over last 1h" "compare node count/dedicated-master config against sibling cells (es-health-config-drift); see triage-hierarchy.md IAM-throttle pattern"
  else
    add_finding "P2" "4xx within/near known baseline" "4xx rate=${FOURXX_PCT}% over last 1h" "informational only - matches known periodic-burst baseline unless trending upward"
  fi
fi

if is_gt "${SEARCH_LATENCY_AVG:-0}" 0.75; then
  add_finding "P1" "search latency degraded" "SearchLatency avg=${SEARCH_LATENCY_AVG}s over last 1h" "check slow query logs; consider query optimization or scaling"
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg domain "$DOMAIN" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    domain: $domain,
    sub_skill: "throttle_health",
    generated_at: $ts,
    findings: $findings,
    counts: {
      P0: ([$findings[] | select(.priority=="P0")] | length),
      P1: ([$findings[] | select(.priority=="P1")] | length),
      P2: ([$findings[] | select(.priority=="P2")] | length),
      P3: ([$findings[] | select(.priority=="P3")] | length)
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
