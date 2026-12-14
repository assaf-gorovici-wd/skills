#!/usr/bin/env bash
# Resolve ENVS/REGIONS/FAMILIES inputs into a list of AWS OpenSearch domains to
# sweep, one per env/region/account combination via `aws opensearch
# list-domain-names`.
#
# Usage:
#   scripts/resolve-domains.sh [--envs "<env1> <env2> ..."] \
#                               [--regions "<region1> <region2> ..."] \
#                               [--families "<family1> <family2> ..."]
#
# - No args: envs="dev preprod production", regions=all known regions,
#   families="pipeline typeahead brain logging".
# - Domains not matching one of --families (by the trailing `-es-<family>`
#   suffix) are skipped.
#
# Prints one `profile|region|account|domain|family` tuple per line to stdout.
# Exits non-zero with a clear message on stderr if the aws CLI is unavailable
# or no profile has usable credentials.
set -euo pipefail

ENVS="dev preprod production"
REGIONS="us-east-1 us-west-2 eu-central-1"
FAMILIES="pipeline typeahead brain logging"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --envs)
      [[ -n "${2:-}" ]] && ENVS="$2"
      shift 2
      ;;
    --regions)
      [[ -n "${2:-}" ]] && REGIONS="$2"
      shift 2
      ;;
    --families)
      [[ -n "${2:-}" ]] && FAMILIES="$2"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if ! command -v aws >/dev/null 2>&1; then
  echo "aws CLI not found in PATH" >&2
  exit 1
fi

# env -> AWS CLI profile. See references/account-map.md for the account IDs
# behind each profile.
env_to_profile() {
  case "$1" in
    production) echo "production" ;;
    preprod) echo "preprod" ;;
    dev) echo "dev-dplane" ;;
    *) echo "$1" ;;
  esac
}

FOUND_ANY=0
RESULT=""

for ENV in $ENVS; do
  PROFILE="$(env_to_profile "$ENV")"
  for REGION in $REGIONS; do
    RAW="$(aws opensearch list-domain-names --profile "$PROFILE" --region "$REGION" --output json 2>&1)" || {
      echo "Warning: list-domain-names failed for profile=$PROFILE region=$REGION: $RAW" >&2
      continue
    }
    NAMES="$(echo "$RAW" | jq -r '.DomainNames[]?.DomainName // empty' 2>/dev/null || true)"
    [[ -z "$NAMES" ]] && continue

    ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" --query Account --output text 2>/dev/null || echo "unknown")"

    while read -r DOMAIN; do
      [[ -z "$DOMAIN" ]] && continue
      MATCHED_FAMILY=""
      for FAMILY in $FAMILIES; do
        if [[ "$DOMAIN" == *"-es-${FAMILY}" ]]; then
          MATCHED_FAMILY="$FAMILY"
          break
        fi
      done
      [[ -z "$MATCHED_FAMILY" ]] && continue

      RESULT="${RESULT}${PROFILE}|${REGION}|${ACCOUNT}|${DOMAIN}|${MATCHED_FAMILY}
"
      FOUND_ANY=1
    done <<< "$NAMES"
  done
done

if [[ "$FOUND_ANY" -eq 0 ]]; then
  echo "No OpenSearch domains matched ENVS/REGIONS/FAMILIES (or no AWS credentials available for any profile)" >&2
  exit 1
fi

echo -n "$RESULT" | sed '/^$/d' | sort -u
