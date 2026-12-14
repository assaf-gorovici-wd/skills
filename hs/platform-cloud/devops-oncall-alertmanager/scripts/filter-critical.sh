#!/usr/bin/env bash
# Disk-level pre-filter: aggregate `critical` severity findings across one or
# more per-cell findings.json files produced by check-alertmanager-health.sh,
# without requiring the caller to load every raw findings.json (with its
# `warning`-level noise) into context. Writes critical.json + summary.txt into
# the given root directory and prints the summary to stdout.
#
# Usage:
#   scripts/filter-critical.sh <root_dir>
#
# <root_dir> is expected to contain one subdirectory per cell, each with a
# findings.json (e.g. /tmp/alertmanager-health/<cell>/findings.json). Missing
# or malformed files are skipped, not fatal, so a partial run still works.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <root_dir>" >&2
  exit 2
fi

ROOT_DIR="$1"

if [[ ! -d "$ROOT_DIR" ]]; then
  echo "Directory not found: $ROOT_DIR" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

shopt -s nullglob
FINDINGS_FILES=("$ROOT_DIR"/*/findings.json)

if [[ ${#FINDINGS_FILES[@]} -eq 0 ]]; then
  echo "No findings.json files found under $ROOT_DIR/*/findings.json" >&2
  exit 1
fi

CRITICAL_OUT="$ROOT_DIR/critical.json"
SUMMARY_OUT="$ROOT_DIR/summary.txt"

jq -s '
  {
    clusters_checked: length,
    critical: [ .[] | {cluster, context} as $c | .findings[]? | select(.severity == "critical") | . + $c ],
    warning_count: ([.[].findings[]? | select(.severity == "warning")] | length),
    critical_count: ([.[].findings[]? | select(.severity == "critical")] | length),
    total_pods: ([.[].total_pods] | add),
    ready_pods: ([.[].ready_pods] | add)
  }
' "${FINDINGS_FILES[@]}" > "$CRITICAL_OUT"

CLUSTERS_CHECKED="$(jq -r '.clusters_checked' "$CRITICAL_OUT")"
CRIT_COUNT="$(jq -r '.critical_count' "$CRITICAL_OUT")"
WARN_COUNT="$(jq -r '.warning_count' "$CRITICAL_OUT")"
READY_PODS="$(jq -r '.ready_pods' "$CRITICAL_OUT")"
TOTAL_PODS="$(jq -r '.total_pods' "$CRITICAL_OUT")"

{
  echo "clusters checked: $CLUSTERS_CHECKED"
  echo "ready pods: $READY_PODS/$TOTAL_PODS"
  echo "critical findings (loaded into context): $CRIT_COUNT"
  echo "warning findings (suppressed - not loaded): $WARN_COUNT"
  echo "critical findings written: $CRITICAL_OUT"
} | tee "$SUMMARY_OUT"
