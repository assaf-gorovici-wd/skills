#!/usr/bin/env bash
# Deterministic health check for the ExternalDNS controllers on ONE cluster
# context. Checks both:
#   - namespace external-dns     (provider=aws,        job=external-dns)     -> writes DNS to Route53
#   - namespace external-dns-cf  (provider=cloudflare,  job=external-dns-cf) -> writes DNS to Cloudflare
# per k8s_resources/infra-references/external-dns{,-cf}/helm/values.yaml.
#
# Mirrors the production alert rules (k8s_resources/infra-references/external-dns*/helm/values.yaml):
#   ExternalDNSCloudflareNoRecentSync:
#     (time() - max by (cluster) (last_over_time(external_dns_controller_last_sync_timestamp_seconds{job="external-dns-cf"}[15m]))) > 900
#     or absent_over_time(external_dns_controller_last_sync_timestamp_seconds{job="external-dns-cf"}[15m]) == 1
#     for: 5m
#   ExternalDNSRegistryErrors (route53): sum(rate(external_dns_registry_errors_total[1m])) by (cluster) > 0        for: 5m
#   ExternalDNSCloudflareRegistryErrors:  sum(rate(external_dns_registry_errors_total{job="external-dns-cf"}[2m])) by (cluster) > 0  for: 6m
#   ExternalDNS(Cloudflare)SourceErrors:  sum(rate(external_dns_source_errors_total{...}[1m or 2m])) by (cluster) > 0
#
# NOTE (HSDEV-47048): external-dns-cf runs as a SINGLE replica and Karpenter
# consolidation (WhenEmptyOrUnderutilized, consolidateAfter=1m) evicts it
# frequently. Per-pod sync-age gaps up to ~640-900s during a reschedule are
# NORMAL and self-heal within minutes -- only a smoothed (last_over_time/15m)
# age > 900s, or a pod stuck NOT Running, is a genuine incident. This script
# encodes that nuance in its severity classification (see below).
#
# Usage:
#   scripts/check-external-dns.sh <kube-context> <output-dir>
#
# Writes <output-dir>/external_dns_health.json (always, even on partial failure)
# with shape:
#   {
#     "context": "...", "cluster": "...", "checkedAt": "<ISO8601>",
#     "findings": [ { "priority": "P0|P1|P2|P3", "controller": "external-dns|external-dns-cf",
#                     "object": "pod/... or deployment/...", "reason": "...", "evidence": "..." } ],
#     "counts": { "P0": n, "P1": n, "P2": n, "P3": n }
#   }
#
# Assumptions (best-effort, not verified against a live cluster in this
# session -- adjust if your environment differs):
#   - Metrics are exposed on container port 7979 at path /metrics (external-dns
#     chart default -- see infra-references/external-dns*/helm/values.yaml
#     serviceMonitor.interval; the chart does not override --metrics-address).
#   - Deployment name == namespace == "external-dns" or "external-dns-cf"
#     (fullnameOverride/nameOverride set to that in values.yaml).
set -uo pipefail

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <kube-context> <output-dir>" >&2
  exit 2
fi

CTX="$1"
OUT_DIR="$2"
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/external_dns_health.json"

if ! command -v kubectl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "kubectl and jq are required" >&2
  jq -n --arg ctx "$CTX" '{context:$ctx, cluster:"unknown", checkedAt:(now|todate), findings:[{priority:"P1",controller:"n/a",object:"n/a",reason:"missing kubectl/jq on runner",evidence:"tooling unavailable"}], counts:{P0:0,P1:1,P2:0,P3:0}}' > "$OUT_FILE" 2>/dev/null || true
  exit 1
fi

CLUSTER_NAME="$(echo "$CTX" | sed -E 's#^arn:aws:eks:[^:]+:[^:]+:cluster/##')"
NOW_EPOCH="$(date +%s)"
FINDINGS=()

add_finding() {
  local priority="$1" controller="$2" object="$3" reason="$4" evidence="$5"
  FINDINGS+=("$(jq -n --arg p "$priority" --arg c "$controller" --arg o "$object" --arg r "$reason" --arg e "$evidence" \
    '{priority:$p, controller:$c, object:$o, reason:$r, evidence:$e}')")
}

check_controller() {
  local ns="$1" job="$2"
  local kc=(kubectl --context "$CTX" -n "$ns")

  local pods_json
  pods_json="$("${kc[@]}" get pods -l "app.kubernetes.io/name=${ns}" -o json 2>/dev/null || echo '{"items":[]}')"
  local pod_count
  pod_count="$(echo "$pods_json" | jq '.items | length')"

  if [[ "$pod_count" -eq 0 ]]; then
    add_finding "P0" "$ns" "deployment/${ns}" "no pods found for controller (label app.kubernetes.io/name=${ns})" \
      "namespace ${ns} on ${CLUSTER_NAME} has 0 matching pods -- controller is down or label selector changed"
    return
  fi

  # --- Pod-level status: CrashLoopBackOff / OOMKilled / not Running -> P0
  local bad_pods
  bad_pods="$(echo "$pods_json" | jq -r '
    .items[] |
    select(
      (.status.phase != "Running") or
      ((.status.containerStatuses // [])[] | .restartCount > 3) or
      ((.status.containerStatuses // [])[] | (.lastState.terminated.reason // "") == "OOMKilled")
    ) | .metadata.name')"
  if [[ -n "$bad_pods" ]]; then
    while IFS= read -r p; do
      [[ -z "$p" ]] && continue
      local detail
      detail="$(echo "$pods_json" | jq -r --arg p "$p" '.items[] | select(.metadata.name==$p) | "phase=" + .status.phase + " restarts=" + (([.status.containerStatuses[]?.restartCount] | add // 0) | tostring) + " lastReason=" + (.status.containerStatuses[0].lastState.terminated.reason // "n/a")')"
      add_finding "P0" "$ns" "pod/$p" "controller pod unhealthy (not Running, OOMKilled, or restart-looping)" "$detail"
    done <<< "$bad_pods"
  fi

  # --- Recent restarts (<=15m) while currently Running -> P3 informational
  # (very likely a Karpenter node-consolidation eviction, self-healing; see
  # HSDEV-47048 comment above -- do not page on this alone).
  local recent_restart
  recent_restart="$(echo "$pods_json" | jq -r '
    .items[] | select(.status.phase=="Running") |
    (.status.containerStatuses[]? | select(.restartCount > 0) |
      (.lastState.terminated.finishedAt // "")) | select(. != "")' | head -1)"
  if [[ -n "$recent_restart" ]]; then
    local restart_epoch
    restart_epoch="$(date -d "$recent_restart" +%s 2>/dev/null || date -j -f "%Y-%m-%dT%H:%M:%SZ" "$recent_restart" +%s 2>/dev/null || echo 0)"
    if [[ "$restart_epoch" -gt 0 ]] && (( NOW_EPOCH - restart_epoch < 900 )); then
      add_finding "P3" "$ns" "pod" "controller restarted within the last 15m but is currently Running" \
        "lastTerminatedAt=${recent_restart} -- likely Karpenter consolidation eviction (single replica), self-healed; no action unless sync age below also fires"
    fi
  fi

  # --- Metrics scrape via short-lived port-forward: sync age + error counters.
  local pod_name port_local metrics_file
  pod_name="$(echo "$pods_json" | jq -r '.items[0].metadata.name // empty')"
  port_local="$(( (RANDOM % 5000) + 20000 ))"
  metrics_file="$OUT_DIR/${ns}_metrics.txt"
  if [[ -n "$pod_name" ]]; then
    "${kc[@]}" port-forward "pod/${pod_name}" "${port_local}:7979" >/dev/null 2>&1 &
    local pf_pid=$!
    sleep 2
    curl -s --max-time 5 "http://127.0.0.1:${port_local}/metrics" -o "$metrics_file" 2>/dev/null
    kill "$pf_pid" >/dev/null 2>&1 || true
    wait "$pf_pid" 2>/dev/null || true
  fi

  if [[ ! -s "$metrics_file" ]]; then
    add_finding "P2" "$ns" "pod/${pod_name:-unknown}" "could not scrape /metrics on :7979 (port-forward/curl failed)" \
      "metrics endpoint unreachable -- verify --metrics-address override or network policy; falling back to log-based checks only"
  else
    local last_sync sync_age
    last_sync="$(grep -E '^external_dns_controller_last_sync_timestamp_seconds' "$metrics_file" | awk '{print $2}' | sort -n | tail -1)"
    if [[ -z "$last_sync" ]]; then
      add_finding "P1" "$ns" "pod/${pod_name}" "external_dns_controller_last_sync_timestamp_seconds absent from /metrics" \
        "metric missing -- matches absent_over_time(...[15m])==1 branch of the alert if sustained 5m+"
    else
      sync_age=$(( NOW_EPOCH - ${last_sync%.*} ))
      if (( sync_age > 900 )); then
        add_finding "P1" "$ns" "pod/${pod_name}" "no successful sync in >15m (matches alert threshold)" \
          "last_sync_timestamp_seconds age=${sync_age}s (threshold 900s, alert for:5m)"
      elif (( sync_age > 300 )); then
        add_finding "P2" "$ns" "pod/${pod_name}" "sync age elevated but below alert threshold" \
          "age=${sync_age}s (300-900s) -- watch; may self-heal (Karpenter eviction gap) or precede a real alert"
      fi
    fi

    local registry_errs source_errs
    registry_errs="$(grep -E '^external_dns_registry_errors_total' "$metrics_file" | awk '{sum+=$2} END{print sum+0}')"
    source_errs="$(grep -E '^external_dns_source_errors_total' "$metrics_file" | awk '{sum+=$2} END{print sum+0}')"
    if [[ "${registry_errs%.*}" -gt 0 ]] 2>/dev/null; then
      add_finding "P1" "$ns" "pod/${pod_name}" "external_dns_registry_errors_total counter > 0" \
        "registry_errors_total=${registry_errs} -- reconciliation failures writing DNS records (matches ExternalDNSRegistryErrors/ExternalDNSCloudflareRegistryErrors)"
    fi
    if [[ "${source_errs%.*}" -gt 0 ]] 2>/dev/null; then
      add_finding "P2" "$ns" "pod/${pod_name}" "external_dns_source_errors_total counter > 0" \
        "source_errors_total=${source_errs} -- K8s API/RBAC or malformed source object (Ingress/Service annotation) errors, not a DNS-write failure"
    fi
  fi

  # --- Log-based root-cause hints (last 15m), regardless of metrics success.
  local logs
  logs="$("${kc[@]}" logs -l "app.kubernetes.io/name=${ns}" --since=15m --tail=500 --prefix 2>/dev/null || echo "")"
  if echo "$logs" | grep -qiE 'throttl|rate.?exceed|429'; then
    add_finding "P1" "$ns" "logs" "API rate-limit / throttling errors in last 15m" \
      "$(echo "$logs" | grep -iE 'throttl|rate.?exceed|429' | tail -3 | tr '\n' ' | ')"
  fi
  if echo "$logs" | grep -qiE 'AccessDenied|Unauthorized|invalid.*token|authentication error|403 Forbidden'; then
    add_finding "P1" "$ns" "logs" "auth/permission errors in last 15m (IAM role or CF_API_TOKEN)" \
      "$(echo "$logs" | grep -iE 'AccessDenied|Unauthorized|invalid.*token|authentication error|403 Forbidden' | tail -3 | tr '\n' ' | ')"
  fi
  if echo "$logs" | grep -qiE 'record.*owned by|txt.*ownership|conflicting.*owner'; then
    add_finding "P2" "$ns" "logs" "TXT ownership conflict -- likely orphaned records from a decommissioned cluster" \
      "$(echo "$logs" | grep -iE 'record.*owned by|txt.*ownership|conflicting.*owner' | tail -3 | tr '\n' ' | ')"
  fi
}

check_controller "external-dns" "external-dns"
check_controller "external-dns-cf" "external-dns-cf"

P0=0; P1=0; P2=0; P3=0
FINDINGS_JSON="[]"
if [[ ${#FINDINGS[@]} -gt 0 ]]; then
  FINDINGS_JSON="$(printf '%s\n' "${FINDINGS[@]}" | jq -s '.')"
  P0="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P0")] | length')"
  P1="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P1")] | length')"
  P2="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P2")] | length')"
  P3="$(echo "$FINDINGS_JSON" | jq '[.[] | select(.priority=="P3")] | length')"
fi

jq -n \
  --arg ctx "$CTX" \
  --arg cluster "$CLUSTER_NAME" \
  --argjson findings "$FINDINGS_JSON" \
  --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
  '{
    context: $ctx,
    cluster: $cluster,
    checkedAt: (now | todate),
    findings: $findings,
    counts: { P0: $p0, P1: $p1, P2: $p2, P3: $p3 }
  }' > "$OUT_FILE"

echo "Wrote $OUT_FILE (P0=$P0 P1=$P1 P2=$P2 P3=$P3)"
