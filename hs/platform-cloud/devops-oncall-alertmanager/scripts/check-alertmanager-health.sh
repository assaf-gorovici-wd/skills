#!/usr/bin/env bash
# Deterministic, direct kubectl/curl health check for ONE cell's
# `vmalertmanager-victoria-metrics` HA cluster (namespace `victoria-metrics`).
#
# META-MONITORING NOTE: this script deliberately does NOT query Prometheus/
# VictoriaMetrics/Groundcover PromQL to check Alertmanager's own health --
# that would create a circular dependency (using the alerting pipeline to
# check the alerting pipeline). Instead it talks directly to each pod's own
# Alertmanager HTTP API (`/api/v2/status`) and Prometheus-format `/metrics`
# endpoint via `kubectl exec` + a container-local `wget`/`curl`, falling back
# to `kubectl port-forward` if neither exists in the container.
#
# ASSUMPTIONS (best-effort, not verified against a live cluster -- re-check
# and adjust if wrong; see references/alert-response-guide.md for how these
# map back to the three upstream `alertmanager.rules` alerts):
#   - Namespace: `victoria-metrics` (confirmed in gitops/k8s_resources).
#   - Pod naming: `vmalertmanager-victoria-metrics-<ordinal>` (confirmed from
#     mined alert payloads, e.g. AlertmanagerMembersInconsistent samples).
#   - Replica count: 2 per cell (confirmed in k8s_resources victoria-metrics
#     helm values, `alertmanager.spec.replicaCount: 2`).
#   - HTTP API port: 9093 (confirmed in k8s_resources helm values).
#   - The `alertmanager` container image ships BusyBox `wget` (VictoriaMetrics
#     operator's default `vmalertmanager` image does) -- the script tries
#     `wget -qO-` first, then `curl -s`, before falling back to port-forward.
#
# Usage:
#   scripts/check-alertmanager-health.sh --context <kubectl-context> --out <findings.json> [--namespace victoria-metrics]
#
# Writes a single JSON document to --out with per-pod and cluster-level
# findings, each carrying a `severity` (critical|warning|ok) and an
# `alert_analog` field naming which upstream alertmanager.rules alert the
# check mirrors. Never throws away partial results: kubectl/exec failures are
# captured as their own `critical` finding rather than aborting the script,
# so a partial run for one cell doesn't block the others.
set -uo pipefail

NAMESPACE="victoria-metrics"
CTX=""
OUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CTX="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CTX" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <kubectl-context> --out <findings.json> [--namespace victoria-metrics]" >&2
  exit 2
fi

for bin in kubectl jq; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "$bin not found in PATH" >&2
    exit 1
  fi
done

mkdir -p "$(dirname "$OUT")"

KCTL=(kubectl --context "$CTX" -n "$NAMESPACE")
FINDINGS=()
CLUSTER_LABEL="$(echo "$CTX" | sed -E 's#.*/##')"

add_finding() {
  # add_finding <severity> <alert_analog> <object> <reason> <evidence>
  FINDINGS+=("$(jq -nc \
    --arg severity "$1" \
    --arg alert_analog "$2" \
    --arg object "$3" \
    --arg reason "$4" \
    --arg evidence "$5" \
    '{severity: $severity, alert_analog: $alert_analog, object: $object, reason: $reason, evidence: $evidence}')")
}

# --- Step 1: pod inventory (analog to AlertmanagerClusterDown) ------------
PODS_JSON="$("${KCTL[@]}" get pods -o json 2>/tmp/am_pods_err.$$ || true)"
PODS_ERR="$(cat /tmp/am_pods_err.$$ 2>/dev/null || true)"
rm -f /tmp/am_pods_err.$$

if [[ -z "$PODS_JSON" ]]; then
  add_finding "critical" "AlertmanagerClusterDown" "cluster/$CLUSTER_LABEL" \
    "kubectl get pods failed (cluster unreachable or RBAC denied)" "$PODS_ERR"
  jq -n --arg cluster "$CLUSTER_LABEL" --arg context "$CTX" --argjson findings "$(printf '%s\n' "${FINDINGS[@]}" | jq -s '.')" \
    '{cluster: $cluster, context: $context, checked_at: (now | todate), findings: $findings}' > "$OUT"
  exit 0
fi

mapfile -t POD_NAMES < <(echo "$PODS_JSON" | jq -r '.items[] | select(.metadata.name | test("vmalertmanager-victoria-metrics-[0-9]+$")) | .metadata.name' | sort)

TOTAL_PODS="${#POD_NAMES[@]}"
if [[ "$TOTAL_PODS" -eq 0 ]]; then
  add_finding "critical" "AlertmanagerClusterDown" "statefulset/vmalertmanager-victoria-metrics" \
    "No vmalertmanager-victoria-metrics-* pods found in namespace $NAMESPACE" "pod count = 0"
  READY_PODS=0
else
  READY_PODS=0
  for pod in "${POD_NAMES[@]}"; do
    POD_INFO="$(echo "$PODS_JSON" | jq -c --arg p "$pod" '.items[] | select(.metadata.name == $p)')"
    PHASE="$(echo "$POD_INFO" | jq -r '.status.phase')"
    READY="$(echo "$POD_INFO" | jq -r '[.status.containerStatuses[]?.ready] | all')"
    RESTARTS="$(echo "$POD_INFO" | jq -r '[.status.containerStatuses[]?.restartCount] | add // 0')"
    if [[ "$PHASE" == "Running" && "$READY" == "true" ]]; then
      READY_PODS=$((READY_PODS + 1))
    else
      WAITING_REASON="$(echo "$POD_INFO" | jq -r '[.status.containerStatuses[]?.state.waiting.reason] | map(select(. != null)) | join(",")')"
      add_finding "critical" "AlertmanagerClusterDown" "pod/$pod" \
        "Pod not Running+Ready (phase=$PHASE, waiting=${WAITING_REASON:-none}, restarts=$RESTARTS)" "$POD_INFO"
    fi
  done
fi

# Same threshold semantics as the upstream rule: >=50% of replicas down.
if [[ "$TOTAL_PODS" -gt 0 ]]; then
  HALF_UP_CHECK=$(( READY_PODS * 2 ))
  if (( HALF_UP_CHECK < TOTAL_PODS )); then
    add_finding "critical" "AlertmanagerClusterDown" "statefulset/vmalertmanager-victoria-metrics" \
      "Only $READY_PODS/$TOTAL_PODS replicas Running+Ready (>=50% down)" "ready=$READY_PODS total=$TOTAL_PODS"
  fi
fi

# --- Step 2: per-pod gossip/cluster status (analog to AlertmanagerMembersInconsistent) ---
# and notification delivery + config reload (analog to AlertmanagerClusterFailedToSendAlerts).
EXPECTED_MEMBERS="$TOTAL_PODS"

fetch_from_pod() {
  # fetch_from_pod <pod> <path> -> prints response body to stdout, empty on failure
  local pod="$1" path="$2"
  local body=""
  body="$("${KCTL[@]}" exec "$pod" -c alertmanager -- wget -qO- "http://127.0.0.1:9093${path}" 2>/dev/null || true)"
  if [[ -z "$body" ]]; then
    body="$("${KCTL[@]}" exec "$pod" -c alertmanager -- curl -s "http://127.0.0.1:9093${path}" 2>/dev/null || true)"
  fi
  if [[ -z "$body" ]]; then
    # Fallback: short-lived port-forward if the container has neither wget nor curl.
    local local_port=$(( (RANDOM % 5000) + 20000 ))
    "${KCTL[@]}" port-forward "pod/$pod" "${local_port}:9093" >/tmp/am_pf_$$.log 2>&1 &
    local pf_pid=$!
    sleep 2
    body="$(curl -s "http://127.0.0.1:${local_port}${path}" 2>/dev/null || true)"
    kill "$pf_pid" >/dev/null 2>&1 || true
    wait "$pf_pid" 2>/dev/null || true
    rm -f /tmp/am_pf_$$.log
  fi
  echo "$body"
}

for pod in "${POD_NAMES[@]}"; do
  POD_INFO="$(echo "$PODS_JSON" | jq -c --arg p "$pod" '.items[] | select(.metadata.name == $p)')"
  READY="$(echo "$POD_INFO" | jq -r '[.status.containerStatuses[]?.ready] | all')"
  if [[ "$READY" != "true" ]]; then
    continue # already reported as ClusterDown finding above; skip API checks on a dead pod
  fi

  STATUS_JSON="$(fetch_from_pod "$pod" "/api/v2/status")"
  if [[ -z "$STATUS_JSON" ]]; then
    add_finding "warning" "AlertmanagerMembersInconsistent" "pod/$pod" \
      "Could not reach /api/v2/status on pod (exec+wget/curl and port-forward both failed)" ""
  else
    PEER_COUNT="$(echo "$STATUS_JSON" | jq -r '.cluster.peers | length' 2>/dev/null || echo "")"
    CLUSTER_STATUS="$(echo "$STATUS_JSON" | jq -r '.cluster.status // "unknown"' 2>/dev/null || echo "unknown")"
    if [[ -n "$PEER_COUNT" && "$PEER_COUNT" != "null" ]]; then
      # peers[] excludes self in some Alertmanager versions -- compare against
      # (expected - 1); treat either convention as "consistent" to avoid noise.
      SEEN_MEMBERS=$(( PEER_COUNT + 1 ))
      if [[ "$EXPECTED_MEMBERS" -gt 1 && "$SEEN_MEMBERS" -lt "$EXPECTED_MEMBERS" && $((PEER_COUNT)) -lt "$EXPECTED_MEMBERS" ]]; then
        add_finding "critical" "AlertmanagerMembersInconsistent" "pod/$pod" \
          "Pod sees fewer gossip members than expected (peers=$PEER_COUNT, expected_total=$EXPECTED_MEMBERS, cluster.status=$CLUSTER_STATUS)" "$STATUS_JSON"
      fi
    fi
    if [[ "$CLUSTER_STATUS" != "ready" && "$CLUSTER_STATUS" != "unknown" ]]; then
      add_finding "warning" "AlertmanagerMembersInconsistent" "pod/$pod" \
        "cluster.status=$CLUSTER_STATUS (not 'ready')" "$STATUS_JSON"
    fi
  fi

  METRICS="$(fetch_from_pod "$pod" "/metrics")"
  if [[ -z "$METRICS" ]]; then
    add_finding "warning" "AlertmanagerClusterFailedToSendAlerts" "pod/$pod" \
      "Could not reach /metrics on pod to check notification delivery" ""
    continue
  fi

  RELOAD_OK="$(echo "$METRICS" | awk '/^alertmanager_config_last_reload_successful /{print $2}')"
  if [[ -n "$RELOAD_OK" ]] && awk "BEGIN{exit !($RELOAD_OK == 0)}"; then
    add_finding "critical" "AlertmanagerClusterFailedToSendAlerts" "pod/$pod" \
      "alertmanager_config_last_reload_successful == 0 (last config reload failed)" "value=$RELOAD_OK"
  fi

  # Per-integration failure ratio, mirroring the mined PromQL's numerator/denominator
  # (rate(alertmanager_notifications_failed_total)/rate(alertmanager_notifications_total)).
  # Uses raw counters (no rate) since this is a point-in-time direct scrape, not a
  # range query -- good enough to flag an integration stuck at 100% failure.
  while read -r integration failed total; do
    [[ -z "$integration" ]] && continue
    if [[ "$total" -gt 0 ]] 2>/dev/null; then
      RATIO=$(awk -v f="$failed" -v t="$total" 'BEGIN{printf "%.4f", f/t}')
      if awk "BEGIN{exit !($RATIO > 0.5)}"; then
        add_finding "critical" "AlertmanagerClusterFailedToSendAlerts" "pod/$pod integration=$integration" \
          "Notification failure ratio ${RATIO} (>50%) to integration '$integration'" "failed=$failed total=$total"
      fi
    fi
  done < <(paste \
      <(echo "$METRICS" | grep '^alertmanager_notifications_total{' | sed -E 's/.*integration="([^"]*)".*\} ([0-9.e+]+)/\1 \2/') \
      <(echo "$METRICS" | grep '^alertmanager_notifications_failed_total{' | sed -E 's/.*integration="([^"]*)".*\} ([0-9.e+]+)/\1 \2/') \
    2>/dev/null | awk '{print $1, $4, $2}')
done

# --- Step 3: emit findings ---------------------------------------------
COUNTS_CRIT=0
COUNTS_WARN=0
for f in "${FINDINGS[@]:-}"; do
  [[ -z "$f" ]] && continue
  sev="$(echo "$f" | jq -r '.severity')"
  [[ "$sev" == "critical" ]] && COUNTS_CRIT=$((COUNTS_CRIT + 1))
  [[ "$sev" == "warning" ]] && COUNTS_WARN=$((COUNTS_WARN + 1))
done

FINDINGS_JSON="[]"
if [[ "${#FINDINGS[@]}" -gt 0 ]]; then
  FINDINGS_JSON="$(printf '%s\n' "${FINDINGS[@]}" | jq -s '.')"
fi

jq -n \
  --arg cluster "$CLUSTER_LABEL" \
  --arg context "$CTX" \
  --argjson total_pods "$TOTAL_PODS" \
  --argjson ready_pods "$READY_PODS" \
  --argjson counts_critical "$COUNTS_CRIT" \
  --argjson counts_warning "$COUNTS_WARN" \
  --argjson findings "$FINDINGS_JSON" \
  '{
    cluster: $cluster,
    context: $context,
    checked_at: (now | todate),
    total_pods: $total_pods,
    ready_pods: $ready_pods,
    counts: {critical: $counts_critical, warning: $counts_warning},
    findings: $findings
  }' > "$OUT"

echo "Wrote $OUT (critical=$COUNTS_CRIT warning=$COUNTS_WARN, ready_pods=$READY_PODS/$TOTAL_PODS)"
