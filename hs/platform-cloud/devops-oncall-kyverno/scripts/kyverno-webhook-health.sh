#!/usr/bin/env bash
# Deterministic audit of Kyverno's ValidatingWebhookConfigurations and
# MutatingWebhookConfigurations on a single kube-context: checks that each
# kyverno-owned webhook has a `failurePolicy`, endpoints behind its backing
# Service, and (informationally) flags the exact blast radius when
# failurePolicy=Fail (the default here - Kyverno's `forceFailurePolicyIgnore`
# feature is off in helm/values.yaml, and the enforce-argocd-deploy-policy.yaml
# ClusterPolicy sets `failurePolicy: Fail` explicitly).
#
# This does NOT decide whether the webhook is "down" by itself - pair with
# kyverno-pod-health.sh. A Fail-closed webhook with 0 available backend pods
# is what turns a pod outage into a cluster-wide admission block.
#
# Usage:
#   scripts/kyverno-webhook-health.sh --context <kube-context> --output <path/to/webhook_health.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="kyverno"
NAME_FILTER="kyverno"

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
    --namespace)
      NAMESPACE="${2:-}"
      shift 2
      ;;
    --name-filter)
      NAME_FILTER="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/webhook_health.json>" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  jq --argjson n "$1" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

VWC_RAW="$(kubectl --context "$CONTEXT" get validatingwebhookconfigurations -o json 2>&1)" || {
  FINDING=$(jq -n --arg ev "$VWC_RAW" \
    '{priority:"P0", object:"validatingwebhookconfigurations", kind:"ValidatingWebhookConfiguration", reason:"kubectl error listing ValidatingWebhookConfigurations (cluster-scoped)", evidence:$ev, remediation:"verify kube-context auth has cluster-scoped read access; if the API server itself is unreachable this is a broader outage"}')
  add_finding "$FINDING"
  VWC_RAW='{"items":[]}'
}
MWC_RAW="$(kubectl --context "$CONTEXT" get mutatingwebhookconfigurations -o json 2>&1)" || {
  FINDING=$(jq -n --arg ev "$MWC_RAW" \
    '{priority:"P0", object:"mutatingwebhookconfigurations", kind:"MutatingWebhookConfiguration", reason:"kubectl error listing MutatingWebhookConfigurations (cluster-scoped)", evidence:$ev, remediation:"verify kube-context auth has cluster-scoped read access"}')
  add_finding "$FINDING"
  MWC_RAW='{"items":[]}'
}

# Filter to kyverno-owned webhook configs by name (upstream chart names them
# kyverno-*-{validating,mutating}-webhook-cfg, e.g. kyverno-resource-validating-webhook-cfg,
# kyverno-policy-validating-webhook-cfg, kyverno-resource-mutating-webhook-cfg).
KYVERNO_VWC="$(echo "$VWC_RAW" | jq --arg f "$NAME_FILTER" '[.items[] | select(.metadata.name | test($f))]')"
KYVERNO_MWC="$(echo "$MWC_RAW" | jq --arg f "$NAME_FILTER" '[.items[] | select(.metadata.name | test($f))]')"

TOTAL_CFG="$(echo "$KYVERNO_VWC $KYVERNO_MWC" | jq -s 'add | length')"
if [[ "$TOTAL_CFG" -eq 0 ]]; then
  FINDING=$(jq -n --arg f "$NAME_FILTER" \
    '{priority:"P0", object:"kyverno webhookconfigurations", kind:"WebhookConfiguration", reason:"no ValidatingWebhookConfiguration or MutatingWebhookConfiguration matching the kyverno name filter was found cluster-wide", evidence:("name filter=" + $f + " matched 0 configs"), remediation:"Kyverno registers its webhook configs dynamically on startup (autoUpdateWebhooks) - 0 configs usually means the admission-controller has never successfully started, or the webhooksCleanup job removed them and the controller has not re-registered; check kyverno-pod-health.sh output first"}')
  add_finding "$FINDING"
fi

check_webhook_group() {
  local CFG_JSON="$1"
  local KIND="$2"
  echo "$CFG_JSON" | jq -c '.[]' | while read -r cfg; do
    CFG_NAME="$(echo "$cfg" | jq -r '.metadata.name')"
    echo "$cfg" | jq -c '.webhooks[]?' | while read -r wh; do
      WH_NAME="$(echo "$wh" | jq -r '.name')"
      FAIL_POLICY="$(echo "$wh" | jq -r '.failurePolicy // "Fail"')"
      SVC_NAME="$(echo "$wh" | jq -r '.clientConfig.service.name // "none"')"
      SVC_NS="$(echo "$wh" | jq -r '.clientConfig.service.namespace // "'"$NAMESPACE"'"')"

      if [[ "$SVC_NAME" != "none" ]]; then
        ENDPOINTS_RAW="$(kubectl --context "$CONTEXT" -n "$SVC_NS" get endpoints "$SVC_NAME" -o json 2>&1)" || ENDPOINTS_RAW=""
        READY_ADDR_COUNT=0
        if [[ -n "$ENDPOINTS_RAW" ]]; then
          READY_ADDR_COUNT="$(echo "$ENDPOINTS_RAW" | jq '[.subsets[]?.addresses[]?] | length' 2>/dev/null || echo 0)"
        fi

        if [[ "$READY_ADDR_COUNT" -eq 0 ]]; then
          SEVERITY="P0"
          if [[ "$FAIL_POLICY" == "Ignore" ]]; then
            SEVERITY="P1"
          fi
          FINDING=$(jq -n --arg cfg "$CFG_NAME" --arg wh "$WH_NAME" --arg kind "$KIND" --arg fp "$FAIL_POLICY" --arg svc "$SVC_NS/$SVC_NAME" --arg sev "$SEVERITY" \
            '{priority:$sev, object:$cfg, kind:$kind, reason:("webhook " + $wh + " backing Service " + $svc + " has 0 ready endpoints - admission calls to this webhook will time out"), evidence:("failurePolicy=" + $fp + " service=" + $svc + " ready_endpoints=0"), remediation:(if $fp == "Fail" then "failurePolicy=Fail means ALL matched admission requests are now BLOCKED cluster-wide until the backend Service has ready endpoints again - treat as P0 outage, check kyverno-pod-health.sh for the root cause" else "failurePolicy=Ignore means admission requests bypass this webhook silently (policies not enforced) - lower urgency but still needs the backend restored" end)}')
          add_finding "$FINDING"
        fi
      fi

      if [[ "$FAIL_POLICY" == "Fail" ]]; then
        FINDING=$(jq -n --arg cfg "$CFG_NAME" --arg wh "$WH_NAME" --arg kind "$KIND" \
          '{priority:"P3", object:$cfg, kind:$kind, reason:("webhook " + $wh + " runs failurePolicy=Fail (fail-closed) - informational, this IS the expected/intended HiredScore configuration"), evidence:"failurePolicy=Fail", remediation:"no action - documents blast radius for references/alert-response.md; if this ever flips to Ignore unexpectedly, policies silently stop being enforced instead of blocking traffic"}')
        add_finding "$FINDING"
      fi
    done
  done
}

check_webhook_group "$KYVERNO_VWC" "ValidatingWebhookConfiguration"
check_webhook_group "$KYVERNO_MWC" "MutatingWebhookConfiguration"

FINDINGS="$(cat "$FINDINGS_TMP")"
P0_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P0")] | length')"
P1_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P1")] | length')"
P2_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P2")] | length')"
P3_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P3")] | length')"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  --argjson p0 "$P0_COUNT" --argjson p1 "$P1_COUNT" --argjson p2 "$P2_COUNT" --argjson p3 "$P3_COUNT" \
  '{
    cluster: $cluster,
    sub_check: "webhook_health",
    generated_at: $ts,
    findings: $findings,
    counts: {P0: $p0, P1: $p1, P2: $p2, P3: $p3}
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
