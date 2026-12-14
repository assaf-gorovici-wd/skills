#!/usr/bin/env bash
# Live in-cluster DNS resolution test: launches a throwaway debug Pod
# (`kubectl run --rm`) that runs `nslookup` against the in-cluster kube-dns
# Service and an external name, then deletes itself. This is a functional
# check that complements coredns-pod-health.sh - a pod can report Ready=true
# while still failing to resolve (see CoreDNSReadyButUnhealthyForward in
# references/alert-response.md), so a live query is the only way to confirm
# resolution actually works end-to-end from a workload's point of view.
#
# Usage:
#   scripts/coredns-resolution-test.sh --context <kube-context> --output <path/to/resolution_health.json> \
#     [--namespace default] [--image busybox:1.36] [--target kubernetes.default]
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="default"
IMAGE="busybox:1.36"
IN_CLUSTER_TARGET="kubernetes.default.svc.cluster.local"
EXTERNAL_TARGET="hiredscore.com"
TIMEOUT_SECONDS=45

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
    --image)
      IMAGE="${2:-}"
      shift 2
      ;;
    --target)
      IN_CLUSTER_TARGET="${2:-}"
      shift 2
      ;;
    --external-target)
      EXTERNAL_TARGET="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/resolution_health.json> [--namespace ns] [--image img] [--target name] [--external-target name]" >&2
  exit 2
fi

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

POD_NAME="coredns-resolution-test-$(date +%s)-$RANDOM"

run_lookup() {
  local target="$1"
  kubectl --context "$CONTEXT" -n "$NAMESPACE" run "$POD_NAME" --rm -i --restart=Never \
    --image="$IMAGE" --quiet --pod-running-timeout="${TIMEOUT_SECONDS}s" \
    -- nslookup "$target" 2>&1
}

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"; kubectl --context "$CONTEXT" -n "$NAMESPACE" delete pod "$POD_NAME" --ignore-not-found --wait=false >/dev/null 2>&1 || true' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  jq --argjson n "$1" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

IN_CLUSTER_OUT="$(run_lookup "$IN_CLUSTER_TARGET" || true)"
if echo "$IN_CLUSTER_OUT" | grep -qi "server can't find\|SERVFAIL\|connection timed out\|no servers could be reached"; then
  FINDING=$(jq -n --arg target "$IN_CLUSTER_TARGET" --arg ev "$IN_CLUSTER_OUT" \
    '{priority:"P0", object:$target, kind:"DNSQuery", reason:"in-cluster Service DNS resolution failed from a live nslookup - workloads calling other Services by name cannot resolve them", evidence:$ev, remediation:"correlate with coredns-pod-health.sh findings for this context; if the Deployment/pods look healthy, check the kube-dns Service endpoints (kubectl -n kube-system get endpoints kube-dns) and NetworkPolicy/security-group rules on port 53"}')
  add_finding "$FINDING"
elif [[ -z "$IN_CLUSTER_OUT" ]]; then
  FINDING=$(jq -n --arg target "$IN_CLUSTER_TARGET" \
    '{priority:"P1", object:$target, kind:"DNSQuery", reason:"resolution-test pod produced no output - kubectl run may have failed to schedule/pull the debug image rather than a DNS failure", evidence:"empty output from kubectl run --rm nslookup", remediation:"retry with a different --image if the default busybox image cannot be pulled; check node capacity/ImagePullBackOff separately from DNS health"}')
  add_finding "$FINDING"
fi

EXTERNAL_OUT="$(run_lookup "$EXTERNAL_TARGET" || true)"
if echo "$EXTERNAL_OUT" | grep -qi "server can't find\|SERVFAIL\|connection timed out\|no servers could be reached"; then
  FINDING=$(jq -n --arg target "$EXTERNAL_TARGET" --arg ev "$EXTERNAL_OUT" \
    '{priority:"P1", object:$target, kind:"DNSQuery", reason:"external/upstream DNS resolution failed from a live nslookup, while in-cluster Service resolution may still work - points at the forward plugin / upstream resolver rather than CoreDNS itself being fully down (matches CoreDNSForwardLatencyHigh / CoreDNSForwardHealthcheckFailureCount)", evidence:$ev, remediation:"check VPC DNS / upstream resolver reachability and the Corefile forward block; if only specific pods fail, treat as a per-pod networking issue (stuck conntrack, ENI SG mismatch) and delete that coredns pod"}')
  add_finding "$FINDING"
fi

FINDINGS="$(cat "$FINDINGS_TMP")"
P0_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P0")] | length')"
P1_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P1")] | length')"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --arg in_cluster_target "$IN_CLUSTER_TARGET" \
  --arg external_target "$EXTERNAL_TARGET" \
  --argjson findings "$FINDINGS" \
  --argjson p0 "$P0_COUNT" --argjson p1 "$P1_COUNT" \
  '{
    cluster: $cluster,
    sub_check: "resolution_health",
    generated_at: $ts,
    targets: {in_cluster: $in_cluster_target, external: $external_target},
    findings: $findings,
    counts: {P0: $p0, P1: $p1, P2: 0, P3: 0}
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
