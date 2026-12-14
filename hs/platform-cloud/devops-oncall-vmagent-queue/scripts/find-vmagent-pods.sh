#!/usr/bin/env bash
# Resolve the vmagent-victoria-metrics pod(s) on the current kubectl context and
# write a small JSON manifest describing them (name, node, container, PVC-or-not).
#
# Usage:
#   scripts/find-vmagent-pods.sh <output_dir>
#
# <output_dir> is created if missing. Writes <output_dir>/pods.json.
# Does not require --context; caller must have already run
# `kubectl config use-context <ctx>` (or export KUBECONFIG accordingly) so every
# other script in this skill stays consistent about which cluster it targets.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <output_dir>" >&2
  exit 2
fi

OUT_DIR="$1"
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/pods.json"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi

NS="victoria-metrics"
CTX="$(kubectl config current-context 2>/dev/null || echo unknown)"

# vmagent is deployed via the victoria-metrics-operator VMAgent CRD; the
# reconciled Deployment/pods are not guaranteed to carry a stable custom label
# set across all clusters in this repo, so match on name substring as the
# primary (most reliable) selector and fall back to the operator's standard
# app.kubernetes.io/name=vmagent label.
PODS_JSON="$(kubectl get pods -n "$NS" -o json 2>/dev/null || echo '{"items":[]}')"

MATCHED="$(echo "$PODS_JSON" | jq -c '[.items[] | select(.metadata.name | test("vmagent"))]')"
if [[ "$(echo "$MATCHED" | jq 'length')" -eq 0 ]]; then
  MATCHED="$(kubectl get pods -n "$NS" -l app.kubernetes.io/name=vmagent -o json 2>/dev/null | jq -c '.items // []')"
fi

echo "$MATCHED" | jq --arg ctx "$CTX" --arg ns "$NS" '{
  context: $ctx,
  namespace: $ns,
  pods: [ .[] | {
    name: .metadata.name,
    node: .spec.nodeName,
    phase: .status.phase,
    containers: [ .spec.containers[].name ],
    volumes: [ .spec.volumes[]? | {name, kind: (if .persistentVolumeClaim then "pvc" elif .emptyDir then "emptyDir" else "other" end)} ],
    restarts: ([ .status.containerStatuses[]?.restartCount // 0 ] | add // 0)
  } ]
}' > "$OUT_FILE"

COUNT="$(jq '.pods | length' "$OUT_FILE")"
echo "context: $CTX"
echo "namespace: $NS"
echo "vmagent pods found: $COUNT"
echo "written: $OUT_FILE"

if [[ "$COUNT" -eq 0 ]]; then
  echo "WARNING: no vmagent pod matched in namespace $NS on this context" >&2
fi
