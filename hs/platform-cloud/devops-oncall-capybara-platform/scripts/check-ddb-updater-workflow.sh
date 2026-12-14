#!/usr/bin/env bash
# TenantMappingDdbUpdaterWorkflowFailed check — inspect the wf-tenant-mapping-ddb-updater
# Argo Workflow's own execution history for Failed runs, on a cplane cluster.
#
# Alert PromQL (mined from Grafana Query button):
#   increase(argo_workflows_total_count{exported_namespace="wf-tenant-mapping-ddb-updater", phase="Failed"}[1h]) > 0
# Source: ops-workflows workflows/platform-cloud/wd-tenant-mapping/ddb-updater/helm/values.yaml
#   (WorkflowTemplate + CronWorkflow both named tenant-mapping-ddb-updater,
#    CronWorkflow schedule "0 9 * * 0" i.e. Sunday 09:00, concurrencyPolicy=Forbid).
#
# This script is diagnostic ONLY. Re-triggering the workflow is intentionally NOT
# implemented here — use the execute-tenant-mapping-dynamodb-updater skill for that
# (see references/alert-response-guide.md).
#
# Usage:
#   scripts/check-ddb-updater-workflow.sh --context <ctx> --out <file.json> [--lookback-hours 24]
set -euo pipefail

CONTEXT=""
OUT=""
NAMESPACE="wf-tenant-mapping-ddb-updater"
LOOKBACK_HOURS=24

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --lookback-hours) LOOKBACK_HOURS="${2:-24}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <ctx> --out <file.json> [--lookback-hours 24]" >&2
  exit 2
fi

for bin in kubectl jq; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

mkdir -p "$(dirname "$OUT")"

# Argo Workflow CRs are readable directly via kubectl (no `argo` CLI dependency).
WORKFLOWS_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get workflows.argoproj.io -o json 2>/dev/null || echo '{"items":[]}')"
WF_COUNT="$(echo "$WORKFLOWS_JSON" | jq '.items | length')"

CUTOFF_EPOCH="$(( $(date -u +%s) - LOOKBACK_HOURS * 3600 ))"

if [[ "$WF_COUNT" -eq 0 ]]; then
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" '
    {
      check: "ddb-updater-workflow",
      cluster: $cluster,
      namespace: $ns,
      findings: [{
        priority: "P1",
        object: "wf-tenant-mapping-ddb-updater",
        reason: "No Workflow CRs found in namespace — either none have run recently (podGC/TTL pruned them) or the namespace/ApplicationSet is missing on this cluster",
        evidence: "kubectl get workflows.argoproj.io returned zero items"
      }],
      counts: {P0: 0, P1: 1, P2: 0, P3: 0}
    }' > "$OUT"
  cat "$OUT"
  exit 0
fi

FAILED_JSON="$(echo "$WORKFLOWS_JSON" | jq --argjson cutoff "$CUTOFF_EPOCH" '
  [.items[]
   | select(.status.phase == "Failed" or .status.phase == "Error")
   | select((.status.finishedAt // .metadata.creationTimestamp) as $ts
            | (($ts | fromdateiso8601) // 0) >= $cutoff)
  ]')"

FAILED_COUNT="$(echo "$FAILED_JSON" | jq 'length')"

if [[ "$FAILED_COUNT" -eq 0 ]]; then
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson lookback "$LOOKBACK_HOURS" '
    {
      check: "ddb-updater-workflow",
      cluster: $cluster,
      namespace: $ns,
      findings: [],
      counts: {P0: 0, P1: 0, P2: 0, P3: 0},
      note: ("No Failed/Error workflows in the last " + ($lookback | tostring) + "h")
    }' > "$OUT"
  cat "$OUT"
  exit 0
fi

# For each failed workflow, pull the node-level message and the failing pod's last logs
# (best-effort; workflow pods may already be GC'd per podGC.strategy=OnPodCompletion,
# deleteDelayDuration=1h — logs may be unavailable after that window).
FINDINGS='[]'
while IFS= read -r WF_NAME; do
  [[ -z "$WF_NAME" ]] && continue
  MESSAGE="$(echo "$FAILED_JSON" | jq -r --arg n "$WF_NAME" '.[] | select(.metadata.name == $n) | (.status.message // "no status.message")')"
  PHASE="$(echo "$FAILED_JSON" | jq -r --arg n "$WF_NAME" '.[] | select(.metadata.name == $n) | .status.phase')"
  FAILED_NODE="$(echo "$FAILED_JSON" | jq -r --arg n "$WF_NAME" '
    .[] | select(.metadata.name == $n)
    | (.status.nodes // {}) | to_entries
    | map(select(.value.phase == "Failed" or .value.phase == "Error"))
    | (.[0].value.displayName // "unknown-step")')"

  POD_LOG="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" logs "$WF_NAME" -c main --tail=50 2>/dev/null || echo "(logs unavailable — pod likely GC'd; see updater-logs S3 artifact instead)")"

  FINDINGS="$(jq -n --argjson existing "$FINDINGS" --arg wf "$WF_NAME" --arg phase "$PHASE" --arg node "$FAILED_NODE" --arg msg "$MESSAGE" --arg log "$POD_LOG" '
    $existing + [{
      priority: "P0",
      object: $wf,
      reason: ("wf-tenant-mapping-ddb-updater Workflow entered " + $phase + " phase at step " + $node),
      evidence: $msg,
      last_log_tail: $log
    }]')"
done < <(echo "$FAILED_JSON" | jq -r '.[].metadata.name')

jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --argjson findings "$FINDINGS" '
  {
    check: "ddb-updater-workflow",
    cluster: $cluster,
    namespace: $ns,
    findings: $findings,
    counts: {
      P0: ([$findings[] | select(.priority == "P0")] | length),
      P1: 0,
      P2: 0,
      P3: 0
    },
    remediation_hint: "After root-causing (IAM/DynamoDB/Git/HSAccountSettings extraction failure), re-trigger via the execute-tenant-mapping-dynamodb-updater skill rather than editing this workflow manually — do not wait for the Sunday 09:00 cron if data is stale/wrong now."
  }' > "$OUT"

cat "$OUT"
