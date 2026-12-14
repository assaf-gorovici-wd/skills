#!/usr/bin/env bash
# Deterministic audit of the CoreDNS Deployment + pods on a single kube-context.
# Mirrors the CoreDNSDown VictoriaMetrics alert (see references/alert-response.md
# for the exact PromQL each check maps to):
#
#   CoreDNSDown   absent(up{job="core-dns"} == 1)
#
# Also does a best-effort SERVFAIL-ratio snapshot per pod by curling each pod's
# :9153/metrics endpoint twice (~5s apart) via `kubectl exec` and diffing the
# coredns_dns_responses_total counters - a rough proxy for CoreDNSErrorsHigh /
# CoreDNSPodSERVFAILRateHigh (which use rate() over 5m in production) since this
# is meant for a quick oncall snapshot, not a precise rate.
#
# Usage:
#   scripts/coredns-pod-health.sh --context <kube-context> --output <path/to/pod_health.json>
set -euo pipefail

CONTEXT=""
OUTPUT=""
NAMESPACE="kube-system"
DEPLOYMENT="coredns"
LABEL_SELECTOR="k8s-app=kube-dns"
SKIP_METRICS=0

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
    --deployment)
      DEPLOYMENT="${2:-}"
      shift 2
      ;;
    --label-selector)
      LABEL_SELECTOR="${2:-}"
      shift 2
      ;;
    --skip-metrics)
      SKIP_METRICS=1
      shift 1
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --context <kube-context> --output <path/to/pod_health.json> [--skip-metrics]" >&2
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

# --- Deployment-level check (CoreDNSDown equivalent: is the target present at all?) ---
DEPLOY_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get deployment "$DEPLOYMENT" -o json 2>&1)" || {
  jq -n --arg dep "$DEPLOYMENT" --arg ev "$DEPLOY_RAW" \
    '{priority:"P0", object:$dep, kind:"Deployment", reason:"coredns Deployment not found or unreachable (CoreDNSDown-equivalent: absent(up{job=\"core-dns\"} == 1))", evidence:$ev, remediation:"verify the EKS coredns addon is installed and not stuck updating; check the cluster-addons Terragrunt module and EKS console addon status"}' \
    | while read -r x; do add_finding "$x"; done
  DEPLOY_MISSING=1
}
DEPLOY_MISSING="${DEPLOY_MISSING:-0}"

DESIRED=0
AVAILABLE=0
READY=0
if [[ "$DEPLOY_MISSING" -eq 0 ]]; then
  DESIRED="$(echo "$DEPLOY_RAW" | jq -r '.spec.replicas // 0')"
  AVAILABLE="$(echo "$DEPLOY_RAW" | jq -r '.status.availableReplicas // 0')"
  READY="$(echo "$DEPLOY_RAW" | jq -r '.status.readyReplicas // 0')"

  if [[ "$AVAILABLE" -eq 0 ]]; then
    FINDING=$(jq -n --arg dep "$DEPLOYMENT" --arg ev "desired=$DESIRED available=$AVAILABLE ready=$READY" \
      '{priority:"P0", object:$dep, kind:"Deployment", reason:"zero Available replicas - the kube-dns Service has no healthy backend, all in-cluster DNS resolution is down (CoreDNSDown-equivalent)", evidence:$ev, remediation:"cluster-wide DNS outage - every workload doing service-name resolution will fail; check pod events immediately"}')
    add_finding "$FINDING"
  elif [[ "$AVAILABLE" -lt "$DESIRED" ]]; then
    FINDING=$(jq -n --arg dep "$DEPLOYMENT" --arg ev "desired=$DESIRED available=$AVAILABLE ready=$READY" \
      '{priority:"P1", object:$dep, kind:"Deployment", reason:"fewer Available replicas than desired - reduced DNS serving capacity/HA margin (cluster-proportional-autoscaler may be resizing this)", evidence:$ev, remediation:"check the non-ready pod(s) individually (CrashLoopBackOff/OOMKilled/Pending below); remaining replicas keep serving via the kube-dns Service endpoint set"}')
    add_finding "$FINDING"
  fi
fi

# --- Pod-level checks ---
PODS_RAW="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l "$LABEL_SELECTOR" -o json 2>&1)" || {
  FINDING=$(jq -n --arg ns "$NAMESPACE" --arg ev "$PODS_RAW" \
    '{priority:"P0", object:"coredns", kind:"Pod", reason:"kubectl error listing coredns pods", evidence:$ev, remediation:"verify kube-context auth and kube-system namespace access - if pods cannot even be listed, treat as an outage"}')
  add_finding "$FINDING"
  PODS_RAW='{"items":[]}'
}

POD_COUNT="$(echo "$PODS_RAW" | jq '.items | length')"

if [[ "$POD_COUNT" -eq 0 && "$DEPLOY_MISSING" -eq 0 ]]; then
  FINDING=$(jq -n --arg sel "$LABEL_SELECTOR" --arg ns "$NAMESPACE" \
    '{priority:"P0", object:"coredns", kind:"Pod", reason:"no coredns pods found matching label selector", evidence:("0 pods returned for " + $sel + " in namespace " + $ns), remediation:"verify the Deployment is not scaled to 0 and pods are not stuck Pending/Evicted; check ReplicaSet events"}')
  add_finding "$FINDING"
fi

if [[ "$POD_COUNT" -gt 0 ]]; then
  echo "$PODS_RAW" | jq -c '.items[]' | while read -r pod; do
    POD_NAME="$(echo "$pod" | jq -r '.metadata.name')"
    PHASE="$(echo "$pod" | jq -r '.status.phase // "Unknown"')"

    READY_COND="$(echo "$pod" | jq -r '[(.status.conditions // [])[] | select(.type=="Ready")][0].status // "Unknown"')"
    if [[ "$READY_COND" != "True" ]]; then
      REASON_DETAIL="$(echo "$pod" | jq -r '
        [(.status.conditions // [])[] | select(.type=="Ready") | (.reason // "") + ": " + (.message // "")] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "phase=$PHASE ready=$READY_COND ${REASON_DETAIL:-no additional condition detail}" \
        '{priority:"P1", object:$pod, kind:"Pod", reason:"coredns pod not Ready - the ready plugin does not probe upstream, so a Ready pod can still serve SERVFAIL (see references/alert-response.md); a non-Ready pod is removed from the kube-dns Service endpoint set, reducing capacity", evidence:$ev, remediation:"kubectl -n kube-system describe pod " + $pod + " for readiness-probe/container-status detail"}')
      echo "$FINDING"
    fi

    CRASH_INFO="$(echo "$pod" | jq -r '
      [(.status.containerStatuses // [])[]
        | select((.state.waiting.reason // "" | test("CrashLoopBackOff")) or (.restartCount // 0) > 3)
        | "container=" + .name + " restarts=" + (.restartCount|tostring) + " waiting_reason=" + (.state.waiting.reason // "none")
      ] | join("; ")
    ')"
    if [[ -n "$CRASH_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$CRASH_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"coredns pod restarting repeatedly / CrashLoopBackOff", evidence:$ev, remediation:"kubectl -n kube-system logs --previous <pod> for the fatal/panic line (matches CoreDNSPanicRate: rate(coredns_panics_total[5m]) > 0); check recent Corefile/ConfigMap changes"}')
      echo "$FINDING"
    fi

    OOM_INFO="$(echo "$pod" | jq -r '
      [(.status.containerStatuses // [])[]
        | select((.state.terminated.reason // "" | test("OOMKilled")) or (.lastState.terminated.reason // "" | test("OOMKilled")))
        | "container=" + .name + " reason=OOMKilled exitCode=" + ((.state.terminated.exitCode // .lastState.terminated.exitCode // 0)|tostring)
      ] | join("; ")
    ')"
    if [[ -n "$OOM_INFO" ]]; then
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "$OOM_INFO" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"coredns container OOMKilled", evidence:$ev, remediation:"raise the coredns Deployment memory limit or reduce cache size (Corefile cache plugin); check for a query-volume spike"}')
      echo "$FINDING"
    fi

    if [[ "$PHASE" == "Pending" ]]; then
      SCHED_INFO="$(echo "$pod" | jq -r '
        [(.status.conditions // [])[] | select(.type=="PodScheduled" and .status=="False") | (.reason // "") + ": " + (.message // "")] | join("; ")
      ')"
      FINDING=$(jq -n --arg pod "$POD_NAME" --arg ev "${SCHED_INFO:-phase=Pending, no PodScheduled=False condition detail available}" \
        '{priority:"P0", object:$pod, kind:"Pod", reason:"coredns pod Pending/unschedulable (resource starvation)", evidence:$ev, remediation:"check node capacity/taints via kubectl describe pod; verify cluster autoscaler/Karpenter has headroom in kube-system"}')
      echo "$FINDING"
    fi
  done | while read -r line; do
    [[ -n "$line" ]] && add_finding "$line"
  done

  if [[ "$SKIP_METRICS" -eq 0 ]] && command -v curl >/dev/null 2>&1; then
    echo "$PODS_RAW" | jq -r '.items[] | select(.status.phase=="Running") | .metadata.name' | while read -r pod; do
      SAMPLE1="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$pod" -c coredns -- wget -qO- http://localhost:9153/metrics 2>/dev/null || true)"
      if [[ -z "$SAMPLE1" ]]; then
        continue
      fi
      sleep 5
      SAMPLE2="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$pod" -c coredns -- wget -qO- http://localhost:9153/metrics 2>/dev/null || true)"
      [[ -z "$SAMPLE2" ]] && continue

      TOTAL1="$(echo "$SAMPLE1" | awk '/^coredns_dns_responses_total\{/{sum+=$NF} END{print sum+0}')"
      SERVFAIL1="$(echo "$SAMPLE1" | awk '/^coredns_dns_responses_total\{.*rcode="SERVFAIL"/{sum+=$NF} END{print sum+0}')"
      TOTAL2="$(echo "$SAMPLE2" | awk '/^coredns_dns_responses_total\{/{sum+=$NF} END{print sum+0}')"
      SERVFAIL2="$(echo "$SAMPLE2" | awk '/^coredns_dns_responses_total\{.*rcode="SERVFAIL"/{sum+=$NF} END{print sum+0}')"

      D_TOTAL=$(( ${TOTAL2%.*} - ${TOTAL1%.*} ))
      D_SERVFAIL=$(( ${SERVFAIL2%.*} - ${SERVFAIL1%.*} ))
      if [[ "$D_TOTAL" -gt 0 ]]; then
        RATIO=$(awk -v s="$D_SERVFAIL" -v t="$D_TOTAL" 'BEGIN{printf "%.4f", s/t}')
        ABOVE_THRESHOLD=$(awk -v r="$RATIO" 'BEGIN{print (r > 0.03) ? 1 : 0}')
        if [[ "$ABOVE_THRESHOLD" -eq 1 ]]; then
          SEV="P1"
          ABOVE_HIGH=$(awk -v r="$RATIO" 'BEGIN{print (r > 0.05) ? 1 : 0}')
          [[ "$ABOVE_HIGH" -eq 1 ]] && SEV="P0"
          FINDING=$(jq -n --arg pod "$pod" --arg ev "servfail_delta=$D_SERVFAIL total_delta=$D_TOTAL ratio=$RATIO (5s snapshot)" --arg sev "$SEV" \
            '{priority:$sev, object:$pod, kind:"Pod", reason:"elevated SERVFAIL ratio on a 5s metrics snapshot (proxy for CoreDNSErrorsHigh / CoreDNSPodSERVFAILRateHigh, which use rate() over 5m in production - re-check with a longer window before paging on this alone)", evidence:$ev, remediation:"if the Ready condition is also True, this matches the CoreDNSReadyButUnhealthyForward readiness-gap failure mode - kubectl -n kube-system delete pod " + $pod + " to remove it from the Service endpoint set; 28+ other replicas continue serving"}')
          add_finding "$FINDING"
        fi
      fi
    done
  fi
fi

FINDINGS="$(cat "$FINDINGS_TMP")"
P0_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P0")] | length')"
P1_COUNT="$(echo "$FINDINGS" | jq '[.[] | select(.priority=="P1")] | length')"

jq -n \
  --arg cluster "$CONTEXT" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson findings "$FINDINGS" \
  --argjson desired "${DESIRED:-0}" \
  --argjson available "${AVAILABLE:-0}" \
  --argjson ready "${READY:-0}" \
  --argjson p0 "$P0_COUNT" \
  --argjson p1 "$P1_COUNT" \
  '{
    cluster: $cluster,
    sub_check: "pod_health",
    generated_at: $ts,
    deployment: {name: "coredns", namespace: "kube-system", desired: $desired, available: $available, ready: $ready},
    findings: $findings,
    counts: {P0: $p0, P1: $p1, P2: 0, P3: 0}
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
