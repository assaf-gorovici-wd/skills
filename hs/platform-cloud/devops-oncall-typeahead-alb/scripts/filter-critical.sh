#!/usr/bin/env bash
# Disk-level pre-filter: extract only warning/critical findings from
# target-health.json, pod-correlation.json, and route-5xx.json for a single
# cell, without loading the full (mostly "ok") per-target detail into the
# caller's context. Writes critical.json + summary.txt next to the source
# files and prints the summary to stdout.
#
# Usage:
#   filter-critical.sh <cell_dir>
#
# <cell_dir> is expected to be /tmp/typeahead-alb-health/<cluster>/ and MAY
# contain any subset of: target-health.json, pod-correlation.json,
# route-5xx.json. Missing files are skipped (not an error).
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <cell_dir>" >&2
  exit 2
fi

CELL_DIR="$1"

if [[ ! -d "$CELL_DIR" ]]; then
  echo "Directory not found: $CELL_DIR" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

TARGET_HEALTH="$CELL_DIR/target-health.json"
POD_CORRELATION="$CELL_DIR/pod-correlation.json"
ROUTE_5XX="$CELL_DIR/route-5xx.json"
CRITICAL_OUT="$CELL_DIR/critical.json"
SUMMARY_OUT="$CELL_DIR/summary.txt"

TH_CRIT=0; TH_WARN=0; TH_OK=0
UNHEALTHY_TG='[]'
if [[ -f "$TARGET_HEALTH" ]]; then
  TH_CRIT="$(jq -r '.counts.critical // 0' "$TARGET_HEALTH")"
  TH_WARN="$(jq -r '.counts.warning // 0' "$TARGET_HEALTH")"
  TH_OK="$(jq -r '.counts.ok // 0' "$TARGET_HEALTH")"
  UNHEALTHY_TG="$(jq -c '[.findings[]? | select(.verdict != "ok")]' "$TARGET_HEALTH")"
fi

POD_FINDINGS='[]'
if [[ -f "$POD_CORRELATION" ]]; then
  POD_FINDINGS="$(jq -c '.findings // []' "$POD_CORRELATION")"
fi

ALB_5XX_VERDICT="unknown"
ROUTE_5XX_SUMMARY='{}'
if [[ -f "$ROUTE_5XX" ]]; then
  ALB_5XX_VERDICT="$(jq -r '.albLayer.verdict // "unknown"' "$ROUTE_5XX")"
  ROUTE_5XX_SUMMARY="$(jq -c '{cell, albLayer, otelRouteLayer}' "$ROUTE_5XX")"
fi

jq -n \
  --argjson unhealthyTargetGroups "$UNHEALTHY_TG" \
  --argjson podFindings "$POD_FINDINGS" \
  --argjson route5xx "$ROUTE_5XX_SUMMARY" \
  --arg albVerdict "$ALB_5XX_VERDICT" \
  '{
    unhealthyTargetGroups: $unhealthyTargetGroups,
    podCorrelation: $podFindings,
    route5xx: $route5xx,
    albRouteVerdict: $albVerdict
  }' > "$CRITICAL_OUT"

{
  echo "cell_dir: $CELL_DIR"
  echo "target-health: critical=$TH_CRIT warning=$TH_WARN ok=$TH_OK (ok findings suppressed - not loaded)"
  echo "alb-layer 5xx verdict: $ALB_5XX_VERDICT"
  echo "critical findings written: $CRITICAL_OUT"
} | tee "$SUMMARY_OUT"
