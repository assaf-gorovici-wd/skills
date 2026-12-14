#!/usr/bin/env bash
# Resolve REGION/ENV/CLUSTERS inputs into a list of kubectl contexts to sweep
# for Pending pods. CriticalPendingPods is a namespace-agnostic PromQL alert
# (min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0) that can
# fire on ANY cluster role (cplane, dplane cells, stateless, shared, legacy
# services-*) -- do not narrow to a single role by default.
#
# Usage:
#   scripts/resolve-contexts.sh [--region <region>] [--env <env>] [--clusters "<substr1> <substr2> ..."]
#
# - No args: all contexts in the local kubeconfig.
# - --region us-east-1 / eu-central-1 / us-west-2: contexts whose name/ARN contains that region.
# - --env production|preprod|dev: contexts whose name contains that env token.
# - --clusters "cplane-dev-us-west-2 production-0001": exact/substring match.
#
# Filters combine with AND when more than one is given. Prints one resolved
# context per line to stdout.
set -euo pipefail

REGION=""
ENV=""
CLUSTERS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region)
      REGION="${2:-}"
      shift 2
      ;;
    --env)
      ENV="${2:-}"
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

RESULT="$(kubectl config get-contexts -o name 2>/dev/null || true)"
if [[ -z "$RESULT" ]]; then
  echo "No kubectl contexts found (check kubeconfig)" >&2
  exit 1
fi

if [[ -n "$REGION" ]]; then
  RESULT="$(echo "$RESULT" | grep -i -- "$REGION" || true)"
fi

if [[ -n "$ENV" ]]; then
  RESULT="$(echo "$RESULT" | grep -i -- "$ENV" || true)"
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
fi

if [[ -z "$RESULT" ]]; then
  echo "No contexts matched the given REGION/ENV/CLUSTERS filter" >&2
  exit 1
fi

echo "$RESULT" | sed '/^$/d' | sort -u
