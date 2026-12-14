#!/usr/bin/env bash
# Deterministic SSL cert expiry check for a list of HTTPS endpoints, matching the
# CriticalBlackboxSSLCertExpiry alert semantics:
#   probe_ssl_earliest_cert_expiry - time() < 86400 * 7   (7 days)
# This re-derives the same signal directly via openssl s_client, independent of
# Prometheus/Grafana, for on-the-spot verification of a firing alert or for a
# pre-emptive sweep of known endpoints.
#
# Usage:
#   scripts/check-blackbox-ssl-expiry.sh --out <findings.json> <host[:port]> [<host[:port]> ...]
#   scripts/check-blackbox-ssl-expiry.sh --out <findings.json> --file <hosts.txt>
#
# <hosts.txt>: one host[:port] per line (default port 443), blank lines/# comments ignored.
# Warning threshold: < 30 days. Critical threshold: < 7 days (matches BlackboxSslCertExpiring7d).
set -euo pipefail

OUT=""
HOSTS_FILE=""
HOSTS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --out) OUT="${2:-}"; shift 2 ;;
    --file) HOSTS_FILE="${2:-}"; shift 2 ;;
    *) HOSTS+=("$1"); shift ;;
  esac
done

if [[ -z "$OUT" ]]; then
  echo "Usage: $0 --out <findings.json> [--file <hosts.txt>] [host[:port] ...]" >&2
  exit 2
fi

if [[ -n "$HOSTS_FILE" ]]; then
  while IFS= read -r line; do
    line="${line%%#*}"
    line="$(echo "$line" | xargs || true)"
    [[ -z "$line" ]] && continue
    HOSTS+=("$line")
  done < "$HOSTS_FILE"
fi

if [[ ${#HOSTS[@]} -eq 0 ]]; then
  echo "No hosts given (pass as args or --file)" >&2
  exit 2
fi

if ! command -v openssl >/dev/null 2>&1; then
  echo "openssl not found in PATH" >&2
  exit 1
fi
if ! command -v jq >/dev/null 2>&1; then
  echo "jq not found in PATH" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT")"

FINDINGS="[]"
add_finding() {
  local priority="$1" alert="$2" object="$3" reason="$4" evidence="$5"
  FINDINGS="$(jq -c \
    --arg priority "$priority" --arg alert "$alert" --arg object "$object" \
    --arg reason "$reason" --arg evidence "$evidence" \
    '. + [{priority:$priority, alert:$alert, object:$object, reason:$reason, evidence:$evidence}]' \
    <<<"$FINDINGS")"
}

NOW_EPOCH="$(date +%s)"

for TARGET in "${HOSTS[@]}"; do
  HOST="${TARGET%%:*}"
  PORT="${TARGET##*:}"
  [[ "$PORT" == "$HOST" ]] && PORT=443

  NOT_AFTER="$(echo | timeout 10 openssl s_client -servername "$HOST" -connect "${HOST}:${PORT}" 2>/dev/null \
    | openssl x509 -noout -enddate 2>/dev/null | sed 's/^notAfter=//')"

  if [[ -z "$NOT_AFTER" ]]; then
    add_finding "P1" "BlackboxProbeFailed" "endpoint/$TARGET" \
      "TLS handshake or cert parse failed" "openssl s_client -connect ${HOST}:${PORT} returned no certificate (endpoint down, DNS failure, or non-TLS port)"
    continue
  fi

  NOT_AFTER_EPOCH="$(date -j -f "%b %d %T %Y %Z" "$NOT_AFTER" +%s 2>/dev/null || date -d "$NOT_AFTER" +%s 2>/dev/null || echo 0)"
  DAYS_LEFT=$(( (NOT_AFTER_EPOCH - NOW_EPOCH) / 86400 ))

  if [[ "$DAYS_LEFT" -lt 7 ]]; then
    add_finding "P0" "CriticalBlackboxSSLCertExpiry" "endpoint/$TARGET" \
      "expires in < 7 days" "notAfter=$NOT_AFTER daysLeft=$DAYS_LEFT"
  elif [[ "$DAYS_LEFT" -lt 30 ]]; then
    add_finding "P1" "BlackboxSslCertExpiring30d" "endpoint/$TARGET" \
      "expires in < 30 days" "notAfter=$NOT_AFTER daysLeft=$DAYS_LEFT"
  fi
done

P0="$(jq '[.[] | select(.priority=="P0")] | length' <<<"$FINDINGS")"
P1="$(jq '[.[] | select(.priority=="P1")] | length' <<<"$FINDINGS")"
P2="$(jq '[.[] | select(.priority=="P2")] | length' <<<"$FINDINGS")"
P3="$(jq '[.[] | select(.priority=="P3")] | length' <<<"$FINDINGS")"

jq -n --argjson findings "$FINDINGS" \
  --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
  '{cluster:"blackbox-direct-probe", namespace:"n/a", findings:$findings, counts:{P0:$p0,P1:$p1,P2:$p2,P3:$p3}}' > "$OUT"

cat "$OUT"
