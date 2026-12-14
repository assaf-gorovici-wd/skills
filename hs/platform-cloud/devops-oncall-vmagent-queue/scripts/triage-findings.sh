#!/usr/bin/env bash
# Disk-level triage: combine queue_metrics.json + disk_usage.json for one
# cluster/pod into a single verdict.json with deterministic priority labels,
# mirroring the two real alert types (PersistentQueueIsDroppingData,
# PersistentQueueRunsOutOfSpaceIn4Hours). Pure jq arithmetic -- no model
# inference -- so the router can safely read only this small file.
#
# Usage:
#   scripts/triage-findings.sh <output_dir>
#
# Expects <output_dir>/queue_metrics.json and <output_dir>/disk_usage.json to
# already exist (from check-queue-metrics.sh and check-disk-usage.sh). Missing
# files are tolerated and recorded as a finding, not a hard failure.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <output_dir>" >&2
  exit 2
fi

OUT_DIR="$1"
QM="$OUT_DIR/queue_metrics.json"
DU="$OUT_DIR/disk_usage.json"
VERDICT_OUT="$OUT_DIR/verdict.json"

if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

QM_JSON="{}"
DU_JSON="{}"
[[ -f "$QM" ]] && QM_JSON="$(cat "$QM")"
[[ -f "$DU" ]] && DU_JSON="$(cat "$DU")"

# Thresholds mirror the real production alert rules (see
# references/vmagent-queue-alerts.md):
#   P0 dropping_data: any vm_persistentqueue_bytes_dropped_total delta > 0
#   P1 space_projection: filesystem capacity >= 80% used (early warning proxy
#     for the real rule's <4h-to-exhaustion projection, which needs a rate
#     query over time -- see the PromQL in references/ for the exact rule).
jq -n --argjson qm "$QM_JSON" --argjson du "$DU_JSON" '
  def dropped_total:
    ([$qm.vm_persistentqueue_bytes_dropped_total // [] | .[].value] | add) // 0;
  def pending_total:
    ([$qm.vm_persistentqueue_bytes_pending // [] | .[].value] | add) // 0;
  def rw_pending_total:
    ([$qm.vmagent_remotewrite_pending_data_bytes // [] | .[].value] | add) // 0;
  def capacity_pct:
    ($du.filesystem.capacity // "0%") | rtrimstr("%") | tonumber;

  {
    context: ($qm.context // $du.context // "unknown"),
    pod: ($qm.pod // $du.pod // "unknown"),
    metrics_error: ($qm.error // null),
    disk_error: ($du.error // null),
    dropped_bytes_total: dropped_total,
    pending_bytes_total: pending_total,
    remote_write_pending_bytes_total: rw_pending_total,
    filesystem_capacity_pct: capacity_pct,
    queue_dir_total_kb: ($du.queue_dir_total_kb // 0),
    findings: (
      [
        (if dropped_total > 0 then {
          priority: "P0",
          alert_analog: "PersistentQueueIsDroppingData",
          reason: "vm_persistentqueue_bytes_dropped_total > 0 -- vmagent has already discarded buffered samples",
          evidence: {dropped_bytes_total: dropped_total}
        } else null end),
        (if (capacity_pct >= 80 and pending_total > 0) then {
          priority: "P1",
          alert_analog: "PersistentQueueRunsOutOfSpaceIn4Hours",
          reason: "persistent-queue filesystem >= 80% used while pending bytes are growing -- projected exhaustion risk",
          evidence: {filesystem_capacity_pct: capacity_pct, pending_bytes_total: pending_total}
        } else null end),
        (if ($qm.error // null) != null or ($du.error // null) != null then {
          priority: "P2",
          alert_analog: "collection-error",
          reason: "could not fully collect metrics or disk usage for this pod -- re-run manually before ruling out an issue",
          evidence: {metrics_error: ($qm.error // null), disk_error: ($du.error // null)}
        } else null end)
      ] | map(select(. != null))
    )
  }
' > "$VERDICT_OUT"

P0_COUNT="$(jq '[.findings[] | select(.priority=="P0")] | length' "$VERDICT_OUT")"
P1_COUNT="$(jq '[.findings[] | select(.priority=="P1")] | length' "$VERDICT_OUT")"
P2_COUNT="$(jq '[.findings[] | select(.priority=="P2")] | length' "$VERDICT_OUT")"

echo "pod: $(jq -r '.pod' "$VERDICT_OUT")"
echo "P0 (already dropping data): $P0_COUNT"
echo "P1 (space exhaustion risk): $P1_COUNT"
echo "P2 (collection error, needs re-check): $P2_COUNT"
echo "written: $VERDICT_OUT"
