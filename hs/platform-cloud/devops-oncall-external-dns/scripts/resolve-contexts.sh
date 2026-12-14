#!/usr/bin/env bash
# Resolve REGION/CLUSTERS/ENV inputs into a list of kubectl contexts that run
# the external-dns / external-dns-cf controllers. Unlike the ArgoCD health
# skill, ExternalDNS runs on essentially every cluster type (cplane, dplane
# cells, stateless, shared, legacy services-*) -- see the ApplicationSet
# generators in k8s_resources/applications/common/all/external-dns*-application.yaml
# -- so this resolver does NOT filter down to a single cluster role by default.
#
# Usage:
#   scripts/resolve-contexts.sh [--region <region>] [--env <env>] [--clusters "<substr1> <substr2> ..."]
#
# - No args: all contexts in the local kubeconfig.
# - --region us-east-1 / eu-central-1 / us-west-2: contexts whose name/ARN contains that region.
# - --env production|preprod|dev: contexts whose name contains that env token
#   (matches "production-0001", "preprod-0003", "dev-1001", cplane-production-*, etc).
# - --clusters "production-0001 preprod-0003 services-qa": exact/substring match,
#   also matches legacy services-qa / services-preprod-tmp / services-production-big
#   clusters that still run standalone external-dns Argo Applications.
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
