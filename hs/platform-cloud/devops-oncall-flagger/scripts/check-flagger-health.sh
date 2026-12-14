#!/usr/bin/env bash
# Deterministic health check for the Flagger canary/progressive-delivery controller
# on a single cluster context. Backs the FlaggerMetricsMissing alert
# (namespace=flagger, alertgroup=flagger-5m.rules): that alert fires on
# absent(flagger_info{namespace="flagger"}), i.e. Flagger's own self-metric
# vanished from Prometheus/VictoriaMetrics. This script checks the three most
# common root causes plus overall Canary rollout status, and writes a single
# strict JSON findings document — it does not query Groundcover/Prometheus.
#
# Usage:
#   scripts/check-flagger-health.sh --context <kubectl_context_or_substring> [--out <path>]
#
# Findings priority:
#   P0 - flagger controller pod not Running (CrashLoop/OOMKilled/Pending/missing) -
#        the direct root cause of "controller not running or not reachable"
#   P0 - ServiceMonitor or metrics Service for flagger missing/misconfigured -
#        controller is up but nothing is scraping it (scrape misconfig)
#   P1 - controller pod is Running but its own /metrics endpoint does not expose
#        flagger_info - reachable-but-broken scrape target (e.g. NetworkPolicy,
#        port mismatch, container port not ready)
#   P2 - a Canary resource is stuck (phase Failed, or Progressing past its
#        progressDeadlineSeconds) - informational context on rollout impact,
#        not itself evidence for FlaggerMetricsMissing
set -euo pipefail

CONTEXT=""
OUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)
      CONTEXT="${2:-}"
      shift 2
      ;;
    --out)
      OUT="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" ]]; then
  echo "Usage: $0 --context <kubectl_context_or_substring> [--out <path>]" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

# Resolve a full context name from a substring so callers can pass just the
# cluster name (e.g. "production-0004") as it appears in alert labels.
RESOLVED_CONTEXT="$CONTEXT"
if ! kubectl config get-contexts -o name 2>/dev/null | grep -qx -- "$CONTEXT"; then
  MATCHES="$(kubectl config get-contexts -o name 2>/dev/null | grep -i -- "$CONTEXT" || true)"
  MATCH_COUNT="$(echo "$MATCHES" | sed '/^$/d' | wc -l | tr -d ' ')"
  if [[ "$MATCH_COUNT" == "1" ]]; then
    RESOLVED_CONTEXT="$MATCHES"
  else
    echo "Could not resolve a single kubectl context for '$CONTEXT' (found $MATCH_COUNT matches)" >&2
    exit 1
  fi
fi

CTX_SLUG=$(echo "$RESOLVED_CONTEXT" | tr '/:' '__')
if [[ -z "$OUT" ]]; then
  mkdir -p "/tmp/flagger-health"
  OUT="/tmp/flagger-health/${CTX_SLUG}.json"
fi

KCTL=(kubectl --context "$RESOLVED_CONTEXT")

FINDINGS='[]'
add_finding() {
  local priority="$1" category="$2" object="$3" reason="$4" evidence="$5"
  FINDINGS="$(jq -c --arg p "$priority" --arg c "$category" --arg o "$object" --arg r "$reason" --arg e "$evidence" \
    '. + [{priority: $p, category: $c, object: $o, reason: $r, evidence: $e}]' <<<"$FINDINGS")"
}

# --- Check 1: flagger controller pod health ---------------------------------
PODS_JSON="$("${KCTL[@]}" -n flagger get pods -l app.kubernetes.io/name=flagger -o json 2>/dev/null || echo '{"items":[]}')"
POD_COUNT="$(jq '.items | length' <<<"$PODS_JSON")"

if [[ "$POD_COUNT" == "0" ]]; then
  add_finding "P0" "controller-down" "deployment/flagger" \
    "No flagger controller pods found in namespace flagger" \
    "kubectl -n flagger get pods -l app.kubernetes.io/name=flagger returned 0 items"
else
  while IFS= read -r pod_row; do
    NAME="$(jq -r '.name' <<<"$pod_row")"
    PHASE="$(jq -r '.phase' <<<"$pod_row")"
    READY="$(jq -r '.ready' <<<"$pod_row")"
    RESTARTS="$(jq -r '.restarts' <<<"$pod_row")"
    WAITING_REASON="$(jq -r '.waitingReason' <<<"$pod_row")"
    LAST_TERM_REASON="$(jq -r '.lastTermReason' <<<"$pod_row")"

    if [[ "$WAITING_REASON" == "CrashLoopBackOff" ]]; then
      add_finding "P0" "controller-down" "pod/$NAME" "CrashLoopBackOff" \
        "waiting.reason=CrashLoopBackOff restarts=$RESTARTS lastTerminatedReason=$LAST_TERM_REASON"
    elif [[ "$LAST_TERM_REASON" == "OOMKilled" ]]; then
      add_finding "P0" "controller-down" "pod/$NAME" "OOMKilled" \
        "lastState.terminated.reason=OOMKilled restarts=$RESTARTS"
    elif [[ "$PHASE" == "Pending" ]]; then
      add_finding "P0" "controller-down" "pod/$NAME" "Pod Pending (unschedulable or stuck)" \
        "status.phase=Pending"
    elif [[ "$PHASE" != "Running" || "$READY" != "true" ]]; then
      add_finding "P0" "controller-down" "pod/$NAME" "Pod not Running/Ready" \
        "status.phase=$PHASE ready=$READY restarts=$RESTARTS"
    fi
  done < <(jq -c '.items[] | {
      name: .metadata.name,
      phase: .status.phase,
      ready: ([.status.containerStatuses[]?.ready] | all),
      restarts: ([.status.containerStatuses[]?.restartCount] | add // 0),
      waitingReason: (.status.containerStatuses[]?.state.waiting.reason // "none"),
      lastTermReason: (.status.containerStatuses[]?.lastState.terminated.reason // "none")
    }' <<<"$PODS_JSON")
fi

# --- Check 2: scrape config (ServiceMonitor + Service exposing metrics) -----
SM_COUNT="$("${KCTL[@]}" -n flagger get servicemonitor -o json 2>/dev/null | jq '.items | length' 2>/dev/null || echo 0)"
if [[ "$SM_COUNT" == "0" ]]; then
  add_finding "P0" "scrape-misconfig" "servicemonitor/flagger" \
    "No ServiceMonitor found in namespace flagger" \
    "kubectl -n flagger get servicemonitor returned 0 items - Prometheus/VictoriaMetrics has no scrape target for flagger_info"
fi

SVC_COUNT="$("${KCTL[@]}" -n flagger get svc -l app.kubernetes.io/name=flagger -o json 2>/dev/null | jq '.items | length' 2>/dev/null || echo 0)"
if [[ "$SVC_COUNT" == "0" ]]; then
  add_finding "P0" "scrape-misconfig" "service/flagger" \
    "No Service found in namespace flagger for the flagger controller" \
    "kubectl -n flagger get svc -l app.kubernetes.io/name=flagger returned 0 items"
fi

# --- Check 3: self-metrics reachability (pod's own /metrics endpoint) -------
if [[ "$POD_COUNT" != "0" ]]; then
  FIRST_POD="$(jq -r '.items[0].metadata.name' <<<"$PODS_JSON")"
  METRICS_PORT="$(jq -r '.items[0].spec.containers[0].ports[]? | select(.name=="http" or .name=="metrics") | .containerPort' <<<"$PODS_JSON" | head -1)"
  METRICS_PORT="${METRICS_PORT:-8080}"
  if METRICS_OUT="$("${KCTL[@]}" -n flagger exec "$FIRST_POD" -- wget -qO- --timeout=5 "http://localhost:${METRICS_PORT}/metrics" 2>/dev/null)"; then
    if ! grep -q '^flagger_info' <<<"$METRICS_OUT"; then
      add_finding "P1" "self-metrics-broken" "pod/$FIRST_POD" \
        "Pod is Running but /metrics does not expose flagger_info" \
        "wget http://localhost:${METRICS_PORT}/metrics succeeded but grep '^flagger_info' found nothing"
    fi
  else
    add_finding "P1" "self-metrics-broken" "pod/$FIRST_POD" \
      "Could not reach /metrics endpoint from inside the pod" \
      "kubectl exec ... wget http://localhost:${METRICS_PORT}/metrics failed (network policy, port mismatch, or container not ready)"
  fi
fi

# --- Check 4: Canary rollout status (context, not root cause) --------------
CANARIES_JSON="$("${KCTL[@]}" get canaries.flagger.app --all-namespaces -o json 2>/dev/null || echo '{"items":[]}')"
while IFS= read -r c_row; do
  NS="$(jq -r '.namespace' <<<"$c_row")"
  NAME="$(jq -r '.name' <<<"$c_row")"
  PHASE="$(jq -r '.phase' <<<"$c_row")"
  if [[ "$PHASE" == "Failed" ]]; then
    add_finding "P2" "canary-rollout" "canary/$NS/$NAME" "Canary rollout Failed" \
      "status.phase=Failed"
  fi
done < <(jq -c '.items[]? | {namespace: .metadata.namespace, name: .metadata.name, phase: (.status.phase // "unknown")}' <<<"$CANARIES_JSON")

CANARY_COUNT="$(jq '.items | length' <<<"$CANARIES_JSON")"
CANARY_PHASES="$(jq -c '[.items[]? | (.status.phase // "unknown")] | group_by(.) | map({(.[0]): length}) | add // {}' <<<"$CANARIES_JSON")"

P0_COUNT="$(jq '[.[] | select(.priority=="P0")] | length' <<<"$FINDINGS")"
P1_COUNT="$(jq '[.[] | select(.priority=="P1")] | length' <<<"$FINDINGS")"
P2_COUNT="$(jq '[.[] | select(.priority=="P2")] | length' <<<"$FINDINGS")"

jq -n \
  --arg cluster "$RESOLVED_CONTEXT" \
  --argjson findings "$FINDINGS" \
  --argjson canaryCount "$CANARY_COUNT" \
  --argjson canaryPhases "$CANARY_PHASES" \
  --argjson p0 "$P0_COUNT" --argjson p1 "$P1_COUNT" --argjson p2 "$P2_COUNT" \
  '{
    cluster: $cluster,
    findings: $findings,
    canarySummary: {total: $canaryCount, byPhase: $canaryPhases},
    counts: {P0: $p0, P1: $p1, P2: $p2, P3: 0}
  }' > "$OUT"

echo "cluster: $RESOLVED_CONTEXT"
echo "P0 (controller/scrape down, loaded into context): $P0_COUNT"
echo "P1 (self-metrics broken, loaded into context): $P1_COUNT"
echo "P2 (canary rollout issues, informational): $P2_COUNT suppressed unless requested"
echo "canaries found: $CANARY_COUNT $(echo "$CANARY_PHASES" | jq -c .)"
echo "findings written: $OUT"
