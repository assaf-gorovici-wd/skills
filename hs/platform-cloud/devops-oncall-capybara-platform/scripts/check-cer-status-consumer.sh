#!/usr/bin/env bash
# CerStatusConsumerDown check — SQS consumer liveness for the CER (cell-event-router)
# status pipeline, on a cplane cluster.
#
# Metric (mined from the alert's Grafana "Query"/"Dashboard" button, same URL for both):
#   consumer_up{consumer_type="cer_status"} == 0 or absent(consumer_up{consumer_type="cer_status"})
# Fires after 10+ minutes down (alertgroup: cer-status-consumer-rules-10m.rules).
#
# Deployment facts (from k8s_resources/infra-references/cer-status-consumer/helm/values.yaml):
#   - namespace: cer-status-consumer, single replica, metrics on :8000/metrics
#   - reads/deletes from SQS queue "<environment>-cer-status-events"
#   - calls CAPYBARA_STATUS_URL=http://capybara-be.capybara-central.svc.cluster.local
#
# ASSUMPTION: pod exposes /metrics with a `consumer_up{consumer_type="cer_status"}` gauge,
# reachable via `kubectl exec curl` on the pod itself (not verified live).
#
# Usage:
#   scripts/check-cer-status-consumer.sh --context <ctx> --environment production --out <file.json> [--check-sqs]
#
# --check-sqs additionally runs `aws sqs get-queue-attributes` for queue depth/age
# (requires AWS CLI + credentials scoped to the cplane account; skipped by default
# since it needs an explicit --queue-url or account/region lookup you must supply).
set -euo pipefail

CONTEXT=""
ENVIRONMENT=""
OUT=""
NAMESPACE="cer-status-consumer"
CHECK_SQS="false"
QUEUE_URL=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --environment) ENVIRONMENT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --check-sqs) CHECK_SQS="true"; shift ;;
    --queue-url) QUEUE_URL="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <ctx> --environment <env> --out <file.json> [--check-sqs --queue-url <url>]" >&2
  exit 2
fi

for bin in kubectl jq; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

mkdir -p "$(dirname "$OUT")"

FINDINGS='[]'

# 1) Pod-level health: restarts, crashloop, pending.
POD_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -o json 2>/dev/null || echo '{"items":[]}')"
POD_COUNT="$(echo "$POD_JSON" | jq '.items | length')"

if [[ "$POD_COUNT" -eq 0 ]]; then
  FINDINGS="$(jq -n '[{
    priority: "P0",
    object: "cer-status-consumer",
    reason: "No cer-status-consumer pods found in namespace",
    evidence: "kubectl get pods returned zero items"
  }]')"
else
  FINDINGS="$(echo "$POD_JSON" | jq '
    [.items[]
     | select((.status.containerStatuses[]?.restartCount // 0) > 3
              or (.status.phase != "Running")
              or (.status.containerStatuses[]?.ready == false))
     | {
         priority: "P0",
         object: .metadata.name,
         reason: "cer-status-consumer pod not healthy (not Running, not Ready, or restarting repeatedly)",
         evidence: ("phase=" + .status.phase + " restarts=" + ((.status.containerStatuses[0].restartCount // 0) | tostring))
       }
    ]')"
fi

# 2) Metrics-level check: consumer_up gauge, if a healthy pod is available.
FIRST_POD="$(echo "$POD_JSON" | jq -r '.items[0].metadata.name // ""')"
if [[ -n "$FIRST_POD" ]]; then
  METRICS="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$FIRST_POD" -- curl -s -m 5 http://localhost:8000/metrics 2>/dev/null || true)"
  CONSUMER_UP_LINE="$(echo "$METRICS" | grep '^consumer_up{consumer_type="cer_status"}' || true)"
  if [[ -n "$CONSUMER_UP_LINE" ]]; then
    VALUE="$(echo "$CONSUMER_UP_LINE" | awk '{print $2}')"
    if [[ "$VALUE" == "0" ]]; then
      FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg pod "$FIRST_POD" '
        $existing + [{
          priority: "P0",
          object: $pod,
          reason: "consumer_up{consumer_type=\"cer_status\"} == 0 — matches CerStatusConsumerDown alert condition",
          evidence: "consumer_up=0 read directly from /metrics"
        }]')"
    fi
  elif [[ -n "$METRICS" ]]; then
    FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg pod "$FIRST_POD" '
      $existing + [{
        priority: "P1",
        object: $pod,
        reason: "consumer_up{consumer_type=\"cer_status\"} metric absent from /metrics — matches absent() branch of the alert PromQL",
        evidence: "grep for consumer_up{consumer_type=\"cer_status\"} returned nothing"
      }]')"
  fi
fi

# 3) Optional SQS backlog check (requires explicit queue URL; queue name pattern is
#    "<environment>-cer-status-events" per Helm values, account/region vary by env).
SQS_INFO='null'
if [[ "$CHECK_SQS" == "true" ]]; then
  if [[ -z "$QUEUE_URL" ]]; then
    echo "WARN: --check-sqs set but --queue-url not provided; skipping SQS depth check. Queue name pattern: ${ENVIRONMENT:-<env>}-cer-status-events" >&2
  elif command -v aws >/dev/null 2>&1; then
    SQS_INFO="$(aws sqs get-queue-attributes --queue-url "$QUEUE_URL" \
      --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible \
      --output json 2>/dev/null || echo 'null')"
  else
    echo "WARN: aws CLI not found; skipping SQS depth check" >&2
  fi
fi

jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" --argjson sqs "$SQS_INFO" '
  {
    check: "cer-status-consumer",
    cluster: $cluster,
    namespace: $ns,
    sqs: $sqs,
    findings: $findings,
    counts: {
      P0: ([$findings[] | select(.priority == "P0")] | length),
      P1: ([$findings[] | select(.priority == "P1")] | length),
      P2: 0,
      P3: 0
    }
  }' > "$OUT"

cat "$OUT"
