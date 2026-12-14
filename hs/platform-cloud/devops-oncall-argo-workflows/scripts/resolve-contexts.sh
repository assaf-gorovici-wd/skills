#!/usr/bin/env bash
# Resolves kube-contexts for clusters that run the Argo Workflows
# workflow-controller (deployed from k8s_resources
# infra-references/argo/argoworkflows/helm, namespace "argo").
#
# Unlike ArgoCD's cplane contexts, Argo Workflows only runs on a small, fixed
# set of legacy "services-*" clusters plus production-cicd - it is NOT
# deployed per numbered dplane cell (0001, 0002, ...). This list is derived
# from k8s_resources/clusters/*/argo/argo{-,}workflows/*-argo-application.yaml
# (verify against that repo if it drifts):
#
#   services-qa            (production_qa, cell 0000 - ~90% of historical firings)
#   services-preprod       (preprod)
#   services-production-big
#   services-production-de
#   production-cicd        (cicd, cell "none")
#
# Usage:
#   scripts/resolve-contexts.sh --clusters "services-qa production-cicd"
#   scripts/resolve-contexts.sh                # all known clusters
#
# Prints one resolved kube-context substring per line. Callers should match
# these substrings against `kubectl config get-contexts -o name` since exact
# context strings (ARNs / cluster names) vary by kubeconfig.
set -euo pipefail

KNOWN_CLUSTERS=(
  "services-qa"
  "services-preprod"
  "services-production-big"
  "services-production-de"
  "production-cicd"
)

CLUSTERS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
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

if [[ -z "$CLUSTERS" ]]; then
  printf '%s\n' "${KNOWN_CLUSTERS[@]}"
  exit 0
fi

for requested in $CLUSTERS; do
  match_found=0
  for known in "${KNOWN_CLUSTERS[@]}"; do
    if [[ "$known" == "$requested" ]]; then
      echo "$known"
      match_found=1
      break
    fi
  done
  if [[ "$match_found" -eq 0 ]]; then
    echo "Warning: '$requested' is not a known Argo Workflows cluster (known: ${KNOWN_CLUSTERS[*]})" >&2
  fi
done
