#!/usr/bin/env bash
# Check on-disk usage of vmagent's persistent-queue directory directly via
# `kubectl exec ... df` / `du`. Per gitops/k8s_resources repo audit (2026-08),
# vmagent has NO dedicated PVC or emptyDir volume for its queue — the queue
# lives on the container's writable root filesystem at
# /tmp/vmagent-remotewrite-data/persistent-queue/ (confirmed by the `path`
# label on real PersistentQueueRunsOutOfSpaceIn4Hours alerts). This means
# "running out of space" is really the pod's ephemeral-storage / node-disk
# limit, not a PVC you can resize — see references/vmagent-queue-alerts.md.
#
# Usage:
#   scripts/check-disk-usage.sh <pod_name> <output_dir> [namespace] [queue_path]
#
# queue_path defaults to /tmp/vmagent-remotewrite-data/persistent-queue
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <pod_name> <output_dir> [namespace] [queue_path]" >&2
  exit 2
fi

POD="$1"
OUT_DIR="$2"
NS="${3:-victoria-metrics}"
QUEUE_PATH="${4:-/tmp/vmagent-remotewrite-data/persistent-queue}"

mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/disk_usage.json"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi

CTX="$(kubectl config current-context 2>/dev/null || echo unknown)"

DF_OUT="$(kubectl exec -n "$NS" "$POD" -c vmagent -- df -Pk "$QUEUE_PATH" 2>/dev/null || echo "")"
DU_OUT="$(kubectl exec -n "$NS" "$POD" -c vmagent -- du -sk "$QUEUE_PATH" 2>/dev/null || echo "")"
# Per-remote-write-URL subdirectory breakdown, if present (queue dir is split
# by destination index, e.g. .../persistent-queue/2_<hash>/ as seen in alerts).
DU_SUBDIRS="$(kubectl exec -n "$NS" "$POD" -c vmagent -- du -sk "$QUEUE_PATH"/*/ 2>/dev/null || echo "")"

if [[ -z "$DF_OUT" && -z "$DU_OUT" ]]; then
  echo "ERROR: could not exec into pod $POD (namespace $NS, context $CTX) to inspect $QUEUE_PATH" >&2
  jq -n --arg ctx "$CTX" --arg ns "$NS" --arg pod "$POD" --arg path "$QUEUE_PATH" \
    '{context:$ctx, namespace:$ns, pod:$pod, queue_path:$path, error:"exec failed or path not found"}' > "$OUT_FILE"
  exit 1
fi

# df -Pk header: Filesystem 1024-blocks Used Available Capacity Mounted-on
DF_LINE="$(echo "$DF_OUT" | tail -n1)"
FS="$(echo "$DF_LINE" | awk '{print $1}')"
TOTAL_KB="$(echo "$DF_LINE" | awk '{print $2}')"
USED_KB="$(echo "$DF_LINE" | awk '{print $3}')"
AVAIL_KB="$(echo "$DF_LINE" | awk '{print $4}')"
CAPACITY_PCT="$(echo "$DF_LINE" | awk '{print $5}')"

QUEUE_DIR_KB="$(echo "$DU_OUT" | awk '{print $1}')"

SUBDIRS_JSON="[]"
if [[ -n "$DU_SUBDIRS" ]]; then
  SUBDIRS_JSON="$(echo "$DU_SUBDIRS" | jq -R -s '
    split("\n") | map(select(length > 0)) | map(
      capture("^(?<kb>[0-9]+)\\s+(?<path>.+)$") | {path, kb: (.kb | tonumber)}
    )
  ')"
fi

jq -n \
  --arg ctx "$CTX" --arg ns "$NS" --arg pod "$POD" --arg path "$QUEUE_PATH" \
  --arg fs "${FS:-unknown}" \
  --argjson total_kb "${TOTAL_KB:-0}" --argjson used_kb "${USED_KB:-0}" \
  --argjson avail_kb "${AVAIL_KB:-0}" --arg capacity_pct "${CAPACITY_PCT:-unknown}" \
  --argjson queue_dir_kb "${QUEUE_DIR_KB:-0}" \
  --argjson subdirs "$SUBDIRS_JSON" \
  '{
    context: $ctx, namespace: $ns, pod: $pod, queue_path: $path,
    filesystem: {name: $fs, total_kb: $total_kb, used_kb: $used_kb, avail_kb: $avail_kb, capacity: $capacity_pct},
    queue_dir_total_kb: $queue_dir_kb,
    per_remote_write_url_kb: $subdirs,
    note: "vmagent has no dedicated PVC in this repo (confirmed 2026-08 audit) -- filesystem is the pod ephemeral-storage / node root disk, shared with other pods on that node."
  }' > "$OUT_FILE"

echo "context: $CTX"
echo "pod: $POD (namespace $NS)"
echo "queue path: $QUEUE_PATH"
echo "filesystem capacity used: ${CAPACITY_PCT:-unknown}"
echo "queue dir size (KB): ${QUEUE_DIR_KB:-0}"
echo "written: $OUT_FILE"
