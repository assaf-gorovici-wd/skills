#!/usr/bin/env bash
# Resolve REGION and/or CELLS inputs into a list of kubectl contexts for the
# dplane cell clusters that run the per-cell `vmalertmanager-victoria-metrics`
# HA cluster (namespace `victoria-metrics`). Unlike ArgoCD (cplane-only), the
# Alertmanager cluster this skill checks lives on EVERY dplane cell, so there
# is no single "cplane" substring to filter on here.
#
# Usage:
#   scripts/resolve-cell-contexts.sh [--region <region>] [--cells "<cell1> <cell2> ..."]
#
# - No args: every context whose name looks like an environment-cell pair
#   (production-XXXX / preprod-XXXX / dev-XXXX), i.e. NOT cplane-*/services-*.
# - --region eu-central-1: cell contexts whose name/ARN contains that region
#   (only works if your kubeconfig context names embed the region, e.g. via
#   full EKS ARNs like arn:aws:eks:eu-central-1:<acct>:cluster/production-0007;
#   short-named contexts without the region will need --cells instead).
# - --cells "production-0007 preprod-0006": exact/substring match on cell name.
#
# ASSUMPTION (not verified against a live cluster — confirm and adjust if your
# kubeconfig uses different context naming): dplane cell contexts are named
# after the cell/cluster itself (short name) OR as full EKS ARNs ending in
# `/<cell-name>`, e.g. `production-0007` or
# `arn:aws:eks:eu-central-1:992382387429:cluster/production-0007`. Both forms
# are matched by the substring grep below.
#
# Prints one resolved context per line to stdout. Exits non-zero with a clear
# message on stderr if kubectl is unavailable or no contexts match.
set -euo pipefail

REGION=""
CELLS=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region)
      REGION="${2:-}"
      shift 2
      ;;
    --cells)
      CELLS="${2:-}"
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

# Cell clusters are named <env>-<4-digit-cell> (e.g. production-0007,
# preprod-0006, dev-0002) or <env>-shared-<region>. Exclude cplane-*/
# services-* legacy clusters, which do not run a dplane victoria-metrics
# release with its own vmalertmanager cluster.
CELL_CONTEXTS="$(echo "$ALL_CONTEXTS" | grep -Ei '(production|preprod|dev)-([0-9]{4}|shared)' | grep -vi 'cplane' || true)"
if [[ -z "$CELL_CONTEXTS" ]]; then
  echo "No dplane cell contexts found in kubeconfig (expected names like production-0007)" >&2
  exit 1
fi

RESULT="$CELL_CONTEXTS"

if [[ -n "$CELLS" ]]; then
  MATCHED=""
  for token in $CELLS; do
    HIT="$(echo "$RESULT" | grep -i -- "$token" || true)"
    if [[ -z "$HIT" ]]; then
      echo "Warning: no cell context matched token '$token'" >&2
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
  echo "No cell contexts matched the given REGION/CELLS filter" >&2
  exit 1
fi

echo "$RESULT" | sed '/^$/d' | sort -u
