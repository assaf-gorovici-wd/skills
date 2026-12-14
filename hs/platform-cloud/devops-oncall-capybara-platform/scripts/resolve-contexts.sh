#!/usr/bin/env bash
# Resolve REGION/CLUSTERS/TIER inputs into kubectl contexts relevant to the
# Capybara platform cell/tenant-mapping subsystem.
#
# The five member alert types live on two distinct kinds of clusters:
#   - cplane      : CellAccountsCritical, CerStatusConsumerDown,
#                   TenantMappingDdbUpdaterWorkflowFailed
#   - shared-network (a.k.a. "shared"): TenantMappingReaderDynamoDBThrottling,
#                   TenantMappingReaderHTTP5xxErrors, and the tenant-mapping-reader
#                   service that TenantMappingDdbUpdaterWorkflowFailed's remediation
#                   may also touch indirectly.
#
# Usage:
#   scripts/resolve-contexts.sh --tier cplane|shared-network|all [--region <region>] [--clusters "<substr1> <substr2> ..."]
#
# Prints one resolved context per line to stdout.
set -euo pipefail

TIER="all"
REGION=""
CLUSTERS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier)
      TIER="${2:-all}"
      shift 2
      ;;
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

case "$TIER" in
  cplane)
    RESULT="$(echo "$ALL_CONTEXTS" | grep -i 'cplane' || true)"
    ;;
  shared-network|shared)
    RESULT="$(echo "$ALL_CONTEXTS" | grep -i 'shared-network' || true)"
    ;;
  all)
    RESULT="$(echo "$ALL_CONTEXTS" | grep -iE 'cplane|shared-network' || true)"
    ;;
  *)
    echo "Unknown --tier '$TIER' (expected cplane|shared-network|all)" >&2
    exit 2
    ;;
esac

if [[ -z "$RESULT" ]]; then
  echo "No matching contexts found for tier '$TIER' in kubeconfig" >&2
  exit 1
fi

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
  echo "No contexts matched the given TIER/REGION/CLUSTERS filter" >&2
  exit 1
fi

echo "$RESULT" | sed '/^$/d' | sort -u
