#!/usr/bin/env bash
# Curl vmagent's own /metrics endpoint (inside the pod, via `kubectl exec`) and
# extract the persistent-queue / remote-write backpressure metrics that back
# the PersistentQueueIsDroppingData and PersistentQueueRunsOutOfSpaceIn4Hours
# alerts. Writes deterministic JSON to disk; does not interpret the numbers.
#
# Usage:
#   scripts/check-queue-metrics.sh <pod_name> <output_dir> [namespace]
#
# namespace defaults to victoria-metrics. Requires the caller to already be on
# the correct kubectl context (see find-vmagent-pods.sh).
set -euo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <pod_name> <output_dir> [namespace]" >&2
  exit 2
fi

POD="$1"
OUT_DIR="$2"
NS="${3:-victoria-metrics}"

mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/queue_metrics.json"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

CTX="$(kubectl config current-context 2>/dev/null || echo unknown)"

# vmagent listens on 8429 by default (confirmed by the `instance` label on the
# real alerts, e.g. 10.x.x.x:8429). Metrics are plaintext Prometheus exposition
# format on /metrics.
RAW="$(kubectl exec -n "$NS" "$POD" -c vmagent -- wget -q -O- http://127.0.0.1:8429/metrics 2>/dev/null || \
       kubectl exec -n "$NS" "$POD" -c vmagent -- curl -sf http://127.0.0.1:8429/metrics 2>/dev/null || \
       echo "")"

if [[ -z "$RAW" ]]; then
  echo "ERROR: could not fetch /metrics from pod $POD (namespace $NS, context $CTX)" >&2
  jq -n --arg ctx "$CTX" --arg ns "$NS" --arg pod "$POD" \
    '{context:$ctx, namespace:$ns, pod:$pod, error:"metrics endpoint unreachable", metrics:[]}' > "$OUT_FILE"
  exit 1
fi

# Extract the four metric families this skill cares about. Each line looks like:
#   metric_name{label="value",...} 123.45
# We keep the full label set per series so the caller can group by url/path.
extract() {
  local metric="$1"
  echo "$RAW" | grep -E "^${metric}\{" || true
}

to_json_array() {
  # Converts "metric{labels} value" lines into a JSON array of {labels_raw, value}.
  local lines="$1"
  if [[ -z "$lines" ]]; then
    echo "[]"
    return
  fi
  echo "$lines" | jq -R -s '
    split("\n") | map(select(length > 0)) | map(
      capture("^(?<name>[a-zA-Z_:]+)\\{(?<labels>[^}]*)\\}\\s+(?<value>[0-9.eE+-]+)")
      | {name, labels, value: (.value | tonumber)}
    )
  '
}

DROPPED="$(to_json_array "$(extract vm_persistentqueue_bytes_dropped_total)")"
PENDING="$(to_json_array "$(extract vm_persistentqueue_bytes_pending)")"
FREE_DISK="$(to_json_array "$(extract vm_persistentqueue_free_disk_space_bytes)")"
RW_PENDING="$(to_json_array "$(extract vmagent_remotewrite_pending_data_bytes)")"

jq -n \
  --arg ctx "$CTX" --arg ns "$NS" --arg pod "$POD" \
  --argjson dropped "$DROPPED" \
  --argjson pending "$PENDING" \
  --argjson free_disk "$FREE_DISK" \
  --argjson rw_pending "$RW_PENDING" \
  '{
    context: $ctx,
    namespace: $ns,
    pod: $pod,
    vm_persistentqueue_bytes_dropped_total: $dropped,
    vm_persistentqueue_bytes_pending: $pending,
    vm_persistentqueue_free_disk_space_bytes: $free_disk,
    vmagent_remotewrite_pending_data_bytes: $rw_pending
  }' > "$OUT_FILE"

echo "context: $CTX"
echo "pod: $POD (namespace $NS)"
echo "dropped-bytes series: $(echo "$DROPPED" | jq 'length')"
echo "pending-bytes series: $(echo "$PENDING" | jq 'length')"
echo "free-disk series: $(echo "$FREE_DISK" | jq 'length')"
echo "written: $OUT_FILE"
