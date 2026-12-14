#!/usr/bin/env bash
# Resolve REGION and/or CLUSTERS inputs into a list of kubectl contexts that
# should be running the wiz-sensor DaemonSet.
#
# The wiz-sensor ApplicationSet (k8s_resources
# applications/common/all/wiz-sensor-application.yaml) targets EVERY cluster
# labeled environment in {production, preprod, dev} EXCEPT clusters labeled
# cellArgocdEnabled: "true". That is broader than just cplane clusters — it
# covers dplane cell clusters (e.g. production-0002, preprod-0004) and legacy
# services-* clusters too. This resolver therefore does NOT filter to
# "cplane" contexts (unlike the argo-apps-health skill) — it resolves
# whatever the caller asks for, or ALL contexts if nothing is specified.
#
# Usage:
#   scripts/resolve-clusters.sh [--region <region>] [--clusters "<substr1> <substr2> ..."]
#
# - No args: every context in the local kubeconfig.
# - --region eu-central-1: contexts whose name contains that region string.
# - --clusters "production-0002 preprod-shared-network": exact/substring match.
#
# Prints one resolved context per line to stdout. Exits non-zero with a clear
# message on stderr if kubectl is unavailable or no contexts match.
set -euo pipefail

REGION=""
CLUSTERS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region)
      REGION="${2:-}"
      shift 2
      ;;
    --clusters)
      CLUSTERS="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if ! command -v kubectl >/dev/null 2>&1; then
  echo "kubectl not found in PATH" >&2
  exit 1
fi

ALL_CONTEXTS="$(kubectl config get-contexts -o name 2>/dev/null || true)"
if [[ -z "$ALL_CONTEXTS" ]]; then
  echo "No kubectl contexts found (check kubeconfig)" >&2
  exit 1
fi

RESULT="$ALL_CONTEXTS"

if [[ -n "$CLUSTERS" ]]; then
  MATCHED=""
  for token in $CLUSTERS; do
    HIT="$(echo "$RESULT" | grep -i -- "$token" || true)"
    if [[ -z "$HIT" ]]; then
      echo "Warning: no context matched cluster token '$token'" >&2
    else
      MATCHED="$MATCHED
$HIT"
    fi
  done
  RESULT="$(echo "$MATCHED" | sed '/^$/d' | sort -u)"
elif [[ -n "$REGION" ]]; then
  RESULT="$(echo "$RESULT" | grep -i -- "$REGION" || true)"
fi

if [[ -z "$RESULT" ]]; then
  echo "No contexts matched the given REGION/CLUSTERS filter" >&2
  exit 1
fi

echo "$RESULT" | sed '/^$/d' | sort -u
