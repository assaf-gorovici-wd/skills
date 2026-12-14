#!/usr/bin/env bash
# Deterministic audit of the Jenkins controller pod(s) on a single kube-context,
# for the jenkinsControllerPodRestartLooping alert
# (sum(increase(kube_pod_container_status_restarts_total{namespace=~"jenkins.*"}[15m])) > 3).
# Classifies the restart's root cause into one of three known categories:
#   OOMKilled, plugin-install failure, or JCasC (configuration-as-code) parse error.
# All matches are tagged P0 - the controller cannot stay up long enough to serve
# traffic, so CI/CD is fully blocked on this cluster.
#
# Usage:
#   scripts/jenkins-controller-audit.sh --context <kube-context> --output <path/to/findings.json> \
#     [--namespace jenkins] [--label-selector app.kubernetes.io/component=jenkins-controller] \
#     [--container jenkins]
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="jenkins"
LABEL_SELECTOR="app.kubernetes.io/component=jenkins-controller"
CONTAINER="jenkins"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --output) OUTPUT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --label-selector) LABEL_SELECTOR="${2:-}"; shift 2 ;;
    --container) CONTAINER="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/findings.json> [--namespace jenkins] [--label-selector app.kubernetes.io/component=jenkins-controller] [--container jenkins]" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

write_error_finding() {
  local reason="$1" evidence="$2"
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --arg reason "$reason" --arg ev "$evidence" \
    '{cluster:$cluster, namespace:$ns, sub_skill:"jenkins_controller_health", generated_at:$ts,
      findings:[{priority:"P0", object:"jenkins-controller", kind:"Pod", reason:$reason, evidence:$ev,
        remediation:"verify kube-context auth and namespace access; if the controller pod itself cannot be observed, treat as an active outage"}],
      counts:{P0:1,P1:0,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
}

PODS_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "$LABEL_SELECTOR" -o json 2>&1)" || {
  write_error_finding "kubectl error listing controller pods" "$PODS_RAW"
  exit 0
}

POD_COUNT="$(echo "$PODS_RAW" | jq '.items | length')"
if [[ "$POD_COUNT" -eq 0 ]]; then
  write_error_finding "no controller pods found matching label selector" \
    "0 pods returned for ${LABEL_SELECTOR} in namespace ${NAMESPACE}"
  exit 0
fi

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

append_finding() {
  local finding="$1"
  jq --argjson n "$finding" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

echo "$PODS_RAW" | jq -c '.items[]' | while read -r pod; do
  POD_NAME="$(echo "$pod" | jq -r '.metadata.name')"

  RESTART_INFO="$(echo "$pod" | jq -r --arg c "$CONTAINER" '
    (.status.containerStatuses // [])[] | select(.name == $c) |
    {restartCount: (.restartCount // 0),
     waitingReason: (.state.waiting.reason // ""),
     terminatedReason: (.state.terminated.reason // .lastState.terminated.reason // ""),
     exitCode: (.state.terminated.exitCode // .lastState.terminated.exitCode // -1)} | tostring
  ')"
  RESTART_COUNT="$(echo "$RESTART_INFO" | jq -r '.restartCount // 0' 2>/dev/null || echo 0)"
  TERM_REASON="$(echo "$RESTART_INFO" | jq -r '.terminatedReason // ""' 2>/dev/null || echo "")"

  if [[ "$RESTART_COUNT" -le 3 ]]; then
    continue
  fi

  # Pull previous-container logs once; used to classify plugin-failure vs JCasC vs unknown.
  PREV_LOGS="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" logs "$POD_NAME" -c "$CONTAINER" --previous --tail=500 2>&1 || true)"

  if [[ "$TERM_REASON" == "OOMKilled" ]]; then
    FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$RESTART_INFO" \
      '{priority:"P0", object:$pod, kind:"Pod", reason:"controller container OOMKilled", root_cause:"oom_kill", evidence:$ev,
        remediation:"raise jenkins.controller.resources.limits.memory in clusters/<cluster>/jenkins/helm/values.yaml, or reduce plugin/JVM heap footprint - see references/alert-response.md#oomkill"}')
    append_finding "$FINDING"
    continue
  fi

  PLUGIN_MATCH="$(echo "$PREV_LOGS" | grep -Ei 'AggregatePluginPrerequisitesNotMetException|VersionCompatibilityException|Failed to install plugin|Failed to load plugin|plugin.*prerequisite not met' | head -5 || true)"
  if [[ -n "$PLUGIN_MATCH" ]]; then
    FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$PLUGIN_MATCH" \
      '{priority:"P0", object:$pod, kind:"Pod", reason:"plugin install/compatibility failure on startup", root_cause:"plugin_failure", evidence:$ev,
        remediation:"identify the incompatible plugin/version from evidence and pin a compatible version in installPlugins - see references/alert-response.md#plugin-install-failure"}')
    append_finding "$FINDING"
    continue
  fi

  JCASC_MATCH="$(echo "$PREV_LOGS" | grep -Ei 'ConfiguratorException|configuration-as-code|casc.*error|JCasC' | head -5 || true)"
  if [[ -n "$JCASC_MATCH" ]]; then
    FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$JCASC_MATCH" \
      '{priority:"P0", object:$pod, kind:"Pod", reason:"JCasC (configuration-as-code) parse error on startup", root_cause:"jcasc_error", evidence:$ev,
        remediation:"revert or fix the most recent JCasC configScripts change in the controller values.yaml - see references/alert-response.md#jcasc-parse-error"}')
    append_finding "$FINDING"
    continue
  fi

  FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$RESTART_INFO" \
    '{priority:"P0", object:$pod, kind:"Pod", reason:"restart-looping, root cause not matched to a known category", root_cause:"unknown", evidence:$ev,
      remediation:"run kubectl describe pod and kubectl logs --previous manually - see references/alert-response.md#unclassified"}')
  append_finding "$FINDING"
done

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ns "$NAMESPACE" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    namespace: $ns,
    sub_skill: "jenkins_controller_health",
    generated_at: $ts,
    findings: $findings,
    counts: {P0: ($findings | length), P1: 0, P2: 0, P3: 0}
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
