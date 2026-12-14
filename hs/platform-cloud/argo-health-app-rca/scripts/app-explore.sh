#!/usr/bin/env bash
# Deterministic exploration: list ArgoCD Applications that are OutOfSync or
# unhealthy for a given kube-context. Emits a JSON array to stdout, one object
# per problem Application, with the raw status fields the RCA script needs.
#
# Usage:
#   scripts/app-explore.sh --context <kube-context>
set -euo pipefail

CONTEXT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)
      CONTEXT="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" ]]; then
  echo "Usage: $0 --context <kube-context>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

RAW="$(kubectl --context "$CONTEXT" -n argocd get applications -o json 2>&1)" || {
  echo "[]"
  echo "kubectl error: $RAW" >&2
  exit 0
}

echo "$RAW" | jq '[
  .items[]
  | select(
      (.status.sync.status // "Unknown") != "Synced"
      or (.status.health.status // "Unknown") != "Healthy"
    )
  | {
      name: .metadata.name,
      namespace: .metadata.namespace,
      is_parent: ((.metadata.name | test("^app-of-apps-|-appsets$")) or (.metadata.labels["argocd.argoproj.io/instance"] // "" | test("appset"))),
      sync_status: (.status.sync.status // "Unknown"),
      health_status: (.status.health.status // "Unknown"),
      health_message: (.status.health.message // ""),
      conditions: (.status.conditions // []),
      resources: [
        (.status.resources // [])[]
        | select(.status != "Synced" or (.health.status // "Healthy") != "Healthy")
        | {kind, name, namespace, status, health: (.health.status // "Unknown")}
      ],
      repo_url: (.spec.source.repoURL // (.spec.sources // [] | .[0].repoURL) // ""),
      target_revision: (.spec.source.targetRevision // (.spec.sources // [] | .[0].targetRevision) // "")
    }
]'
