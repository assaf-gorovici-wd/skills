#!/usr/bin/env bash
# Deterministic health check of a single AWS OpenSearch domain: CloudWatch
# cluster-status/node/disk/CPU/JVM/snapshot metrics over the last hour, plus a
# best-effort live shard-headroom check via SigV4 (awscurl). All checks use
# fixed thresholds - see SKILL.md for the table.
#
# Usage:
#   scripts/cluster-state.sh --domain <name> --profile <aws-profile> \
#     --region <aws-region> --output <path/to/cluster_state.json>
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
  echo "Usage: $0 --domain <name> --profile <aws-profile> --region <aws-region> --output <path/to/cluster_state.json>" >&2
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
    '{domain:$domain, sub_skill:"cluster_state", generated_at:$ts, findings:[{priority:"P1", object:$domain, kind:"OpenSearchDomain", reason:"sub-skill error - could not complete cluster-state check", evidence:$err, remediation:"verify AWS credentials/profile and that the domain exists in this region, then re-run"}], counts:{P0:0,P1:1,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" --query Account --output text 2>&1)" || write_error "get-caller-identity failed: $ACCOUNT"

DOMAIN_DESC="$(aws opensearch describe-domain --domain-name "$DOMAIN" --profile "$PROFILE" --region "$REGION" --output json 2>&1)" || write_error "describe-domain failed: $DOMAIN_DESC"

DATA_COUNT="$(echo "$DOMAIN_DESC" | jq -r '.DomainStatus.ClusterConfig.InstanceCount // 0')"
MASTER_COUNT="$(echo "$DOMAIN_DESC" | jq -r 'if .DomainStatus.ClusterConfig.DedicatedMasterEnabled then (.DomainStatus.ClusterConfig.DedicatedMasterCount // 0) else 0 end')"
EXPECTED_NODES=$((DATA_COUNT + MASTER_COUNT))
PROCESSING="$(echo "$DOMAIN_DESC" | jq -r '.DomainStatus.Processing // false')"

END_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
START_TIME="$(date -u -v-1H +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%SZ)"

METRIC_QUERIES=$(cat <<EOF
[
  {"Id":"status_red","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"ClusterStatus.red","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"status_yellow","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"ClusterStatus.yellow","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"nodes","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"Nodes","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Minimum"},"ReturnData":true},
  {"Id":"free_storage","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"FreeStorageSpace","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Minimum"},"ReturnData":true},
  {"Id":"cpu","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"CPUUtilization","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Average"},"ReturnData":true},
  {"Id":"jvm","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"JVMMemoryPressure","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"master_jvm","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"MasterJVMMemoryPressure","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true},
  {"Id":"snapshot_failure","MetricStat":{"Metric":{"Namespace":"AWS/ES","MetricName":"AutomatedSnapshotFailure","Dimensions":[{"Name":"DomainName","Value":"$DOMAIN"},{"Name":"ClientId","Value":"$ACCOUNT"}]},"Period":300,"Stat":"Maximum"},"ReturnData":true}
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
      elif $stat=="min" then ($v|min)
      else (($v|add)/($v|length))
      end
  '
}

RED_MAX="$(METRIC_VAL status_red max)"
YELLOW_MAX="$(METRIC_VAL status_yellow max)"
YELLOW_MIN="$(METRIC_VAL status_yellow min)"
NODES_MIN="$(METRIC_VAL nodes min)"
FREE_STORAGE_MIN="$(METRIC_VAL free_storage min)"
CPU_AVG="$(METRIC_VAL cpu avg)"
JVM_MAX="$(METRIC_VAL jvm max)"
MASTER_JVM_MAX="$(METRIC_VAL master_jvm max)"
SNAPSHOT_FAIL_MAX="$(METRIC_VAL snapshot_failure max)"

# Best-effort SigV4 shard headroom.
SHARD_PCT="null"
ACTIVE_PRIMARIES="null"
MAX_SHARDS="null"
if command -v awscurl >/dev/null 2>&1; then
  ENDPOINT_HOST="$(echo "$DOMAIN_DESC" | jq -r '.DomainStatus.Endpoints.vpc // .DomainStatus.Endpoint // empty')"
  CUSTOM_HOST="$(echo "$DOMAIN_DESC" | jq -r '.DomainStatus.DomainEndpointOptions.CustomEndpoint // empty')"
  HOST="${CUSTOM_HOST:-$ENDPOINT_HOST}"
  if [[ -n "$HOST" ]]; then
    HEALTH="$(awscurl --service es --region "$REGION" --profile "$PROFILE" "https://${HOST}/_cluster/health?pretty" 2>/dev/null || true)"
    SETTINGS="$(awscurl --service es --region "$REGION" --profile "$PROFILE" "https://${HOST}/_cluster/settings?include_defaults=true&filter_path=**.max_shards_per_node" 2>/dev/null || true)"
    ACTIVE_PRIMARIES="$(echo "$HEALTH" | jq -r '.active_primary_shards // "null"' 2>/dev/null || echo null)"
    MAX_SHARDS="$(echo "$SETTINGS" | jq -r '[.. | .max_shards_per_node? // empty] | first // "1000"' 2>/dev/null || echo 1000)"
    if [[ "$ACTIVE_PRIMARIES" != "null" && "$MAX_SHARDS" != "null" && "$MAX_SHARDS" != "0" ]]; then
      TOTAL_CAPACITY=$((EXPECTED_NODES * MAX_SHARDS))
      if [[ "$TOTAL_CAPACITY" -gt 0 ]]; then
        SHARD_PCT=$(awk -v a="$ACTIVE_PRIMARIES" -v c="$TOTAL_CAPACITY" 'BEGIN{printf "%.1f", (a/c)*100}')
      fi
    fi
  fi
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
is_lt() { awk -v a="$1" -v b="$2" 'BEGIN{ if (a=="null") exit 1; exit !(a<b) }'; }

if is_gt "${RED_MAX:-0}" 0; then
  add_finding "P0" "cluster status red" "ClusterStatus.red max=${RED_MAX} over last 1h" "check _cluster/health and _cat/shards for unassigned/failed primaries; see triage-hierarchy.md P0"
fi

if [[ "${NODES_MIN:-null}" != "null" ]] && [[ "$EXPECTED_NODES" -gt 0 ]] && is_lt "${NODES_MIN}" "$EXPECTED_NODES" && [[ "$PROCESSING" != "true" ]]; then
  add_finding "P0" "node count below expected" "Nodes min=${NODES_MIN} expected=${EXPECTED_NODES} (data=${DATA_COUNT} master=${MASTER_COUNT}), Processing=${PROCESSING}" "check for node failure or unfinished blue/green update via describe-domain-change-progress"
fi

if is_lt "${FREE_STORAGE_MIN:-999999999}" 5000; then
  add_finding "P0" "disk exhaustion imminent" "FreeStorageSpace min=${FREE_STORAGE_MIN} MB over last 1h" "increase volume_size in the cell terragrunt override or global/opensearch/<family>/cluster.yaml; apply immediately"
elif is_lt "${FREE_STORAGE_MIN:-999999999}" 20000; then
  add_finding "P1" "disk filling up" "FreeStorageSpace min=${FREE_STORAGE_MIN} MB over last 1h" "plan a volume_size increase in the cell terragrunt override or global/opensearch/<family>/cluster.yaml"
fi

if is_gt "${SNAPSHOT_FAIL_MAX:-0}" 0; then
  add_finding "P0" "automated snapshot failure" "AutomatedSnapshotFailure max=${SNAPSHOT_FAIL_MAX} over last 1h" "check IAM role/permissions for the snapshot repository and recent domain-access-policy changes"
fi

if is_gt "${YELLOW_MIN:-0}" 0; then
  add_finding "P1" "sustained yellow health" "ClusterStatus.yellow min=${YELLOW_MIN} max=${YELLOW_MAX} over last 1h (not self-healed within the check window)" "check _cat/shards for unassigned replicas; correlate with elastic-sync CronWorkflows; see triage-hierarchy.md shard-headroom pattern"
elif is_gt "${YELLOW_MAX:-0}" 0; then
  add_finding "P2" "transient yellow health (self-healed)" "ClusterStatus.yellow max=${YELLOW_MAX} but min=${YELLOW_MIN} within the last 1h" "informational only - no action needed if it does not recur"
fi

if is_gt "${MASTER_JVM_MAX:-0}" 80; then
  add_finding "P1" "master JVM memory pressure" "MasterJVMMemoryPressure max=${MASTER_JVM_MAX}% over last 1h" "consider scaling dedicated_master_type in global/opensearch/<family>/cluster.yaml if recurring"
fi
if is_gt "${JVM_MAX:-0}" 80; then
  add_finding "P1" "data node JVM memory pressure" "JVMMemoryPressure max=${JVM_MAX}% over last 1h" "consider scaling instance_type or adding data nodes if recurring"
fi

if is_gt "${CPU_AVG:-0}" 75; then
  add_finding "P1" "CPU utilization high" "CPUUtilization avg=${CPU_AVG}% over last 1h" "consider scaling instance_type or adding data nodes if sustained"
fi

if [[ "$SHARD_PCT" != "null" ]] && is_gt "$SHARD_PCT" 90; then
  add_finding "P1" "shard headroom approaching max_shards_per_node" "active_primary_shards=${ACTIVE_PRIMARIES} max_shards_per_node=${MAX_SHARDS} nodes=${EXPECTED_NODES} -> ${SHARD_PCT}% of capacity" "reduce shard count per index for bulk-sync workflows or raise max_shards_per_node; see triage-hierarchy.md shard-headroom pattern"
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg domain "$DOMAIN" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    domain: $domain,
    sub_skill: "cluster_state",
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
