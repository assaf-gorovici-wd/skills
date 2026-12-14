#!/usr/bin/env bash
# TenantMappingReaderDynamoDBThrottling + TenantMappingReaderHTTP5xxErrors check —
# producer-side health of the tenant-mapping-reader service itself, on a
# shared-network cluster (preprod-shared-network-us-east-1,
# preprod-shared-network-eu-central-1, production-shared-network-us-east-1,
# production-shared-network-eu-central-1, dev-shared-network-us-west-2).
#
# Alert PromQLs (mined from Grafana Query buttons):
#   Throttling: sum(increase(dynamodb_client_errors_count_total{error_type=~".*Throttling.*|.*ProvisionedThroughputExceededException.*"}[5m])) > 0
#   HTTP 5xx:   sum(increase(http_server_request_count_total{http_status_code=~"5.."}[5m])) > 10
#
# This is the PRODUCER side (the tenant-mapping-reader service's own DynamoDB client
# and HTTP server metrics) — NOT the WD Envoy proxy consumer side. For
# TENANT_NOT_FOUND / CACHE_LOAD_FAILED symptoms on Envoy, use the
# dynamodb-4-proxy-runbook skill instead (see references/alert-response-guide.md).
#
# ASSUMPTION: pod exposes /metrics on the same port as its HTTP API (per
# infra-references/tenant-mapping-reader/helm chart, port name/number not directly
# verified here — try common ports 8080 then 80). Health path /health/dynamodb
# is documented in dynamodb-4-proxy-runbook.
#
# Usage:
#   scripts/check-tenant-mapping-reader.sh --context <ctx> --out <file.json>
set -euo pipefail

CONTEXT=""
OUT=""
NAMESPACE="tenant-mapping-reader"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <ctx> --out <file.json>" >&2
  exit 2
fi

for bin in kubectl jq; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

mkdir -p "$(dirname "$OUT")"

FINDINGS='[]'

POD_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -o json 2>/dev/null || echo '{"items":[]}')"
POD_COUNT="$(echo "$POD_JSON" | jq '.items | length')"

if [[ "$POD_COUNT" -eq 0 ]]; then
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" '
    {
      check: "tenant-mapping-reader",
      cluster: $cluster,
      namespace: $ns,
      findings: [{
        priority: "P0",
        object: "tenant-mapping-reader",
        reason: "No tenant-mapping-reader pods found on this shared-network cluster",
        evidence: "kubectl get pods returned zero items"
      }],
      counts: {P0: 1, P1: 0, P2: 0, P3: 0}
    }' > "$OUT"
  cat "$OUT"
  exit 0
fi

# Pod-level health first (crashloop/not-ready/OOM).
FINDINGS="$(echo "$POD_JSON" | jq '
  [.items[]
   | select((.status.containerStatuses[]?.restartCount // 0) > 3
            or (.status.phase != "Running")
            or (.status.containerStatuses[]?.ready == false))
   | {
       priority: "P1",
       object: .metadata.name,
       reason: "tenant-mapping-reader pod not healthy",
       evidence: ("phase=" + .status.phase + " restarts=" + ((.status.containerStatuses[0].restartCount // 0) | tostring))
     }
  ]')"

FIRST_POD="$(echo "$POD_JSON" | jq -r '.items[0].metadata.name // ""')"

# DynamoDB health endpoint (documented in dynamodb-4-proxy-runbook).
if [[ -n "$FIRST_POD" ]]; then
  HEALTH="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$FIRST_POD" -- curl -s -m 5 -o /dev/null -w '%{http_code}' http://localhost:8080/health/dynamodb 2>/dev/null || echo "curl_failed")"
  if [[ "$HEALTH" != "200" ]]; then
    FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg pod "$FIRST_POD" --arg code "$HEALTH" '
      $existing + [{
        priority: "P0",
        object: $pod,
        reason: "GET /health/dynamodb did not return 200",
        evidence: ("http_code_or_error=" + $code)
      }]')"
  fi

  METRICS="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$FIRST_POD" -- curl -s -m 5 http://localhost:8080/metrics 2>/dev/null || true)"

  THROTTLE_COUNT="$(echo "$METRICS" | awk '/^dynamodb_client_errors_count_total\{.*[Tt]hrottl/ {sum += $NF} /^dynamodb_client_errors_count_total\{.*ProvisionedThroughputExceeded/ {sum += $NF} END {print sum+0}')"
  if [[ "${THROTTLE_COUNT:-0}" != "0" ]]; then
    FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg pod "$FIRST_POD" --arg cnt "$THROTTLE_COUNT" '
      $existing + [{
        priority: "P0",
        object: $pod,
        reason: "dynamodb_client_errors_count_total shows Throttling/ProvisionedThroughputExceededException samples — matches TenantMappingReaderDynamoDBThrottling",
        evidence: ("cumulative_counter_snapshot=" + $cnt + " (compare two snapshots ~5m apart to confirm an active increase, since this is a raw counter not increase())")
      }]')"
  fi

  ERR_5XX="$(echo "$METRICS" | awk '/^http_server_request_count_total\{.*http_status_code="5/ {sum += $NF} END {print sum+0}')"
  if [[ "${ERR_5XX:-0}" != "0" ]]; then
    FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg pod "$FIRST_POD" --arg cnt "$ERR_5XX" '
      $existing + [{
        priority: "P1",
        object: $pod,
        reason: "http_server_request_count_total shows 5xx samples — matches TenantMappingReaderHTTP5xxErrors",
        evidence: ("cumulative_counter_snapshot=" + $cnt + " (compare two snapshots ~5m apart; alert fires at >10 in increase()[5m])")
      }]')"
  fi
fi

jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" '
  {
    check: "tenant-mapping-reader",
    cluster: $cluster,
    namespace: $ns,
    findings: $findings,
    counts: {
      P0: ([$findings[] | select(.priority == "P0")] | length),
      P1: ([$findings[] | select(.priority == "P1")] | length),
      P2: 0,
      P3: 0
    }
  }' > "$OUT"

cat "$OUT"
