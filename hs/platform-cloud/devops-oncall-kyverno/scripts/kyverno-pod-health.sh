#!/usr/bin/env bash
# Deterministic audit of the Kyverno admission-controller Deployment + pods on a
# single kube-context. Mirrors the KyvernoDown / KyvernoPodNotReady VictoriaMetrics
# alerts (see references/alert-response.md for the exact PromQL each check maps to):
#
#   KyvernoDown          absent(up{job="kyverno-svc-metrics", namespace="kyverno"} == 1)
#   KyvernoPodNotReady    (kube_pod_status_ready{namespace="kyverno", condition="true"} == 0)
#                         and on(namespace, pod)
#                         kube_pod_owner{namespace="kyverno", owner_kind="ReplicaSet",
#                                        owner_name=~"kyverno-admission-controller-.*"}
#
# Kyverno's own ValidatingWebhookConfiguration/MutatingWebhookConfiguration default
# to failurePolicy=Fail (see webhook-health.sh + references/alert-response.md), so a
# fully-down admission-controller (0 Ready replicas) can block ALL matched admission
# requests cluster-wide -> always classify "0 Ready replicas" as P0.
#
# Usage:
#   scripts/kyverno-pod-health.sh --context <kube-context> --output <path/to/pod_health.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="kyverno"
DEPLOYMENT="kyverno-admission-controller"
LABEL_SELECTOR="app.kubernetes.io/component=admission-controller"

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
    --deployment)
      DEPLOYMENT="${2:-}"
      shift 2
      ;;
    --label-selector)
      LABEL_SELECTOR="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/pod_health.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  jq --argjson n "$1" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

# --- Deployment-level check (KyvernoDown equivalent: is the controller present at all?) ---
DEPLOY_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get deployment "$DEPLOYMENT" -o json 2>&1)" || {
  jq -n --arg dep "$DEPLOYMENT" --arg ev "$DEPLOY_RAW" \
    '{priority:"P0", object:$dep, kind:"Deployment", reason:"kyverno-admission-controller Deployment not found or unreachable (KyvernoDown-equivalent)", evidence:$ev, remediation:"verify the kyverno Helm release is installed/synced (ArgoCD Application `kyverno-in-cluster` or per-cluster `kyverno-application.yaml`); check for a scale-to-0 or accidental uninstall"}' \
    | while read -r x; do add_finding "$x"; done
  DEPLOY_MISSING=1
}
DEPLOY_MISSING="${DEPLOY_MISSING:-0}"

DESIRED=0
AVAILABLE=0
READY=0
if [[ "$DEPLOY_MISSING" -eq 0 ]]; then
  DESIRED="$(echo "$DEPLOY_RAW" | jq -r '.spec.replicas // 0')"
  AVAILABLE="$(echo "$DEPLOY_RAW" | jq -r '.status.availableReplicas // 0')"
  READY="$(echo "$DEPLOY_RAW" | jq -r '.status.readyReplicas // 0')"

  if [[ "$AVAILABLE" -eq 0 ]]; then
    FINDING=$(jq -n --arg dep "$DEPLOYMENT" --arg ev "desired=$DESIRED available=$AVAILABLE ready=$READY" \
      '{priority:"P0", object:$dep, kind:"Deployment", reason:"zero Available replicas - admission webhooks have no healthy backend (KyvernoDown-equivalent, matches absent(up{job=\"kyverno-svc-metrics\"}))", evidence:$ev, remediation:"webhooks default to failurePolicy=Fail (see references/alert-response.md) - ALL matched admission requests cluster-wide are now blocked; treat as P0 outage, check pod events immediately"}')
    add_finding "$FINDING"
  elif [[ "$AVAILABLE" -lt "$DESIRED" ]]; then
    FINDING=$(jq -n --arg dep "$DEPLOYMENT" --arg ev "desired=$DESIRED available=$AVAILABLE ready=$READY" \
      '{priority:"P1", object:$dep, kind:"Deployment", reason:"fewer Available replicas than desired - reduced admission-webhook capacity/HA margin", evidence:$ev, remediation:"check the non-ready pod(s) individually (CrashLoopBackOff/OOMKilled/Pending below); PodDisruptionBudget minAvailable=1 means at least one replica should still be serving unless multiple pods are down simultaneously"}')
    add_finding "$FINDING"
  fi
fi

# --- Pod-level checks (KyvernoPodNotReady equivalent) ---
PODS_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "$LABEL_SELECTOR" -o json 2>&1)" || {
  FINDING=$(jq -n --arg ns "$NAMESPACE" --arg ev "$PODS_RAW" \
    '{priority:"P0", object:"kyverno-admission-controller", kind:"Pod", reason:"kubectl error listing kyverno admission-controller pods", evidence:$ev, remediation:"verify kube-context auth and kyverno namespace access - if pods cannot even be listed, treat as an outage"}')
  add_finding "$FINDING"
  PODS_RAW='{"items":[]}'
}

POD_COUNT="$(echo "$PODS_RAW" | jq '.items | length')"

if [[ "$POD_COUNT" -eq 0 && "$DEPLOY_MISSING" -eq 0 ]]; then
  FINDING=$(jq -n --arg sel "$LABEL_SELECTOR" --arg ns "$NAMESPACE" \
    '{priority:"P0", object:"kyverno-admission-controller", kind:"Pod", reason:"no admission-controller pods found matching label selector", evidence:("0 pods returned for " + $sel + " in namespace " + $ns), remediation:"verify the Deployment is not scaled to 0 and pods are not stuck Pending/Evicted; check ReplicaSet events"}')
  add_finding "$FINDING"
fi

if [[ "$POD_COUNT" -gt 0 ]]; then
  echo "$PODS_RAW" | jq -c '.items[]' | while read -r pod; do
    POD_NAME="$(echo "$pod" | jq -r '.metadata.name')"
    PHASE="$(echo "$pod" | jq -r '.status.phase // "Unknown"')"

    READY_COND="$(echo "$pod" | jq -r '[(.status.conditions // [])[] | select(.type=="Ready")][0].status // "Unknown"')"
    if [[ "$READY_COND" != "True" ]]; then
      REASON_DETAIL="$(echo "$pod" | jq -r '
        [(.status.conditions // [])[] | select(.type=="Ready") | (.reason // "") + ": " + (.message // "")] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "phase=$PHASE ready=$READY_COND ${REASON_DETAIL:-no additional condition detail}" \
        '{priority:"P1", object:$pod, kind:"Pod", reason:"admission-controller pod not Ready (KyvernoPodNotReady-equivalent - promote to P0 if ALL replicas are non-Ready)", evidence:$ev, remediation:"kubectl -n kyverno describe pod " + $pod + " for readiness-probe/container-status detail"}')
      echo "$FINDING"
    fi

    CRASH_INFO="$(echo "$pod" | jq -r '
      [(.status.containerStatuses // [])[]
        | select((.state.waiting.reason // "" | test("CrashLoopBackOff")) or (.restartCount // 0) > 3)
        | "container=" + .name + " restarts=" + (.restartCount|tostring) + " waiting_reason=" + (.state.waiting.reason // "none")
      ] | join("; ")
    ')"
    if [[ -n "$CRASH_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$CRASH_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"admission-controller pod restarting repeatedly / CrashLoopBackOff", evidence:$ev, remediation:"kubectl -n kyverno logs --previous <container> for the fatal/panic line; check recent ClusterPolicy or resource changes"}')
      echo "$FINDING"
    fi

    OOM_INFO="$(echo "$pod" | jq -r '
      [(.status.containerStatuses // [])[]
        | select((.state.terminated.reason // "" | test("OOMKilled")) or (.lastState.terminated.reason // "" | test("OOMKilled")))
        | "container=" + .name + " reason=OOMKilled exitCode=" + ((.state.terminated.exitCode // .lastState.terminated.exitCode // 0)|tostring)
      ] | join("; ")
    ')"
    if [[ -n "$OOM_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$OOM_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"admission-controller container OOMKilled", evidence:$ev, remediation:"raise admissionController.container.resources.limits.memory (helm/values.yaml, currently 384Mi) or reduce policy/webhook load"}')
      echo "$FINDING"
    fi

    if [[ "$PHASE" == "Pending" ]]; then
      SCHED_INFO="$(echo "$pod" | jq -r '
        [(.status.conditions // [])[] | select(.type=="PodScheduled" and .status=="False") | (.reason // "") + ": " + (.message // "")] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "${SCHED_INFO:-phase=Pending, no PodScheduled=False condition detail available}" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"admission-controller pod Pending/unschedulable (resource starvation)", evidence:$ev, remediation:"check node capacity/taints via kubectl describe pod; verify cluster autoscaler/Karpenter has headroom"}')
      echo "$FINDING"
    fi
  done | while read -r line; do
    [[ -n "$line" ]] && add_finding "$line"
  done
fi

FINDINGS="$(cat "$FINDINGS_TMP")"
P0_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P0")] | length')"
P1_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P1")] | length')"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  --argjson desired "${DESIRED:-0}" \
  --argjson available "${AVAILABLE:-0}" \
  --argjson ready "${READY:-0}" \
  --argjson p0 "$P0_COUNT" \
  --argjson p1 "$P1_COUNT" \
  '{
    cluster: $cluster,
    sub_check: "pod_health",
    generated_at: $ts,
    deployment: {name: "kyverno-admission-controller", namespace: "kyverno", desired: $desired, available: $available, ready: $ready},
    findings: $findings,
    counts: {P0: $p0, P1: $p1, P2: 0, P3: 0}
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
