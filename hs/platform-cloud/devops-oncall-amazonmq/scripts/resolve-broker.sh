#!/usr/bin/env bash
# Resolve an alert's `rabbitmq_cluster` label (or an ENV/CELL pair) to the
# Amazon MQ broker(s)' scrape config on disk, by reading the k8s_resources
# repo's per-cell rabbitmq-aws-scraping-<name>/helm/values.yaml files
# (k8s_resources/clusters/<k8s-cluster>/rabbitmq-aws-scraping/rabbitmq-aws-scraping-<name>/).
#
# This is a pure filesystem grep — no aws-cli/kubectl calls, no network I/O.
#
# Usage:
#   resolve-broker.sh --k8s-resources-root <path> [--rabbitmq-cluster <name-or-hostname>] [--cell <cell>] [--env <env>]
#
# Prints one JSON object per matching broker to stdout (newline-delimited),
# with fields: name, rabbitmqCluster, applicativeEnvironment, targets
# (array of host:port), k8sCluster, argocdApp, namespace, vmRuleEnabled.
set -euo pipefail

ROOT=""
RABBITMQ_CLUSTER=""
CELL=""
ENVIRONMENT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --k8s-resources-root) ROOT="$2"; shift 2 ;;
    --rabbitmq-cluster)   RABBITMQ_CLUSTER="$2"; shift 2 ;;
    --cell)               CELL="$2"; shift 2 ;;
    --env)                ENVIRONMENT="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$ROOT" || ! -d "$ROOT" ]]; then
  echo "Error: --k8s-resources-root must point at a valid k8s_resources checkout" >&2
  exit 1
fi
if [[ -z "$RABBITMQ_CLUSTER" && -z "$CELL" ]]; then
  echo "Error: provide --rabbitmq-cluster or --cell" >&2
  exit 2
fi
if ! command -v yq >/dev/null 2>&1 && ! command -v python3 >/dev/null 2>&1; then
  echo "Error: need yq or python3 (with pyyaml) to parse values.yaml" >&2
  exit 1
fi

FOUND=0

# Directory layout: clusters/<k8s-cluster>/rabbitmq-aws-scraping/rabbitmq-aws-scraping-<name>/helm/values.yaml
while IFS= read -r -d '' VALUES_FILE; do
  APP_DIR="$(dirname "$(dirname "$VALUES_FILE")")"
  APP_NAME="$(basename "$APP_DIR")"
  SCRAPE_DIR="$(dirname "$APP_DIR")"
  CLUSTERS_DIR="$(dirname "$SCRAPE_DIR")"
  K8S_CLUSTER="$(basename "$CLUSTERS_DIR")"

  # Match filters: rabbitmq_cluster name/hostname, or cell substring in the app name.
  MATCH=0
  if [[ -n "$RABBITMQ_CLUSTER" ]]; then
    grep -qiF "$RABBITMQ_CLUSTER" "$VALUES_FILE" && MATCH=1
  fi
  if [[ -n "$CELL" && $MATCH -eq 0 ]]; then
    echo "$APP_NAME" | grep -qi -- "$CELL" && MATCH=1
  fi
  if [[ -n "$ENVIRONMENT" && $MATCH -eq 1 ]]; then
    echo "$APP_NAME" | grep -qi -- "$ENVIRONMENT" || MATCH=0
  fi
  [[ $MATCH -eq 0 ]] && continue

  if command -v yq >/dev/null 2>&1; then
    RABBITMQ_CLUSTER_VAL="$(yq -r '.scrape_config.rabbitmqCluster // ""' "$VALUES_FILE")"
    APPLICATIVE_ENV_VAL="$(yq -r '.scrape_config.applicativeEnvironment // ""' "$VALUES_FILE")"
    TARGETS_JSON="$(yq -o=json '.scrape_config.staticConfigs[0].targets // []' "$VALUES_FILE")"
    VMRULE_ENABLED="$(yq -r '.vmRule.enabled // true' "$VALUES_FILE")"
  else
    RABBITMQ_CLUSTER_VAL="$(python3 -c "import yaml,sys; d=yaml.safe_load(open('$VALUES_FILE')); print((d.get('scrape_config') or {}).get('rabbitmqCluster',''))" 2>/dev/null || echo "")"
    APPLICATIVE_ENV_VAL="$(python3 -c "import yaml,sys; d=yaml.safe_load(open('$VALUES_FILE')); print((d.get('scrape_config') or {}).get('applicativeEnvironment',''))" 2>/dev/null || echo "")"
    TARGETS_JSON="$(python3 -c "import yaml,json; d=yaml.safe_load(open('$VALUES_FILE')); sc=d.get('scrape_config') or {}; sc_list=sc.get('staticConfigs') or []; print(json.dumps(sc_list[0]['targets'] if sc_list else []))" 2>/dev/null || echo "[]")"
    VMRULE_ENABLED="$(python3 -c "import yaml; d=yaml.safe_load(open('$VALUES_FILE')); print((d.get('vmRule') or {}).get('enabled', True))" 2>/dev/null || echo "true")"
  fi

  jq -n \
    --arg name "$APP_NAME" \
    --arg rc "$RABBITMQ_CLUSTER_VAL" \
    --arg ae "$APPLICATIVE_ENV_VAL" \
    --argjson targets "$TARGETS_JSON" \
    --arg k8s "$K8S_CLUSTER" \
    --arg app "$APP_NAME" \
    --arg ns "rabbitmq-aws-scraping" \
    --arg vmrule "$VMRULE_ENABLED" \
    '{
      name: $name,
      rabbitmqCluster: $rc,
      applicativeEnvironment: $ae,
      targets: $targets,
      k8sCluster: $k8s,
      argocdApp: $app,
      namespace: $ns,
      vmRuleEnabled: ($vmrule == "true")
    }'
  FOUND=$((FOUND + 1))
done < <(find "$ROOT/clusters" -path '*/rabbitmq-aws-scraping/*/helm/values.yaml' -print0 2>/dev/null)

if [[ $FOUND -eq 0 ]]; then
  echo "No matching broker found under $ROOT/clusters/*/rabbitmq-aws-scraping/ for the given filter" >&2
  exit 1
fi
