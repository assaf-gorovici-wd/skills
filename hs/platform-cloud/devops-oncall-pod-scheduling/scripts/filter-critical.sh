#!/usr/bin/env bash
# Disk-level pre-filter: extract only P0/P1 findings from pending_pods.json
# for a single cluster, without loading raw P2 detail (normal scheduling
# queueing / unexplained pods needing manual follow-up) into the caller's
# context. Writes critical.json + summary.txt next to the source file and
# prints the summary to stdout.
#
# Usage:
#   scripts/filter-critical.sh <cluster_dir>
#
# <cluster_dir> is expected to be /tmp/pod-scheduling-health/<cluster>/ and
# MUST contain pending_pods.json (written by check-pending-pods.sh).
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <cluster_dir>" >&2
  exit 2
fi

CLUSTER_DIR="$1"
SRC="$CLUSTER_DIR/pending_pods.json"

if [[ ! -f "$SRC" ]]; then
  echo "Not found: $SRC (expected output of check-pending-pods.sh)" >&2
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
    cluster: .cluster,
    context: .context,
    critical: [ .findings[] | select(.priority == "P0" or .priority == "P1") ],
    counts: .counts
  }
' "$SRC" > "$CRITICAL_OUT"

P0="$(jq -r '.counts.P0' "$CRITICAL_OUT")"
P1="$(jq -r '.counts.P1' "$CRITICAL_OUT")"
P2="$(jq -r '.counts.P2' "$CRITICAL_OUT")"
CRIT_COUNT="$(jq -r '.critical | length' "$CRITICAL_OUT")"

{
  echo "cluster: $(jq -r '.cluster' "$CRITICAL_OUT")"
  echo "P0 (cluster-wide capacity exhaustion, loaded into context): $P0"
  echo "P1 (concrete root cause identified, loaded into context): $P1"
  echo "P2 (transient/needs-manual-follow-up, suppressed - not loaded): $P2 items suppressed"
  echo "categories seen: $(jq -c '.counts.byCategory' "$CRITICAL_OUT")"
  echo "critical findings written: $CRITICAL_OUT ($CRIT_COUNT entries)"
} | tee "$SUMMARY_OUT"
