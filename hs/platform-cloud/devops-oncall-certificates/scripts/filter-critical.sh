#!/usr/bin/env bash
# Disk-level pre-filter: extract only P0/P1 findings from the check-* script JSON
# outputs for a single cluster, without loading raw P2/P3 detail into the caller's
# context. Writes critical.json + summary.txt next to the source files and prints
# the summary to stdout.
#
# Usage:
#   scripts/filter-critical.sh <cluster_dir>
#
# <cluster_dir> is expected to be /tmp/certificates-health/<cluster>/ and MAY
# contain any subset of: cert_manager_health.json, certificate_resources.json,
# blackbox_ssl_expiry.json. Missing files are skipped (not an error).
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <cluster_dir>" >&2
  exit 2
fi

CLUSTER_DIR="$1"

if [[ ! -d "$CLUSTER_DIR" ]]; then
  echo "Directory not found: $CLUSTER_DIR" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

shopt -s nullglob
SOURCE_FILES=("$CLUSTER_DIR"/cert_manager_health.json "$CLUSTER_DIR"/certificate_resources.json "$CLUSTER_DIR"/blackbox_ssl_expiry.json)
EXISTING=()
for f in "${SOURCE_FILES[@]}"; do
  [[ -f "$f" ]] && EXISTING+=("$f")
done

if [[ ${#EXISTING[@]} -eq 0 ]]; then
  echo "No check-script output files found in $CLUSTER_DIR (expected cert_manager_health.json / certificate_resources.json / blackbox_ssl_expiry.json)" >&2
  exit 1
fi

CRITICAL_OUT="$CLUSTER_DIR/critical.json"
SUMMARY_OUT="$CLUSTER_DIR/summary.txt"

jq -s '
  {
    cluster: (.[0].cluster // "unknown"),
    critical: [ .[].findings[]? | select(.priority == "P0" or .priority == "P1") ],
    counts: {
      P0: ([.[].counts.P0? // 0] | add),
      P1: ([.[].counts.P1? // 0] | add),
      P2: ([.[].counts.P2? // 0] | add),
      P3: ([.[].counts.P3? // 0] | add)
    }
  }
' "${EXISTING[@]}" > "$CRITICAL_OUT"

P0="$(jq -r '.counts.P0' "$CRITICAL_OUT")"
P1="$(jq -r '.counts.P1' "$CRITICAL_OUT")"
P2="$(jq -r '.counts.P2' "$CRITICAL_OUT")"
P3="$(jq -r '.counts.P3' "$CRITICAL_OUT")"
CRIT_COUNT="$(jq -r '.critical | length' "$CRITICAL_OUT")"

{
  echo "cluster: $(jq -r '.cluster' "$CRITICAL_OUT")"
  echo "P0 (critical, loaded into context): $P0"
  echo "P1 (high, loaded into context): $P1"
  echo "P2 (medium, suppressed - not loaded): $P2 items suppressed"
  echo "P3 (low, suppressed - not loaded): $P3 items suppressed"
  echo "critical findings written: $CRITICAL_OUT ($CRIT_COUNT entries)"
} | tee "$SUMMARY_OUT"
