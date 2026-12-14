#!/usr/bin/env bash
# OpenSearch Typeahead Diagnostic Script (parallel queries)
# Usage: os-diag.sh --domain <name> --region <region> --account-id <id> [--alert <name>] [--terragrunt-path <path>] [--profile <name>]
# This script is READ-ONLY — it makes no changes to AWS resources.
set -euo pipefail

# Prevent AWS CLI from opening pagers or prompts
export AWS_PAGER=""
export AWS_CLI_AUTO_PROMPT=off

# ============================================================
# Defaults
# ============================================================
DOMAIN=""
REGION=""
ACCOUNT_ID=""
ALERT_NAME="manual"
TERRAGRUNT_PATH="N/A"
PROFILE=""

# ============================================================
# Parse CLI arguments
# ============================================================
usage() {
  cat <<EOF
Usage: $(basename "$0") --domain <name> --region <region> --account-id <id> [options]

Required:
  --domain        OpenSearch domain name (e.g. production-0001-es-typeahead)
  --region        AWS region (e.g. us-east-1)
  --account-id    AWS account ID (e.g. 992382387429)

Optional:
  --alert         Alert name from PagerDuty (default: manual)
  --terragrunt-path  Path to terragrunt config (default: auto-detected)
  --profile       AWS CLI profile override (default: auto from account-id)
  -h, --help      Show this help
EOF
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain)       DOMAIN="$2"; shift 2 ;;
    --region)       REGION="$2"; shift 2 ;;
    --account-id)   ACCOUNT_ID="$2"; shift 2 ;;
    --alert)        ALERT_NAME="$2"; shift 2 ;;
    --terragrunt-path) TERRAGRUNT_PATH="$2"; shift 2 ;;
    --profile)      PROFILE="$2"; shift 2 ;;
    -h|--help)      usage ;;
    *) echo "Unknown option: $1"; usage ;;
  esac
done

if [[ -z "$DOMAIN" || -z "$REGION" || -z "$ACCOUNT_ID" ]]; then
  echo "ERROR: --domain, --region, and --account-id are required."
  echo ""
  usage
fi

# ============================================================
# Account ID → AWS profile mapping
# ============================================================
get_profile() {
  case "$1" in
    992382387429) echo "production" ;;
    273354670651) echo "preprod" ;;
    703671905811) echo "dev-dplane" ;;
    749425658711) echo "legacy" ;;
    *) echo "default" ;;
  esac
}

if [[ -z "$PROFILE" ]]; then
  PROFILE="$(get_profile "$ACCOUNT_ID")"
fi

# ============================================================
# Auto-detect terragrunt path from domain name
# ============================================================
if [[ "$TERRAGRUNT_PATH" == "N/A" ]]; then
  if [[ "$DOMAIN" =~ ^(production|preprod|dev)-([0-9]{4})-es-typeahead$ ]]; then
    env="${BASH_REMATCH[1]}"
    cell="${BASH_REMATCH[2]}"
    TERRAGRUNT_PATH="aws/${env}/dplane/${REGION}/cells/${cell}/apps/typeahead/opensearch/terragrunt.hcl"
  elif [[ "$DOMAIN" == "typeahead-os-production" ]]; then
    TERRAGRUNT_PATH="hiredscore/aws/us-east-1/opensearch/typeahead-service/production/terragrunt.hcl"
  elif [[ "$DOMAIN" == "typeahead-os-production_qa" ]]; then
    TERRAGRUNT_PATH="hiredscore/aws/us-east-1/opensearch/typeahead-service/production_qa/terragrunt.hcl"
  elif [[ "$DOMAIN" == "typeahead-os-production_de" ]]; then
    TERRAGRUNT_PATH="hiredscore/aws/eu-central-1/opensearch/typeahead-service/production_de/terragrunt.hcl"
  fi
fi

# ============================================================
# OS-aware date math (macOS vs Linux)
# ============================================================
get_past_time() {
  local hours_ago=$1
  if [[ "$(uname)" == "Darwin" ]]; then
    date -u -v-"${hours_ago}"H +"%Y-%m-%dT%H:%M:%SZ"
  else
    date -u -d "${hours_ago} hours ago" +"%Y-%m-%dT%H:%M:%SZ"
  fi
}

NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
START_1H="$(get_past_time 1)"
START_6H="$(get_past_time 6)"

# ============================================================
# AWS auth check
# ============================================================
check_aws_auth() {
  if ! aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" >/dev/null 2>&1; then
    echo "ERROR: AWS authentication failed for profile '$PROFILE'."
    echo "Run:  aws sso login --profile $PROFILE"
    exit 1
  fi
}

# ============================================================
# CloudWatch query helper
# Returns the average of all datapoints for a metric, or "N/A".
# Usage: query_metric <MetricName> <Stat> <StartTime> <PeriodSec>
# ============================================================
query_metric() {
  local metric_name="$1" stat="$2" start_time="$3" period="$4"
  aws cloudwatch get-metric-statistics \
    --profile "$PROFILE" \
    --region "$REGION" \
    --namespace "AWS/ES" \
    --metric-name "$metric_name" \
    --dimensions "Name=DomainName,Value=$DOMAIN" "Name=ClientId,Value=$ACCOUNT_ID" \
    --start-time "$start_time" \
    --end-time "$NOW" \
    --period "$period" \
    --statistics "$stat" \
    --output json 2>/dev/null \
  | jq -r "
      .Datapoints
      | sort_by(.Timestamp)
      | if length == 0 then \"N/A\"
        else (map(.${stat}) | add / length | . * 100 | round / 100 | tostring)
        end
    "
}

# ============================================================
# Collect all metrics in parallel using temp files
# ============================================================
collect_all_parallel() {
  local tmpdir
  tmpdir="$(mktemp -d)"
  trap "rm -rf '$tmpdir'" EXIT

  # Launch all queries as background jobs writing to temp files
  query_metric ClusterStatus.red    Maximum "$START_1H" 300 > "$tmpdir/red_1h"    &
  query_metric ClusterStatus.yellow Maximum "$START_1H" 300 > "$tmpdir/yellow_1h" &
  query_metric ClusterStatus.green  Maximum "$START_1H" 300 > "$tmpdir/green_1h"  &
  query_metric FreeStorageSpace     Minimum "$START_1H" 300 > "$tmpdir/storage_1h" &
  query_metric FreeStorageSpace     Minimum "$START_6H" 300 > "$tmpdir/storage_6h" &
  query_metric JVMMemoryPressure    Maximum "$START_1H" 300 > "$tmpdir/jvm_1h"     &
  query_metric CPUUtilization       Average "$START_1H" 300 > "$tmpdir/cpu_1h"     &
  query_metric CPUUtilization       Average "$START_6H" 300 > "$tmpdir/cpu_6h"     &
  query_metric SearchLatency        Average "$START_1H" 300 > "$tmpdir/latency_1h" &
  query_metric SearchLatency        Average "$START_6H" 300 > "$tmpdir/latency_6h" &
  query_metric SearchRate           Sum     "$START_1H" 300 > "$tmpdir/search_1h"  &
  query_metric IndexingRate         Sum     "$START_1H" 300 > "$tmpdir/index_1h"   &

  # Wait for all background jobs
  wait

  # Read results
  RED_1H="$(cat "$tmpdir/red_1h")"
  YELLOW_1H="$(cat "$tmpdir/yellow_1h")"
  GREEN_1H="$(cat "$tmpdir/green_1h")"
  STORAGE_1H="$(cat "$tmpdir/storage_1h")"
  STORAGE_6H="$(cat "$tmpdir/storage_6h")"
  JVM_1H="$(cat "$tmpdir/jvm_1h")"
  CPU_1H="$(cat "$tmpdir/cpu_1h")"
  CPU_6H="$(cat "$tmpdir/cpu_6h")"
  LATENCY_1H="$(cat "$tmpdir/latency_1h")"
  LATENCY_6H="$(cat "$tmpdir/latency_6h")"
  SEARCH_RATE_1H="$(cat "$tmpdir/search_1h")"
  INDEX_RATE_1H="$(cat "$tmpdir/index_1h")"
}

# ============================================================
# RCA verdict
# ============================================================
evaluate_verdict() {
  VERDICT="OK"
  VERDICT_DETAIL=""

  check_threshold() {
    local name="$1" value="$2" op="$3" threshold="$4" level="$5"
    [[ "$value" == "N/A" ]] && return
    local result
    result="$(echo "$value $op $threshold" | bc -l 2>/dev/null || echo 0)"
    if [[ "$result" == "1" ]]; then
      if [[ "$level" == "CRITICAL" ]] || { [[ "$level" == "WARNING" ]] && [[ "$VERDICT" != "CRITICAL" ]]; }; then
        VERDICT="$level"
      fi
      VERDICT_DETAIL="${VERDICT_DETAIL}${name} = ${value} (threshold ${op} ${threshold}) [$level]; "
    fi
  }

  check_threshold "ClusterStatus.red" "$RED_1H" ">" "50" "CRITICAL"
  check_threshold "ClusterStatus.red" "$RED_1H" ">" "10" "WARNING"
  check_threshold "ClusterStatus.yellow" "$YELLOW_1H" ">" "30" "WARNING"
  check_threshold "FreeStorageSpace" "$STORAGE_1H" "<" "5000" "CRITICAL"
  check_threshold "FreeStorageSpace" "$STORAGE_1H" "<" "20000" "WARNING"
  check_threshold "SearchLatency" "$LATENCY_1H" ">" "0.75" "CRITICAL"
  check_threshold "CPUUtilization" "$CPU_1H" ">" "95" "CRITICAL"
  check_threshold "CPUUtilization" "$CPU_1H" ">" "75" "WARNING"
  check_threshold "JVMMemoryPressure" "$JVM_1H" ">" "80" "WARNING"
  check_threshold "JVMMemoryPressure" "$JVM_1H" ">" "92" "CRITICAL"

  if [[ -z "$VERDICT_DETAIL" ]]; then
    VERDICT_DETAIL="All metrics within normal thresholds — likely a transient spike."
  fi
}

# ============================================================
# Output
# ============================================================
print_report() {
  local line="========================================"

  echo ""
  echo "$line"
  echo "  OpenSearch Diagnostic Report"
  echo "$line"
  printf "  %-14s %s\n" "Domain:" "$DOMAIN"
  printf "  %-14s %s\n" "Region:" "$REGION"
  printf "  %-14s %s\n" "Account:" "$ACCOUNT_ID"
  printf "  %-14s %s\n" "Profile:" "$PROFILE"
  printf "  %-14s %s\n" "Alert:" "$ALERT_NAME"
  printf "  %-14s %s\n" "Timestamp:" "$NOW"
  printf "  %-14s %s\n" "Terragrunt:" "$TERRAGRUNT_PATH"
  echo "$line"
  echo ""

  printf "  %-26s %-10s %-10s %-14s %s\n" "Metric" "1h" "6h" "Threshold" "Status"
  printf "  %-26s %-10s %-10s %-14s %s\n" "-------------------------" "--------" "--------" "------------" "--------"

  print_row() {
    local name="$1" val1h="$2" val6h="$3" thresh="$4"
    local status="OK"
    if [[ "$val1h" != "N/A" ]]; then
      case "$name" in
        *red*)         echo "$val1h > 50" | bc -l 2>/dev/null | grep -q '^1' && status="CRITICAL" ;;
        *yellow*)      echo "$val1h > 30" | bc -l 2>/dev/null | grep -q '^1' && status="WARNING" ;;
        *Storage*)     echo "$val1h < 5000" | bc -l 2>/dev/null | grep -q '^1' && status="CRITICAL" || \
                       { echo "$val1h < 20000" | bc -l 2>/dev/null | grep -q '^1' && status="WARNING"; } ;;
        *JVM*)         echo "$val1h > 92" | bc -l 2>/dev/null | grep -q '^1' && status="CRITICAL" || \
                       { echo "$val1h > 80" | bc -l 2>/dev/null | grep -q '^1' && status="WARNING"; } ;;
        *CPU*)         echo "$val1h > 95" | bc -l 2>/dev/null | grep -q '^1' && status="CRITICAL" || \
                       { echo "$val1h > 75" | bc -l 2>/dev/null | grep -q '^1' && status="WARNING"; } ;;
        *Latency*)     echo "$val1h > 0.75" | bc -l 2>/dev/null | grep -q '^1' && status="CRITICAL" ;;
        *)             status="INFO" ;;
      esac
    fi
    printf "  %-26s %-10s %-10s %-14s %s\n" "$name" "$val1h" "$val6h" "$thresh" "$status"
  }

  print_row "ClusterStatus.red"       "$RED_1H"          "-"             "> 50 / > 10"
  print_row "ClusterStatus.yellow"    "$YELLOW_1H"       "-"             "> 30"
  print_row "FreeStorageSpace (MB)"   "$STORAGE_1H"      "$STORAGE_6H"   "< 20000/5000"
  print_row "JVMMemoryPressure (%)"   "$JVM_1H"          "-"             "> 80 / > 92"
  print_row "CPUUtilization (%)"      "$CPU_1H"          "$CPU_6H"       "> 75 / > 95"
  print_row "SearchLatency (s)"       "$LATENCY_1H"      "$LATENCY_6H"   "> 0.75"
  print_row "SearchRate (count)"      "$SEARCH_RATE_1H"  "-"             "-"
  print_row "IndexingRate (count)"    "$INDEX_RATE_1H"   "-"             "-"

  echo ""
  echo "$line"
  echo "  VERDICT: $VERDICT"
  echo "  $VERDICT_DETAIL"
  echo "$line"
  echo ""
}

# ============================================================
# Main
# ============================================================
main() {
  echo "Checking AWS authentication..."
  check_aws_auth
  echo "Authenticated. Collecting metrics for $DOMAIN..."
  echo ""

  collect_all_parallel

  evaluate_verdict
  print_report
}

main
