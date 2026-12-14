#!/usr/bin/env bash
# CellAccountsCritical check — cell/tenant account capacity on a cplane cluster.
#
# Metric (mined from the alert's Grafana "Query" button):
#   max by (cluster, cell_id, cell_environment, cell_region) (
#     capybara_accounts_per_cell{service="capybara-be", namespace=<ns>}
#   ) >= 180
# Critical threshold: 180 accounts/cell (observed firing value: 181).
#
# ASSUMPTION (not verified against a live cluster): the capybara-be/capybara-central
# pod exposes this gauge on its own /metrics endpoint (scraped by the ServiceMonitor),
# and the metric namespace label is "capybara-be" on dev/preprod cplane clusters and
# "capybara-central" in production (per gitops values.yaml PromQL). This script reads
# the metric directly off a pod via `kubectl exec curl` to avoid needing a
# Prometheus/VictoriaMetrics query API token.
#
# Usage:
#   scripts/check-cell-capacity.sh --context <kubectl-context> --namespace capybara-be|capybara-central --out /tmp/capybara-platform-health/<slug>/cell_capacity.json
set -euo pipefail

CONTEXT=""
NAMESPACE="capybara-be"
OUT=""
THRESHOLD=180

while [[ $# -gt 0 ]]; do
  case "$1" in
    --context) CONTEXT="${2:-}"; shift 2 ;;
    --namespace) NAMESPACE="${2:-}"; shift 2 ;;
    --out) OUT="${2:-}"; shift 2 ;;
    --threshold) THRESHOLD="${2:-180}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$CONTEXT" || -z "$OUT" ]]; then
  echo "Usage: $0 --context <ctx> --namespace <ns> --out <file.json>" >&2
  exit 2
fi

for bin in kubectl jq; do
  command -v "$bin" >/dev/null 2>&1 || { echo "$bin not found in PATH" >&2; exit 1; }
done

mkdir -p "$(dirname "$OUT")"

POD="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -l app.kubernetes.io/instance=capybara-be -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
if [[ -z "$POD" ]]; then
  POD="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" get pods -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true)"
fi

if [[ -z "$POD" ]]; then
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" '
    {
      check: "cell-capacity",
      cluster: $cluster,
      namespace: $ns,
      findings: [{
        priority: "P1",
        object: ($ns),
        reason: "No capybara-be/capybara-central pod found — cannot read capybara_accounts_per_cell",
        evidence: "kubectl get pods returned no results in namespace",
        threshold: 180
      }],
      counts: {P0: 0, P1: 1, P2: 0, P3: 0}
    }' > "$OUT"
  cat "$OUT"
  exit 0
fi

METRICS="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$POD" -- curl -s -m 5 http://localhost:8000/metrics 2>/dev/null || true)"
if [[ -z "$METRICS" ]]; then
  # Fallback: some deployments expose metrics on the main app port instead of a dedicated one.
  METRICS="$(kubectl --context "$CONTEXT" -n "$NAMESPACE" exec "$POD" -- curl -s -m 5 http://localhost:80/metrics 2>/dev/null || true)"
fi

LINES="$(echo "$METRICS" | grep '^capybara_accounts_per_cell' || true)"

if [[ -z "$LINES" ]]; then
  jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --arg pod "$POD" '
    {
      check: "cell-capacity",
      cluster: $cluster,
      namespace: $ns,
      findings: [{
        priority: "P2",
        object: $pod,
        reason: "capybara_accounts_per_cell metric not found on /metrics — scrape path or port may differ from assumption",
        evidence: "grep on /metrics returned no capybara_accounts_per_cell samples",
        threshold: 180
      }],
      counts: {P0: 0, P1: 0, P2: 1, P3: 0}
    }' > "$OUT"
  cat "$OUT"
  exit 0
fi

# Build findings: one per cell_id label exceeding/at threshold.
jq -n --arg cluster "$CONTEXT" --arg ns "$NAMESPACE" --arg pod "$POD" --arg lines "$LINES" --argjson threshold "$THRESHOLD" '
  ($lines | split("\n") | map(select(length > 0))) as $rows
  | {
      check: "cell-capacity",
      cluster: $cluster,
      namespace: $ns,
      pod: $pod,
      raw_samples: $rows,
      findings: (
        $rows
        | map(
            # crude label/value split: `metric{labels} value`
            capture("^(?<m>[^ ]+) (?<v>[0-9.]+)$") as $parsed
            | {
                priority: (if ($parsed.v | tonumber) >= $threshold then "P0" else (if ($parsed.v | tonumber) >= ($threshold - 10) then "P1" else "P3" end) end),
                object: $parsed.m,
                reason: "capybara_accounts_per_cell at or approaching critical threshold",
                evidence: ($parsed.m + " = " + $parsed.v),
                current_value: ($parsed.v | tonumber),
                threshold: $threshold
              }
          )
        | map(select(.priority == "P0" or .priority == "P1"))
      )
    }
  | .counts = {
      P0: ([.findings[] | select(.priority == "P0")] | length),
      P1: ([.findings[] | select(.priority == "P1")] | length),
      P2: 0,
      P3: 0
    }
' > "$OUT"

cat "$OUT"
