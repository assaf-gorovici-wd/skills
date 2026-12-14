#!/usr/bin/env bash
# Deterministic RCA over the problem Applications found by app-explore.sh.
# Classifies each finding into P2/P3 per the fixed rules below and writes a
# strict JSON document to the given output path. Never guesses: every
# classification is derived from an explicit field match against kubectl/jq
# output.
#
# Classification rules (fixed, in this priority order per finding):
#   1. Kyverno (or other) mutating admission webhook diff on image metadata
#      -> P3 (expected/cosmetic, informational only)
#   2. Underlying Kubernetes resource not Ready/Healthy/Synced -> P2
#   3. Target Git branch/tag deleted or missing (ComparisonError referencing
#      a missing ref/repo) -> P2
#
# Parent-app handling: Applications matched as app-of-apps-* / *-appsets
# parents are NOT diagnosed directly (their own OutOfSync/Unhealthy status is
# a symptom, not a root cause) - only their failing children, which already
# appear as independent entries from app-explore.sh, are diagnosed.
#
# Usage:
#   scripts/app-rca.sh --context <kube-context> --output <path/to/app_health.json>
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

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
  echo "Usage: $0 --context <kube-context> --output <path/to/app_health.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

PROBLEM_APPS="$(bash "$SCRIPT_DIR/app-explore.sh" --context "$CONTEXT" 2>/dev/null || echo '[]')"
if [[ -z "$PROBLEM_APPS" ]]; then
  PROBLEM_APPS='[]'
fi

APP_COUNT="$(echo "$PROBLEM_APPS" | jq 'length')"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

if [[ "$APP_COUNT" -gt 0 ]]; then
  echo "$PROBLEM_APPS" | jq -c '.[]' | while read -r app; do
    NAME="$(echo "$app" | jq -r '.name')"
    IS_PARENT="$(echo "$app" | jq -r '.is_parent')"

    if [[ "$IS_PARENT" == "true" ]]; then
      # Parent wrapper: record a low-noise informational note only; do not
      # classify it as a root-cause finding. Its children are diagnosed as
      # their own independent entries below.
      NOTE=$(jq -n --arg name "$NAME" \
        '{priority:"P3", object:$name, kind:"Application", reason:"app-of-apps/appset parent is OutOfSync/Unhealthy - see child Applications for root cause", evidence:"parent wrapper status only, not diagnosed directly", remediation:"inspect failing child Applications individually"}')
      jq --argjson n "$NOTE" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
      continue
    fi

    DETAIL="$(kubectl --context "$CONTEXT" -n argocd get application "$NAME" -o json 2>/dev/null || echo '{}')"

    # Rule 1: Kyverno / mutating-webhook-only diff -> P3.
    KYVERNO_DIFF="$(echo "$DETAIL" | jq -r '
      [
        (.status.conditions // [])[]?
        | select(.message // "" | test("kyverno"; "i"))
        | .message
      ] | join("; ")
    ')"
    IMAGE_ONLY_DIFF="$(echo "$app" | jq -r '
      [ .resources[]? | select(.status != "Synced") ] as $r
      | if ($r | length) > 0 then "true" else "false" end
    ')"

    # Rule 3: missing/deleted Git branch/tag -> P2.
    COMPARISON_ERROR="$(echo "$DETAIL" | jq -r '
      [
        (.status.conditions // [])[]?
        | select(.type == "ComparisonError")
        | select(.message // "" | test("reference not found|couldn.t find remote ref|repository not found|remote ref .* not found"; "i"))
        | .message
      ] | join("; ")
    ')"

    # Rule 2: underlying resource not Ready -> P2 (from app-explore.sh resources[]).
    UNHEALTHY_RESOURCES="$(echo "$app" | jq -c '.resources // []')"
    UNHEALTHY_COUNT="$(echo "$UNHEALTHY_RESOURCES" | jq 'length')"

    if [[ -n "$KYVERNO_DIFF" ]]; then
      FINDING=$(jq -n --arg name "$NAME" --arg ev "$KYVERNO_DIFF" \
        '{priority:"P3", object:$name, kind:"Application", reason:"mutating admission webhook (kyverno) patches live resources, causing expected OutOfSync diff", evidence:$ev, remediation:"none required - confirm diff is limited to webhook-injected fields (image digest/labels)"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi

    if [[ -n "$COMPARISON_ERROR" ]]; then
      FINDING=$(jq -n --arg name "$NAME" --arg ev "$COMPARISON_ERROR" --arg repo "$(echo "$app" | jq -r '.repo_url')" --arg rev "$(echo "$app" | jq -r '.target_revision')" \
        '{priority:"P2", object:$name, kind:"Application", reason:"target Git branch/tag missing or repository unreachable", evidence:$ev, remediation:("verify branch/tag \"" + $rev + "\" still exists in " + $repo + ", or repoint the Application source")}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi

    if [[ "$UNHEALTHY_COUNT" -gt 0 && -z "$KYVERNO_DIFF" && -z "$COMPARISON_ERROR" ]]; then
      FINDING=$(jq -n --arg name "$NAME" --argjson res "$UNHEALTHY_RESOURCES" \
        '{priority:"P2", object:$name, kind:"Application", reason:"underlying Kubernetes resource(s) not Ready/Healthy/Synced", evidence:($res | tostring), remediation:"describe the listed resource(s) directly in their target namespace to find the underlying pod/controller error"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi

    # No explicit rule matched but app is still flagged by app-explore.sh:
    # write a generic P2 so nothing silently disappears.
    if [[ -z "$KYVERNO_DIFF" && -z "$COMPARISON_ERROR" && "$UNHEALTHY_COUNT" -eq 0 ]]; then
      FINDING=$(jq -n --arg name "$NAME" --arg sync "$(echo "$app" | jq -r '.sync_status')" --arg health "$(echo "$app" | jq -r '.health_status')" --arg msg "$(echo "$app" | jq -r '.health_message')" \
        '{priority:"P2", object:$name, kind:"Application", reason:"OutOfSync/Unhealthy without a matched deterministic rule (kyverno diff / missing ref / unready resource)", evidence:("sync=" + $sync + " health=" + $health + " message=" + $msg), remediation:"manual inspection required - no automated rule matched"}')
      jq --argjson n "$FINDING" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
    fi
  done
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  '{
    cluster: $cluster,
    sub_skill: "app_health",
    generated_at: $ts,
    findings: $findings,
    counts: {
      P0: 0,
      P1: 0,
      P2: ([$findings[] | select(.priority=="P2")] | length),
      P3: ([$findings[] | select(.priority=="P3")] | length)
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
