#!/usr/bin/env bash
# Disk-level pre-filter: merges the eventbus_health.json and
# nats_jetstream_health.json findings for one EventBus into a single
# critical.json (P0/P1 only — this skill only ever emits those two
# priorities) plus a summary.txt, without requiring the caller to load the
# raw per-check files into context.
#
# Usage:
#   scripts/filter-critical.sh <eventbus_dir>
#
# <eventbus_dir> is expected to be
# /tmp/argo-events-health/<cluster>/<namespace>/<eventbus-name>/ and MAY
# contain any subset of: eventbus_health.json, nats_jetstream_health.json.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <eventbus_dir>" >&2
  exit 2
fi

DIR="$1"

if [[ ! -d "$DIR" ]]; then
  echo "Directory not found: $DIR" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

shopt -s nullglob
SOURCE_FILES=("$DIR"/eventbus_health.json "$DIR"/nats_jetstream_health.json)
EXISTING=()
for f in "${SOURCE_FILES[@]}"; do
  [[ -f "$f" ]] && EXISTING+=("$f")
done

if [[ ${#EXISTING[@]} -eq 0 ]]; then
  echo "No check output files found in $DIR (expected eventbus_health.json / nats_jetstream_health.json)" >&2
  exit 1
fi

CRITICAL_OUT="$DIR/critical.json"
SUMMARY_OUT="$DIR/summary.txt"

jq -s '
  {
    cluster: (.[0].cluster // "unknown"),
    namespace: (.[0].namespace // "unknown"),
    eventbus: (.[0].eventbus // "unknown"),
    critical: [ .[].findings[]? | select(.priority == "P0" or .priority == "P1") ],
    counts: {
      P0: ([.[].counts.P0? // 0] | add),
      P1: ([.[].counts.P1? // 0] | add)
    }
  }
' "${EXISTING[@]}" > "$CRITICAL_OUT"

P0="$(jq -r '.counts.P0' "$CRITICAL_OUT")"
P1="$(jq -r '.counts.P1' "$CRITICAL_OUT")"
CRIT_COUNT="$(jq -r '.critical | length' "$CRITICAL_OUT")"

{
  echo "cluster: $(jq -r '.cluster' "$CRITICAL_OUT")"
  echo "eventbus: $(jq -r '.eventbus' "$CRITICAL_OUT")"
  echo "P0 (bus down, loaded into context): $P0"
  echo "P1 (degraded, loaded into context): $P1"
  echo "critical findings written: $CRITICAL_OUT ($CRIT_COUNT entries)"
} | tee "$SUMMARY_OUT"
