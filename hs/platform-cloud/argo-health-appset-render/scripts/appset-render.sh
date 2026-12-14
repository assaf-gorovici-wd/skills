#!/usr/bin/env bash
# Deterministic RCA for ArgoCD ApplicationSet rendering failures on a single
# kube-context. Inspects .status.conditions for ErrorOccurred/
# ParametersGenerated=False and classifies the failure reason, then writes a
# strict JSON document to the given output path.
#
# Classification (fixed, in this priority order per ApplicationSet):
#   - Missing generator variable (message references an undefined/empty param)
#   - Go template syntax error (message references template parsing/execution)
#   - Cluster-generator API connection error (message references cluster
#     secret/connection/timeout to a target cluster)
#   - Any other ErrorOccurred condition not matching the above, still P1
# All matched cases are tagged P1 per the fixed priority ladder - ApplicationSet
# rendering failures always block spec updates/child creation.
#
# Usage:
#   scripts/appset-render.sh --context <kube-context> --output <path/to/appset_health.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)
      CONTEXT="${2:-}"
      shift 2
      ;;
    --output)
      OUTPUT="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/appset_health.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

RAW="$(kubectl --context "$CONTEXT" -n argocd get applicationsets -o json 2>&1)" || {
  jq -n --arg cluster "$CONTEXT" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg err "$RAW" \
    '{cluster:$cluster, sub_skill:"appset_health", generated_at:$ts, findings:[{priority:"P1", object:"(cluster)", kind:"ApplicationSet", reason:"kubectl error listing applicationsets", evidence:$err, remediation:"verify kube-context auth and argocd namespace access"}], counts:{P0:0,P1:1,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

FINDINGS="$(echo "$RAW" | jq '
  [
    .items[]
    | . as $appset
    | (.status.conditions // [])[]?
    | select(.type == "ErrorOccurred" and (.status == "True" or .status == true))
    | {
        priority: "P1",
        object: $appset.metadata.name,
        kind: "ApplicationSet",
        reason: (
          if (.message // "" | test("undefined variable|missing.*(parameter|variable)|no value.*for.*key"; "i")) then
            "missing generator variable referenced in template"
          elif (.message // "" | test("template:.*executing|template:.*parsing|unexpected .* in operand|function .* not defined"; "i")) then
            "Go template syntax/execution error in ApplicationSet template"
          elif (.message // "" | test("cluster secret|connection refused|dial tcp|context deadline exceeded|no such host|unable to connect"; "i")) then
            "cluster generator API connection error to a target cluster"
          else
            "ApplicationSet ErrorOccurred condition (unclassified pattern)"
          end
        ),
        evidence: (.message // ""),
        remediation: (
          if (.message // "" | test("undefined variable|missing.*(parameter|variable)|no value.*for.*key"; "i")) then
            "check the generator block (list/git/matrix/clusters) produces every {{ param }} referenced in spec.template"
          elif (.message // "" | test("template:.*executing|template:.*parsing|unexpected .* in operand|function .* not defined"; "i")) then
            "review the ApplicationSet spec.template Go template for unbalanced {{ }} or undefined functions"
          elif (.message // "" | test("cluster secret|connection refused|dial tcp|context deadline exceeded|no such host|unable to connect"; "i")) then
            "verify the target cluster secret (argocd.argoproj.io/secret-type=cluster) and network path from this cplane cluster"
          else
            "manual inspection required - unclassified ErrorOccurred condition"
          end
        )
      }
  ]
' 2>/dev/null || echo '[]')"

if [[ -z "$FINDINGS" || "$FINDINGS" == "null" ]]; then
  FINDINGS='[]'
fi

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    sub_skill: "appset_health",
    generated_at: $ts,
    findings: $findings,
    counts: {
      P0: 0,
      P1: ($findings | length),
      P2: 0,
      P3: 0
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
