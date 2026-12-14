#!/usr/bin/env bash
# k8s-side deterministic check for the Amazon MQ Prometheus scrape pipeline on
# ONE cluster context. There is no exporter pod to check -- the broker itself
# serves /metrics natively on ports 16001-16003 -- so this checks the pieces
# that actually live in-cluster:
#   - ArgoCD Application health/sync for rabbitmq-aws-scraping-<name>
#     (renders the VMScrapeConfig + VMRule + ExternalSecret for this broker)
#   - VMScrapeConfig object exists in the rabbitmq-aws-scraping namespace
#   - the ExternalSecret/Secret backing scrape_config.basicAuth
#     (rabbitmq-exporter-password) is in sync -- a stale/missing secret means
#     vmagent scrapes with wrong credentials and gets 401s, which counts as
#     `up == 0` for that job
#   - a direct TLS probe (openssl s_client / curl -k) against each
#     :16001/16002/16003 target, mirroring what vmagent's up{job=~"rabbitmq-aws-.*"}
#     measures (reachability only -- does not send basic-auth, since a TLS
#     handshake success already tells us network/NLB/security-group health,
#     which is the most common non-AWS-side root cause)
#
# Usage:
#   check-scrape-config.sh --context <kube-context> --argocd-app <app-name> \
#     --namespace <ns> --targets "host:port,host:port,..." --output-dir <dir>
#
# Writes <output-dir>/scrape_config_health.json (always, even on partial
# failure) with the same {findings, counts} shape as check-amazonmq-broker.sh.
set -uo pipefail

CTX=""
ARGOCD_APP=""
NAMESPACE="rabbitmq-aws-scraping"
TARGETS_CSV=""
OUT_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context)     CTX="$2"; shift 2 ;;
    --argocd-app)  ARGOCD_APP="$2"; shift 2 ;;
    --namespace)   NAMESPACE="$2"; shift 2 ;;
    --targets)     TARGETS_CSV="$2"; shift 2 ;;
    --output-dir)  OUT_DIR="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$ARGOCD_APP" || -z "$OUT_DIR" ]]; then
  echo "Usage: $0 --context <ctx> --argocd-app <app> [--namespace <ns>] [--targets <host:port,...>] --output-dir <dir>" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/scrape_config_health.json"
FINDINGS=()

add_finding() {
  local priority="$1" object="$2" reason="$3" evidence="$4"
  FINDINGS+=("$(jq -n --arg p "$priority" --arg o "$object" --arg r "$reason" --arg e "$evidence" \
    '{priority:$p, object:$o, reason:$r, evidence:$e}')")
}

write_and_exit() {
  local exit_code="$1"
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
    --arg ctx "$CTX" --arg app "$ARGOCD_APP" --arg ns "$NAMESPACE" \
    --argjson findings "$FINDINGS_JSON" \
    --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
    '{context:$ctx, argocdApp:$app, namespace:$ns, checkedAt:(now|todate), findings:$findings, counts:{P0:$p0,P1:$p1,P2:$p2,P3:$p3}}' \
    > "$OUT_FILE"
  echo "Wrote $OUT_FILE (P0=$P0 P1=$P1 P2=$P2 P3=$P3)"
  exit "$exit_code"
}

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is required" >&2
  exit 1
fi

KC=(kubectl)
[[ -n "$CTX" ]] && KC+=(--context "$CTX")

if ! command -v kubectl >/dev/null 2>&1; then
  add_finding "P1" "n/a" "missing kubectl on runner" "tooling unavailable -- cannot verify ArgoCD app / secret / VMScrapeConfig state"
fi

if command -v kubectl >/dev/null 2>&1; then
  # ArgoCD Application health/sync (Application CR lives in 'argocd' ns on the
  # cplane cluster in most cases; the destination namespace is $NAMESPACE on
  # the target cluster, but the Application object itself may be on a
  # different context -- fall back gracefully if not found here).
  APP_JSON="$("${KC[@]}" -n argocd get application "$ARGOCD_APP" -o json 2>/dev/null || echo '')"
  if [[ -z "$APP_JSON" ]]; then
    add_finding "P2" "application/${ARGOCD_APP}" "ArgoCD Application not found in 'argocd' namespace on this context" \
      "the Application CR may live on a different (cplane) context than the scrape target cluster -- re-run with the correct --context if this matters for triage"
  else
    SYNC_STATUS="$(echo "$APP_JSON" | jq -r '.status.sync.status // "Unknown"')"
    HEALTH_STATUS="$(echo "$APP_JSON" | jq -r '.status.health.status // "Unknown"')"
    if [[ "$HEALTH_STATUS" == "Degraded" || "$HEALTH_STATUS" == "Missing" ]]; then
      add_finding "P0" "application/${ARGOCD_APP}" "ArgoCD Application health is ${HEALTH_STATUS}" \
        "sync=${SYNC_STATUS} health=${HEALTH_STATUS} -- the VMScrapeConfig/VMRule/ExternalSecret this app renders may not be applied at all"
    elif [[ "$SYNC_STATUS" != "Synced" ]]; then
      add_finding "P2" "application/${ARGOCD_APP}" "ArgoCD Application is ${SYNC_STATUS}" \
        "sync=${SYNC_STATUS} health=${HEALTH_STATUS} -- config may be stale/pending; check for a recent change to this broker's values.yaml"
    fi
  fi

  # ExternalSecret sync status for the basicAuth credential.
  ES_JSON="$("${KC[@]}" -n "$NAMESPACE" get externalsecret rabbitmq-exporter-password -o json 2>/dev/null || echo '')"
  if [[ -n "$ES_JSON" ]]; then
    ES_READY="$(echo "$ES_JSON" | jq -r '[.status.conditions[]? | select(.type=="Ready")][0].status // "Unknown"')"
    if [[ "$ES_READY" != "True" ]]; then
      ES_REASON="$(echo "$ES_JSON" | jq -r '[.status.conditions[]? | select(.type=="Ready")][0].message // "no message"')"
      add_finding "P1" "externalsecret/rabbitmq-exporter-password" "ExternalSecret not Ready in ${NAMESPACE}" \
        "condition.message=${ES_REASON} -- vmagent's basicAuth secret may be stale/missing, causing 401s that read as up==0 for the scrape job"
    fi
  else
    add_finding "P2" "externalsecret/rabbitmq-exporter-password" "ExternalSecret not found in ${NAMESPACE}" \
      "either wrong namespace/context, or the ArgoCD app has not synced this object yet"
  fi

  # VMScrapeConfig objects should exist for the ~6 rabbitmq-aws-* jobs.
  VSC_COUNT="$("${KC[@]}" -n "$NAMESPACE" get vmscrapeconfig -o name 2>/dev/null | grep -c 'rabbitmq-aws' || true)"
  if [[ "${VSC_COUNT:-0}" -eq 0 ]]; then
    add_finding "P1" "vmscrapeconfig/rabbitmq-aws-*" "no rabbitmq-aws-* VMScrapeConfig objects found in ${NAMESPACE}" \
      "vmagent has nothing to scrape for this broker -- either the ArgoCD app hasn't synced, or scrape_config.enabled=false"
  fi
fi

# Direct TLS reachability probe against each broker target (no basic auth --
# just confirms the network path: security group, NLB if used, TLS listener).
if [[ -n "$TARGETS_CSV" ]]; then
  IFS=',' read -ra TARGETS <<< "$TARGETS_CSV"
  for T in "${TARGETS[@]}"; do
    T="$(echo "$T" | xargs)"
    [[ -z "$T" ]] && continue
    HOST="${T%%:*}"
    PORT="${T##*:}"
    if command -v openssl >/dev/null 2>&1; then
      if timeout 5 bash -c "echo | openssl s_client -connect '$HOST:$PORT' -quiet 2>/dev/null" >/dev/null 2>&1; then
        continue
      fi
    fi
    if command -v curl >/dev/null 2>&1 && curl -sk --max-time 5 -o /dev/null "https://${HOST}:${PORT}/" 2>/dev/null; then
      continue
    fi
    add_finding "P1" "target/${T}" "TLS/TCP probe failed against Amazon MQ Prometheus port" \
      "host=${HOST} port=${PORT} -- unreachable within 5s from this runner; matches the up{job=~\"rabbitmq-aws-.*\"} < 0.2 condition if this is representative of vmagent's network path (NLB/security-group/DNS -- check from a pod in-cluster if this runner is outside the VPC)"
  done
fi

if [[ ${#FINDINGS[@]} -eq 0 ]]; then
  add_finding "P3" "namespace/${NAMESPACE}" "scrape config pipeline healthy" \
    "ArgoCD app synced/healthy, ExternalSecret ready, VMScrapeConfig present, targets reachable -- if the alert is still firing, re-check scripts/check-amazonmq-broker.sh and the /metrics/detailed family-specific jobs directly"
fi

write_and_exit 0
