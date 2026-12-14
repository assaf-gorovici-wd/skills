#!/usr/bin/env bash
# Resolve REGION and/or CLUSTERS inputs into a list of kubectl contexts for
# cplane clusters (where ArgoCD Applications/ApplicationSets/controller live).
#
# Usage:
#   scripts/resolve-contexts.sh [--region <region>] [--clusters "<substr1> <substr2> ..."]
#
# - No args: all cplane-* contexts.
# - --region us-east-1: cplane contexts whose name contains that region.
# - --clusters "cplane-production-us-east-1 cplane-preprod-eu-central-1": exact/substring match.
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

# Only cplane clusters host the argocd namespace with Applications/ApplicationSets/controller.
CPLANE_CONTEXTS="$(echo "$ALL_CONTEXTS" | grep -i 'cplane' || true)"
if [[ -z "$CPLANE_CONTEXTS" ]]; then
  echo "No cplane-* contexts found in kubeconfig" >&2
  exit 1
fi

RESULT="$CPLANE_CONTEXTS"

if [[ -n "$CLUSTERS" ]]; then
  MATCHED=""
  for token in $CLUSTERS; do
    HIT="$(echo "$RESULT" | grep -i -- "$token" || true)"
    if [[ -z "$HIT" ]]; then
      echo "Warning: no cplane context matched cluster token '$token'" >&2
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
  echo "No cplane contexts matched the given REGION/CLUSTERS filter" >&2
  exit 1
fi

echo "$RESULT" | sed '/^$/d' | sort -u
