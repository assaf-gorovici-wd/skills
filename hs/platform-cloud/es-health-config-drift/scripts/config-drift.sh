#!/usr/bin/env bash
# Deterministic config-drift check of a single AWS OpenSearch domain against
# its sibling cells (same profile/region, name ending in -es-<family>).
# Compares dedicated-master config, node count, EBS sizing, and engine
# version; also checks change-progress/processing state. Fixed comparison
# logic - see SKILL.md for the table.
#
# Usage:
#   scripts/config-drift.sh --domain <name> --profile <aws-profile> \
#     --region <aws-region> --family <family> --output <path/to/config_drift.json>
set -euo pipefail

DOMAIN=""
PROFILE=""
REGION=""
FAMILY=""
OUTPUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --profile) PROFILE="${2:-}"; shift 2 ;;
    --region) REGION="${2:-}"; shift 2 ;;
    --family) FAMILY="${2:-}"; shift 2 ;;
    --output) OUTPUT="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$DOMAIN" || -z "$PROFILE" || -z "$REGION" || -z "$FAMILY" || -z "$OUTPUT" ]]; then
  echo "Usage: $0 --domain <name> --profile <aws-profile> --region <aws-region> --family <family> --output <path/to/config_drift.json>" >&2
  exit 2
fi

if ! command -v aws >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  echo "aws CLI and jq are required" >&2
  exit 1
fi

mkdir -p "$(dirname "$OUTPUT")"

write_error() {
  local err="$1"
  jq -n --arg domain "$DOMAIN" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg err "$err" \
    '{domain:$domain, sub_skill:"config_drift", generated_at:$ts, siblings_checked:0, findings:[{priority:"P1", object:$domain, kind:"OpenSearchDomain", reason:"sub-skill error - could not complete config-drift check", evidence:$err, remediation:"verify AWS credentials/profile and that the domain exists in this region, then re-run"}], counts:{P0:0,P1:1,P2:0,P3:0}}' > "$OUTPUT"
  echo "Wrote error finding to $OUTPUT"
  exit 0
}

TARGET_DESC="$(aws opensearch describe-domain --domain-name "$DOMAIN" --profile "$PROFILE" --region "$REGION" --output json 2>&1)" || write_error "describe-domain failed: $TARGET_DESC"

ALL_NAMES_RAW="$(aws opensearch list-domain-names --profile "$PROFILE" --region "$REGION" --output json 2>&1)" || write_error "list-domain-names failed: $ALL_NAMES_RAW"
SIBLING_NAMES="$(echo "$ALL_NAMES_RAW" | jq -r --arg suffix "-es-${FAMILY}" --arg self "$DOMAIN" \
  '.DomainNames[]?.DomainName | select(endswith($suffix) and . != $self)')"

FINDINGS_TMP="$(mktemp)"
trap 'rm -f "$FINDINGS_TMP"' EXIT
echo '[]' > "$FINDINGS_TMP"

add_finding() {
  local priority="$1" reason="$2" evidence="$3" remediation="$4"
  local n
  n=$(jq -n --arg p "$priority" --arg d "$DOMAIN" --arg r "$reason" --arg e "$evidence" --arg m "$remediation" \
    '{priority:$p, object:$d, kind:"OpenSearchDomain", reason:$r, evidence:$e, remediation:$m}')
  jq --argjson n "$n" '. + [$n]' "$FINDINGS_TMP" > "${FINDINGS_TMP}.next" && mv "${FINDINGS_TMP}.next" "$FINDINGS_TMP"
}

# Target facts.
T_MASTER_ENABLED="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.ClusterConfig.DedicatedMasterEnabled // false')"
T_DATA_COUNT="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.ClusterConfig.InstanceCount // 0')"
T_MASTER_COUNT="$(echo "$TARGET_DESC" | jq -r 'if .DomainStatus.ClusterConfig.DedicatedMasterEnabled then (.DomainStatus.ClusterConfig.DedicatedMasterCount // 0) else 0 end')"
T_TOTAL_NODES=$((T_DATA_COUNT + T_MASTER_COUNT))
T_VOLUME_SIZE="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.EBSOptions.VolumeSize // 0')"
T_THROUGHPUT="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.EBSOptions.Throughput // 0')"
T_ENGINE_VERSION="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.EngineVersion // "unknown"')"
T_PROCESSING="$(echo "$TARGET_DESC" | jq -r '.DomainStatus.Processing // false')"

SIBLINGS_CHECKED=0
if [[ -n "$SIBLING_NAMES" ]]; then
  MASTER_TRUE_COUNT=0
  NODES_LIST=()
  VOLUME_LIST=()
  THROUGHPUT_LIST=()
  ENGINE_LIST=()

  while read -r SIBLING; do
    [[ -z "$SIBLING" ]] && continue
    S_DESC="$(aws opensearch describe-domain --domain-name "$SIBLING" --profile "$PROFILE" --region "$REGION" --output json 2>/dev/null)" || continue
    SIBLINGS_CHECKED=$((SIBLINGS_CHECKED + 1))

    S_MASTER_ENABLED="$(echo "$S_DESC" | jq -r '.DomainStatus.ClusterConfig.DedicatedMasterEnabled // false')"
    [[ "$S_MASTER_ENABLED" == "true" ]] && MASTER_TRUE_COUNT=$((MASTER_TRUE_COUNT + 1))

    S_DATA_COUNT="$(echo "$S_DESC" | jq -r '.DomainStatus.ClusterConfig.InstanceCount // 0')"
    S_MASTER_COUNT="$(echo "$S_DESC" | jq -r 'if .DomainStatus.ClusterConfig.DedicatedMasterEnabled then (.DomainStatus.ClusterConfig.DedicatedMasterCount // 0) else 0 end')"
    NODES_LIST+=("$((S_DATA_COUNT + S_MASTER_COUNT))")

    VOLUME_LIST+=("$(echo "$S_DESC" | jq -r '.DomainStatus.EBSOptions.VolumeSize // 0')")
    THROUGHPUT_LIST+=("$(echo "$S_DESC" | jq -r '.DomainStatus.EBSOptions.Throughput // 0')")
    ENGINE_LIST+=("$(echo "$S_DESC" | jq -r '.DomainStatus.EngineVersion // "unknown"')")
  done <<< "$SIBLING_NAMES"

  median() {
    local arr=("$@")
    local n=${#arr[@]}
    [[ "$n" -eq 0 ]] && { echo 0; return; }
    printf '%s\n' "${arr[@]}" | sort -n | awk -v n="$n" 'NR==int((n+1)/2){print; exit}'
  }

  if [[ "$SIBLINGS_CHECKED" -gt 0 ]]; then
    NODES_MEDIAN="$(median "${NODES_LIST[@]}")"
    VOLUME_MEDIAN="$(median "${VOLUME_LIST[@]}")"
    THROUGHPUT_MEDIAN="$(median "${THROUGHPUT_LIST[@]}")"
    ENGINE_MAJORITY="$(printf '%s\n' "${ENGINE_LIST[@]}" | sort | uniq -c | sort -rn | head -1 | awk '{print $2}')"

    if [[ "$T_MASTER_ENABLED" == "false" && "$MASTER_TRUE_COUNT" -gt 0 ]]; then
      add_finding "P1" "dedicated masters disabled while sibling cells have them enabled" "target dedicated_master_enabled=false; ${MASTER_TRUE_COUNT}/${SIBLINGS_CHECKED} siblings in family=${FAMILY} have dedicated masters enabled" "re-enable dedicated masters via the cell terragrunt override or remove the override so it inherits global/opensearch/${FAMILY}/cluster.yaml; plan+apply triggers a blue/green update"
    fi

    if awk -v t="$T_TOTAL_NODES" -v m="$NODES_MEDIAN" 'BEGIN{exit !(t<m)}'; then
      add_finding "P1" "fewer total nodes than sibling median" "target nodes=${T_TOTAL_NODES} (data=${T_DATA_COUNT} master=${T_MASTER_COUNT}); sibling median=${NODES_MEDIAN} across ${SIBLINGS_CHECKED} siblings" "align cell terragrunt override with sibling cells / global/opensearch/${FAMILY}/cluster.yaml defaults"
    fi

    if awk -v t="$T_VOLUME_SIZE" -v m="$VOLUME_MEDIAN" 'BEGIN{exit !(t<m)}'; then
      add_finding "P1" "smaller EBS volume than sibling median" "target volume_size=${T_VOLUME_SIZE}GB; sibling median=${VOLUME_MEDIAN}GB across ${SIBLINGS_CHECKED} siblings" "increase volume_size in the cell terragrunt override to match sibling cells / global default"
    fi

    if [[ "$T_THROUGHPUT" != "0" ]] && [[ "$THROUGHPUT_MEDIAN" != "0" ]] && awk -v t="$T_THROUGHPUT" -v m="$THROUGHPUT_MEDIAN" 'BEGIN{exit !(t<m)}'; then
      add_finding "P1" "lower EBS throughput than sibling median" "target throughput=${T_THROUGHPUT} MiB/s; sibling median=${THROUGHPUT_MEDIAN} MiB/s across ${SIBLINGS_CHECKED} siblings" "increase ebs_options.throughput in the cell terragrunt override to match sibling cells / global default"
    fi

    if [[ -n "$ENGINE_MAJORITY" && "$T_ENGINE_VERSION" != "$ENGINE_MAJORITY" ]]; then
      add_finding "P2" "engine version differs from sibling majority" "target engine_version=${T_ENGINE_VERSION}; sibling majority=${ENGINE_MAJORITY}" "confirm whether this is an intentional staged upgrade; if not, align via terragrunt"
    fi
  fi
fi

CHANGE_PROGRESS="$(aws opensearch describe-domain-change-progress --domain-name "$DOMAIN" --profile "$PROFILE" --region "$REGION" --output json 2>/dev/null || echo '{}')"
LAST_STATUS="$(echo "$CHANGE_PROGRESS" | jq -r '.ChangeProgressStatus.Status // "unknown"')"
if [[ "$LAST_STATUS" == "FAILED" ]]; then
  FAILED_STAGES="$(echo "$CHANGE_PROGRESS" | jq -r '[.ChangeProgressStatus.ChangeProgressStages[]? | select(.Status=="FAILED") | .Name] | join(", ")')"
  add_finding "P2" "latest domain change-progress reported FAILED" "overall status=FAILED; failed stage(s): ${FAILED_STAGES:-unknown}" "review the change-progress detail; a stage can fail without blocking overall completion, but confirm no follow-up is needed"
fi

if [[ "$T_PROCESSING" == "true" ]]; then
  add_finding "P2" "domain currently processing a config change" "DomainStatus.Processing=true" "informational - a blue/green update is in progress; re-check after it completes"
fi

FINDINGS="$(cat "$FINDINGS_TMP")"

jq -n \
  --arg domain "$DOMAIN" \
  --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --argjson siblings "$SIBLINGS_CHECKED" \
  --argjson findings "$FINDINGS" \
  '{
    domain: $domain,
    sub_skill: "config_drift",
    generated_at: $ts,
    siblings_checked: $siblings,
    findings: $findings,
    counts: {
      P0: ([$findings[] | select(.priority=="P0")] | length),
      P1: ([$findings[] | select(.priority=="P1")] | length),
      P2: ([$findings[] | select(.priority=="P2")] | length),
      P3: ([$findings[] | select(.priority=="P3")] | length)
    }
  }' > "$OUTPUT"

echo "Wrote $(jq '.findings | length' "$OUTPUT") findings to $OUTPUT"
