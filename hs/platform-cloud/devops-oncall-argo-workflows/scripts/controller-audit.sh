#!/usr/bin/env bash
# Deterministic audit of the Argo Workflows workflow-controller Deployment on a
# single kube-context. Distinct from ArgoCD's argocd-application-controller
# (see devops-oncall-argo-apps-health) - this checks the workflow-controller
# that reconciles Workflow/CronWorkflow objects for ops-workflows.
#
# Deployment source: k8s_resources infra-references/argo/argoworkflows/helm
# (argo-helm chart "argo-workflows", fullnameOverride: argo-workflows).
# Namespace: "argo" (all known clusters - verified from k8s_resources
# clusters/*/argo/argo{-,}workflows/*-argo-application.yaml as of authoring).
#
# ASSUMPTION (not verified against a live cluster at authoring time - argo-helm
# chart convention): controller pods carry label
#   app.kubernetes.io/name=argo-workflows-workflow-controller
# which also matches the alert label job=argo-workflows-workflow-controller.
# If a cluster uses a different fullnameOverride/label, pass --label-selector.
#
# Checks performed (severity rationale in comments per block):
#   1. Pod health: CrashLoopBackOff/restarts, OOMKilled, Pending/unschedulable (P0)
#   2. OperationPanic in controller logs - the metric that backs
#      ArgoWorkflowsControllerError (P0: matches the firing alert directly)
#   3. Leader election churn in logs (P1: HA degradation, not necessarily an outage
#      since a single leader can still run all workflows)
#   4. workqueue_depth_gauge via a short-lived port-forward + curl to :9090/metrics
#      (P1 if any queue depth exceeds WORKQUEUE_DEPTH_THRESHOLD; best-effort, never
#      fatal if the controller's metrics port is unreachable)
#   5. Postgres workflow-archive connectivity errors in logs (P1: archive/UI
#      history is degraded, not workflow execution itself)
#
# Usage:
#   scripts/controller-audit.sh --context <kube-context> --output <path/to/findings.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="argo"
LABEL_SELECTOR="app.kubernetes.io/name=argo-workflows-workflow-controller"
LOG_SINCE="1h"
WORKQUEUE_DEPTH_THRESHOLD=50

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)
      CONTEXT="${2:-}"
      shift 2
      ;;
    --output)
      OUTPUT="${2:-}"
      shift 2
      ;;
    --namespace)
      NAMESPACE="${2:-}"
      shift 2
      ;;
    --label-selector)
      LABEL_SELECTOR="${2:-}"
      shift 2
      ;;
    --log-since)
      LOG_SINCE="${2:-}"
      shift 2
      ;;
    --workqueue-depth-threshold)
      WORKQUEUE_DEPTH_THRESHOLD="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/findings.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

PODS_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "$LABEL_SELECTOR" -o json 2>&1)" || {
  jq -n --arg cluster "$CONTEXT" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg err "$PODS_RAW" \
    '{cluster:$cluster, alert_type:"ArgoWorkflowsControllerError", generated_at:$ts, findings:[{severity:"P0", object:"argo-workflows-workflow-controller", kind:"Pod", reason:"kubectl error listing controller pods", evidence:$err, remediation:"verify kube-context auth and the argo namespace exists on this cluster"}], counts:{P0:1,P1:0,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

POD_COUNT="$(echo "$PODS_RAW" | jq '.items | length')"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  local finding_json="$1"
  jq --argjson n "$finding_json" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

if [[ "$POD_COUNT" -eq 0 ]]; then
  add_finding "$(jq -n --arg sel "$LABEL_SELECTOR" --arg ns "$NAMESPACE" '{severity:"P0", object:"argo-workflows-workflow-controller", kind:"Pod", reason:"no workflow-controller pods found matching label selector", evidence:("0 pods returned for " + $sel + " in namespace " + $ns), remediation:"verify the argo-workflows Deployment exists and is not scaled to 0; check the argoworkflows ArgoCD Application sync status in k8s_resources"}')"
else
  echo "$PODS_RAW" | jq -c '.items[]' | while read -r pod; do
    POD_NAME="$(echo "$pod" | jq -r '.metadata.name')"
    PHASE="$(echo "$pod" | jq -r '.status.phase // "Unknown"')"

    # 1a. Restarts / CrashLoopBackOff (P0 - controller down means no workflows progress).
    CRASH_INFO="$(echo "$pod" | jq -r '
      [
        (.status.containerStatuses // [])[]
        | select(
            (.state.waiting.reason // "" | test("CrashLoopBackOff")) or
            (.restartCount // 0) > 3
          )
        | "container=" + .name + " restarts=" + (.restartCount|tostring) + " waiting_reason=" + (.state.waiting.reason // "none")
      ] | join("; ")
    ')"
    if [[ -n "$CRASH_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$CRASH_INFO" \
        '{severity:"P0", object:$pod, kind:"Pod", reason:"workflow-controller pod restarting repeatedly / CrashLoopBackOff", evidence:$ev, remediation:"kubectl logs --previous the crashing container for the fatal/panic line; correlate with recent workflow/CronWorkflow spec changes or controller image bumps"}')
      add_finding "$FINDING"
    fi

    # 1b. OOMKilled (P0). controller.resources.limits.memory is 2Gi by default per
    # k8s_resources infra-references/argo/argoworkflows/helm/values.yaml.
    OOM_INFO="$(echo "$pod" | jq -r '
      [
        (.status.containerStatuses // [])[]
        | select(
            (.state.terminated.reason // "" | test("OOMKilled")) or
            (.lastState.terminated.reason // "" | test("OOMKilled"))
          )
        | "container=" + .name + " reason=OOMKilled exitCode=" + ((.state.terminated.exitCode // .lastState.terminated.exitCode // 0)|tostring)
      ] | join("; ")
    ')"
    if [[ -n "$OOM_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$OOM_INFO" \
        '{severity:"P0", object:$pod, kind:"Pod", reason:"workflow-controller container OOMKilled", evidence:$ev, remediation:"raise controller.resources.limits.memory (default 2Gi) in k8s_resources infra-references/argo/argoworkflows/helm/values.yaml, or reduce controller.workflowWorkers/podCleanupWorkers concurrency to shrink in-memory workflow cache"}')
      add_finding "$FINDING"
    fi

    # 1c. Pending/unschedulable (P0).
    if [[ "$PHASE" == "Pending" ]]; then
      SCHED_INFO="$(echo "$pod" | jq -r '
        [
          (.status.conditions // [])[]
          | select(.type == "PodScheduled" and .status == "False")
          | (.reason // "") + ": " + (.message // "")
        ] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "${SCHED_INFO:-phase=Pending, no PodScheduled=False condition detail available}" \
        '{severity:"P0", object:$pod, kind:"Pod", reason:"workflow-controller pod Pending/unschedulable (resource starvation)", evidence:$ev, remediation:"check node capacity/taints via kubectl describe pod; controller.priorityClassName is system-cluster-critical so this usually means true cluster-wide capacity exhaustion"}')
      add_finding "$FINDING"
    fi

    # 2. OperationPanic in logs - this is exactly the signal behind
    # ArgoWorkflowsControllerError (argo_workflows_error_count{cause="OperationPanic"}).
    # A pod-level panic still leaves the controller container running (panics are
    # recovered per-reconcile-loop in most cases), so we do not assume the pod is
    # crashing - this finding stands on its own even if 1a/1b/1c are clean.
    PANIC_LOG="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" logs "$POD_NAME" --since="$LOG_SINCE" 2>/dev/null | grep -i "panic" | tail -20 || true)"
    if [[ -n "$PANIC_LOG" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$PANIC_LOG" \
        '{severity:"P0", object:$pod, kind:"Pod", reason:"OperationPanic detected in workflow-controller logs (matches ArgoWorkflowsControllerError metric)", evidence:$ev, remediation:"identify the offending Workflow/CronWorkflow from the panic stack trace (usually a nil pointer on a malformed template/step); the controller recovers per-reconcile but repeated panics on the same object can wedge that workflow - consider suspending/deleting the offending object. See references/alert-response.md"}')
      add_finding "$FINDING"
    fi

    # 3. Leader election churn (P1 - HA degradation; a single leader can still
    # process all workflows, so this is not automatically an outage).
    LEADER_LOG="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" logs "$POD_NAME" --since="$LOG_SINCE" 2>/dev/null | grep -iE "leaderelection|no longer the leader|failed to renew lease|lost leadership" | tail -10 || true)"
    if [[ -n "$LEADER_LOG" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$LEADER_LOG" \
        '{severity:"P1", object:$pod, kind:"Pod", reason:"leader election churn in workflow-controller logs", evidence:$ev, remediation:"check kubectl get lease -n argo for the workflow-controller lock and its holderIdentity/renewTime; frequent flips usually indicate API server latency/throttling or controller CPU starvation rather than a code bug"}')
      add_finding "$FINDING"
    fi

    # 5. Postgres archive connectivity errors (P1 - degrades archive/UI history,
    # not live workflow execution). controller.persistence.archive=true with a
    # postgresql backend per k8s_resources values.yaml.
    ARCHIVE_LOG="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" logs "$POD_NAME" --since="$LOG_SINCE" 2>/dev/null | grep -iE "archive|postgres" | grep -iE "error|fail|timeout|refused" | tail -10 || true)"
    if [[ -n "$ARCHIVE_LOG" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$ARCHIVE_LOG" \
        '{severity:"P1", object:$pod, kind:"Pod", reason:"workflow archive (Postgres) connectivity errors in logs", evidence:$ev, remediation:"verify argo-postgres-config secret and reachability of the archive Postgres host (controller.persistence.postgresql.host in values.yaml); this affects archived workflow history/UI, not currently-running workflows"}')
      add_finding "$FINDING"
    fi
  done

  # 4. workqueue_depth_gauge via short-lived port-forward + curl (best-effort;
  # never fatal - the metrics port may be firewalled from this shell).
  FIRST_POD="$(echo "$PODS_RAW" | jq -r '.items[0].metadata.name // ""')"
  if [[ -n "$FIRST_POD" ]]; then
    PF_LOCAL_PORT=19090
    kubectl --context "$CONTEXT" -n "$NAMESPACE" port-forward "pod/$FIRST_POD" "${PF_LOCAL_PORT}:9090" >/dev/null 2>&1 &
    PF_PID=$!
    sleep 2
    METRICS_RAW="$(curl -s --max-time 3 "http://127.0.0.1:${PF_LOCAL_PORT}/metrics" || true)"
    kill "$PF_PID" >/dev/null 2>&1 || true
    wait "$PF_PID" 2>/dev/null || true

    if [[ -n "$METRICS_RAW" ]]; then
      QUEUE_LINES="$(echo "$METRICS_RAW" | grep -E "^(argo_workflows_)?queue_depth_gauge" || true)"
      if [[ -n "$QUEUE_LINES" ]]; then
        while read -r line; do
          [[ -z "$line" ]] && continue
          DEPTH="$(echo "$line" | awk '{print $NF}')"
          if [[ "$DEPTH" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
            DEPTH_INT="${DEPTH%.*}"
            if [[ "$DEPTH_INT" -ge "$WORKQUEUE_DEPTH_THRESHOLD" ]]; then
              FINDING=$(jq -n --arg pod "$FIRST_POD" --arg ev "$line" --arg thresh "$WORKQUEUE_DEPTH_THRESHOLD" \
                '{severity:"P1", object:$pod, kind:"Metric", reason:"workqueue_depth_gauge above threshold (controller is not keeping up)", evidence:$ev, remediation:("depth >= " + $thresh + "; check controller.workflowWorkers/workflowTTLWorkers/podCleanupWorkers concurrency and controller CPU throttling (kubectl top pod); a sustained high workflow_queue or pod_cleanup_queue depth means a backlog of Workflow/pod reconciles")}')
              add_finding "$FINDING"
            fi
          fi
        done <<< "$QUEUE_LINES"
      fi

      LEADER_METRIC="$(echo "$METRICS_RAW" | grep -E "^(argo_workflows_)?is_leader" || true)"
      if [[ -n "$LEADER_METRIC" ]] && ! echo "$LEADER_METRIC" | grep -q " 1$"; then
        FINDING=$(jq -n --arg pod "$FIRST_POD" --arg ev "$LEADER_METRIC" \
          '{severity:"P1", object:$pod, kind:"Metric", reason:"is_leader metric reports this replica is standby (0) - only informational unless no replica is leader", evidence:$ev, remediation:"scrape is_leader on every controller replica; if ALL replicas report 0, no leader is running workflows at all (treat as P0) - check kubectl get lease -n argo"}')
        add_finding "$FINDING"
      fi
    fi
  fi
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    alert_type: "ArgoWorkflowsControllerError",
    generated_at: $ts,
    findings: $findings,
    counts: {
      P0: ($findings | map(select(.severity == "P0")) | length),
      P1: ($findings | map(select(.severity == "P1")) | length),
      P2: ($findings | map(select(.severity == "P2")) | length),
      P3: ($findings | map(select(.severity == "P3")) | length)
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
