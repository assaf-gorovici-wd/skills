#!/usr/bin/env bash
# Disk-level pre-filter: extract only P0/P1 findings from a
# check-wiz-sensor-coverage.sh output file, without loading raw P2/P3 detail
# into the caller's context. Writes critical.json + summary.txt next to the
# source file and prints the summary to stdout.
#
# Usage:
#   scripts/filter-findings.sh <cluster_dir>
#
# <cluster_dir> is expected to be /tmp/wiz-sensor-health/<ctx_slug>/ and MUST
# contain findings.json (written by check-wiz-sensor-coverage.sh).
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <cluster_dir>" >&2
  exit 2
fi

CLUSTER_DIR="$1"
SRC="$CLUSTER_DIR/findings.json"

if [[ ! -f "$SRC" ]]; then
  echo "findings.json not found in $CLUSTER_DIR (expected output of check-wiz-sensor-coverage.sh)" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

CRITICAL_OUT="$CLUSTER_DIR/critical.json"
SUMMARY_OUT="$CLUSTER_DIR/summary.txt"

jq '
  {
    cluster: (.cluster // "unknown"),
    daemonset: .daemonset,
    critical: [ .findings[]? | select(.priority == "P0" or .priority == "P1") ],
    counts: (.counts // {P0:0,P1:0,P2:0,P3:0})
  }
' "$SRC" > "$CRITICAL_OUT"

P0="$(jq -r '.counts.P0' "$CRITICAL_OUT")"
P1="$(jq -r '.counts.P1' "$CRITICAL_OUT")"
P2="$(jq -r '.counts.P2' "$CRITICAL_OUT")"
P3="$(jq -r '.counts.P3' "$CRITICAL_OUT")"
CRIT_COUNT="$(jq -r '.critical | length' "$CRITICAL_OUT")"

{
  echo "cluster: $(jq -r '.cluster' "$CRITICAL_OUT")"
  echo "P0 (daemonset-level outage, loaded into context): $P0"
  echo "P1 (node coverage gap - no pod scheduled, loaded into context): $P1"
  echo "P2 (pod present but not Running - transient, suppressed): $P2 items suppressed"
  echo "P3 (informational, suppressed): $P3 items suppressed"
  echo "critical findings written: $CRITICAL_OUT ($CRIT_COUNT entries)"
} | tee "$SUMMARY_OUT"
