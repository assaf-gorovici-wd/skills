#!/usr/bin/env bash
# Deterministic check of an Argo Events EventBus StatefulSet, its Pods, and PVCs
# on a single kubectl context. Classifies findings as P0 (no ready replicas /
# CrashLoopBackOff / unbound PVC) or P1 (degraded replica count) and writes
# strict JSON to the given output path.
#
# Usage:
#   scripts/check-eventbus.sh <context> <namespace> <eventbus-name> <output_json_path>
#
# <eventbus-name> is the exported_service value from the alert with the
# "eventbus-" prefix and "-js-svc" suffix stripped, e.g. for
# exported_service=eventbus-argowf-trigger-infra-js-svc pass
# "argowf-trigger-infra". The underlying StatefulSet is named
# "eventbus-<eventbus-name>".
set -euo pipefail

if [[ $# -lt 4 ]]; then
  echo "Usage: $0 <context> <namespace> <eventbus-name> <output_json_path>" >&2
  exit 2
fi

CONTEXT="$1"
NAMESPACE="$2"
EVENTBUS_NAME="$3"
OUT="$4"
STS_NAME="eventbus-${EVENTBUS_NAME}"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"

STS_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get statefulset "$STS_NAME" -o json 2>/dev/null || echo '{"__notfound__":true}')"
PODS_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "eventbus-name=${EVENTBUS_NAME}" -o json 2>/dev/null || echo '{"items":[]}')"
PVC_JSON="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pvc -o json 2>/dev/null || echo '{"items":[]}')"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg namespace "$NAMESPACE" \
  --arg eventbus "$EVENTBUS_NAME" \
  --arg sts_name "$STS_NAME" \
  --argjson sts "$STS_JSON" \
  --argjson pods "$PODS_JSON" \
  --argjson pvcs "$PVC_JSON" \
  '
  def pvc_findings:
    [ $pvcs.items[]?
      | select(.metadata.name | startswith($sts_name))
      | select(.status.phase != "Bound")
      | {
          priority: "P0",
          object: ("pvc/" + .metadata.name),
          reason: "PVC not Bound",
          evidence: ("phase=" + (.status.phase // "unknown"))
        }
    ];

  def sts_findings:
    if ($sts.__notfound__ // false) then
      [{
        priority: "P0",
        object: ("statefulset/" + $sts_name),
        reason: "StatefulSet not found",
        evidence: ("no StatefulSet named " + $sts_name + " in namespace " + $namespace)
      }]
    else
      ($sts.spec.replicas // 0) as $desired
      | ($sts.status.readyReplicas // 0) as $ready
      | if $ready == 0 then
          [{
            priority: "P0",
            object: ("statefulset/" + $sts_name),
            reason: "No ready replicas",
            evidence: ("readyReplicas=0 desired=" + ($desired|tostring))
          }]
        elif $ready < $desired then
          [{
            priority: "P1",
            object: ("statefulset/" + $sts_name),
            reason: "Degraded replica count",
            evidence: ("readyReplicas=" + ($ready|tostring) + " desired=" + ($desired|tostring))
          }]
        else []
        end
    end;

  def pod_findings:
    [ $pods.items[]?
      | . as $p
      | ($p.status.containerStatuses // [])[]?
      | select((.state.waiting.reason // "") as $r | $r == "CrashLoopBackOff" or $r == "ImagePullBackOff" or $r == "ErrImagePull")
      | {
          priority: "P0",
          object: ("pod/" + $p.metadata.name),
          reason: (.state.waiting.reason),
          evidence: (.state.waiting.message // "")
        }
    ]
    +
    [ $pods.items[]?
      | select(.status.phase == "Pending")
      | {
          priority: "P1",
          object: ("pod/" + .metadata.name),
          reason: "Pod Pending (scheduling issue)",
          evidence: ([.status.conditions[]? | select(.type=="PodScheduled") | .message] | join("; "))
        }
    ];

  {
    cluster: $cluster,
    namespace: $namespace,
    eventbus: $eventbus,
    check: "eventbus_statefulset",
    findings: (sts_findings + pod_findings + pvc_findings),
    counts: {
      P0: ([sts_findings, pod_findings, pvc_findings] | flatten | map(select(.priority=="P0")) | length),
      P1: ([sts_findings, pod_findings, pvc_findings] | flatten | map(select(.priority=="P1")) | length)
    }
  }
  ' > "$OUT"

echo "wrote $OUT"
