#!/usr/bin/env bash
set -euo pipefail

###############################################################################
# check-secrets.sh
#
# Extracts AWS Secrets Manager secret paths from service values files,
# tests each one with the AWS CLI, and generates SECRETS.md in the
# service directory.
#
# Requirements: yq (mikefarah), jq, aws cli
# Compatible with bash 3.2+ (macOS default)
#
# Usage:
#   check-secrets.sh <service-dir>                          # output to stdout
#   check-secrets.sh <service-dir> -o SECRETS.md            # write to file
#   check-secrets.sh <service-dir> --dry-run                # preview without AWS calls
#
# Example:
#   ~/.cursor/skills/gitops-check-secrets/scripts/check-secrets.sh ./services/ps-hub
#   ~/.cursor/skills/gitops-check-secrets/scripts/check-secrets.sh ./services/ps-hub -o SECRETS.md
###############################################################################

DRY_RUN=false
SERVICE_DIR=""
OUTPUT_FILE=""

# Parse arguments
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=true ;;
        -o)        shift; OUTPUT_FILE="${1:-}" ;;
        *)         SERVICE_DIR="$1" ;;
    esac
    shift
done

if [[ -z "$SERVICE_DIR" ]]; then
    echo "Usage: $(basename "$0") <service-dir> [-o <output-file>] [--dry-run]" >&2
    echo "  <service-dir>  Path to the service directory containing env folders with values.yaml" >&2
    echo "  -o <file>      Write report to file (default: stdout)" >&2
    exit 1
fi

# Resolve to absolute path
SERVICE_DIR="$(cd "$SERVICE_DIR" && pwd)"

if [[ ! -d "$SERVICE_DIR" ]]; then
    echo "ERROR: Service directory not found: ${SERVICE_DIR}" >&2
    exit 1
fi

# ---------------------------------------------------------------------------
# Temp directory for key-value storage (bash 3.x compat)
# ---------------------------------------------------------------------------
TMPDIR_KV="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_KV"' EXIT
mkdir -p "$TMPDIR_KV/results" "$TMPDIR_KV/cache"

# ---------------------------------------------------------------------------
# Portable md5
# ---------------------------------------------------------------------------
md5_hash() {
    if command -v md5sum &>/dev/null; then
        md5sum | awk '{print $1}'
    else
        md5 -q
    fi
}

# ---------------------------------------------------------------------------
# Map folder name -> AWS profile
# ---------------------------------------------------------------------------
get_aws_profile() {
    local folder="$1"
    case "$folder" in
        services-*)       echo "default" ;;
        preprod-000[1-3]) echo "preprod" ;;
        preprod-0004)     echo "preprod" ;;
        production-*)     echo "production" ;;
        *)                echo "default" ;;
    esac
}

# ---------------------------------------------------------------------------
# URL-safe key for filenames (replace / with _)
# ---------------------------------------------------------------------------
safe_key() {
    echo "$1" | sed 's|/|___|g'
}

# ---------------------------------------------------------------------------
# Pre-flight checks
# ---------------------------------------------------------------------------
for cmd in yq jq aws; do
    if ! command -v "$cmd" &>/dev/null; then
        echo "ERROR: '$cmd' is required but not found in PATH" >&2
        exit 1
    fi
done

# ---------------------------------------------------------------------------
# Collect secrets from all environment values files
# ---------------------------------------------------------------------------
# Each line in entries.txt:  folder|region|profile|secret_key
ENTRIES_FILE="$TMPDIR_KV/entries.txt"
: > "$ENTRIES_FILE"

for values_file in "${SERVICE_DIR}"/*/values.yaml; do
    folder="$(basename "$(dirname "$values_file")")"

    # Skip the helm base template
    [[ "$folder" == "helm" ]] && continue

    profile="$(get_aws_profile "$folder")"

    # Extract region from the values file
    region="$(yq '.extensions.aws.region // "us-east-1"' "$values_file")"

    # Extract every remoteRef.key under secretManager
    yq '.extensions.aws.secretManager.secrets[].data[].remoteRef.key' "$values_file" 2>/dev/null | while IFS= read -r secret_key; do
        [[ -z "$secret_key" ]] && continue
        [[ "$secret_key" == "null" ]] && continue
        echo "${folder}|${region}|${profile}|${secret_key}" >> "$ENTRIES_FILE"
    done
done

ENTRY_COUNT="$(wc -l < "$ENTRIES_FILE" | tr -d ' ')"
if [[ "$ENTRY_COUNT" -eq 0 ]]; then
    echo "ERROR: No secrets found in any ${SERVICE_DIR}/*/values.yaml files" >&2
    exit 1
fi

echo "Found ${ENTRY_COUNT} secret references across environments" >&2

# ---------------------------------------------------------------------------
# Build ordered unique secret names
# ---------------------------------------------------------------------------
SECRET_NAMES_FILE="$TMPDIR_KV/secret_names.txt"
awk -F'|' '{print $4}' "$ENTRIES_FILE" | awk '!seen[$0]++' > "$SECRET_NAMES_FILE"

# ---------------------------------------------------------------------------
# Test a single secret with AWS CLI
# ---------------------------------------------------------------------------
test_secret() {
    local profile="$1" region="$2" secret_key="$3" result_file="$4"

    if $DRY_RUN; then
        echo "  [dry-run] aws secretsmanager get-secret-value --secret-id \"${secret_key}\" --profile \"${profile}\" --region \"${region}\"" >&2
        echo "dry-run|||" > "$result_file"
        return
    fi

    local output
    if output=$(aws secretsmanager get-secret-value \
        --secret-id "$secret_key" \
        --profile "$profile" \
        --region "$region" \
        --output json 2>&1); then

        local secret_string
        secret_string="$(echo "$output" | jq -r '.SecretString // empty')"

        if [[ -z "$secret_string" ]]; then
            echo "Exists|n/a|binary|binary" > "$result_file"
            return
        fi

        local length md5val fmt
        length="${#secret_string}"
        md5val="$(printf '%s' "$secret_string" | md5_hash)"

        if printf '%s' "$secret_string" | jq . &>/dev/null; then
            fmt="json"
        else
            fmt="txt"
        fi

        echo "Exists|${md5val}|${length}|${fmt}" > "$result_file"
    else
        if echo "$output" | grep -q "ResourceNotFoundException"; then
            echo "Not exists|||" > "$result_file"
        elif echo "$output" | grep -q "UnrecognizedClientException\|InvalidSignatureException\|ExpiredTokenException\|AccessDeniedException"; then
            echo "Auth error|||" > "$result_file"
        else
            local errmsg
            errmsg="$(echo "$output" | head -1 | sed 's/|/_/g')"
            echo "Error: ${errmsg}|||" > "$result_file"
        fi
    fi
}

# ---------------------------------------------------------------------------
# Test each secret (with caching by profile+region+key)
# ---------------------------------------------------------------------------
while IFS='|' read -r folder region profile secret_key; do
    cache_file="$TMPDIR_KV/cache/$(safe_key "${profile}__${region}__${secret_key}")"
    result_file="$TMPDIR_KV/results/$(safe_key "${folder}__${secret_key}")"

    if [[ -f "$cache_file" ]]; then
        cp "$cache_file" "$result_file"
        echo "  [cached] ${folder}: ${secret_key}" >&2
    else
        echo "  Testing ${folder}: ${secret_key} (profile=${profile}, region=${region})..." >&2
        test_secret "$profile" "$region" "$secret_key" "$result_file"
        cp "$result_file" "$cache_file"
    fi
done < "$ENTRIES_FILE"

# ---------------------------------------------------------------------------
# Count results for Health Dashboard
# ---------------------------------------------------------------------------
TOTAL_CHECKED=0
MISSING_COUNT=0
AUTH_ERROR_COUNT=0

while IFS='|' read -r folder region profile secret_key; do
    TOTAL_CHECKED=$((TOTAL_CHECKED + 1))
    result_file="$TMPDIR_KV/results/$(safe_key "${folder}__${secret_key}")"
    if [[ -f "$result_file" ]]; then
        status_line="$(head -1 "$result_file")"
        case "$status_line" in
            Not\ exists*) MISSING_COUNT=$((MISSING_COUNT + 1)) ;;
            Auth\ error*) AUTH_ERROR_COUNT=$((AUTH_ERROR_COUNT + 1)) ;;
            *) ;;
        esac
    fi
done < "$ENTRIES_FILE"

# ---------------------------------------------------------------------------
# Generate SECRETS.md
# ---------------------------------------------------------------------------
{
    echo "# $(basename "$SERVICE_DIR") — AWS Secrets Manager Verification"
    echo ""
    echo "Generated: $(date +%Y-%m-%d)"
    echo ""
    echo "## Health Dashboard"
    echo ""
    echo "| Category | Count |"
    echo "| :--- | :--- |"
    echo "| Total Secrets Checked | ${TOTAL_CHECKED} |"
    if [[ "$MISSING_COUNT" -gt 0 ]]; then
        echo "| Missing Secrets | ${MISSING_COUNT} ⚠️ |"
    else
        echo "| Missing Secrets | 0 ✅ |"
    fi
    if [[ "$AUTH_ERROR_COUNT" -gt 0 ]]; then
        echo "| Auth Errors | ${AUTH_ERROR_COUNT} ⚠️ |"
    else
        echo "| Auth Errors | 0 ✅ |"
    fi
    echo ""

    while IFS= read -r secret_name; do
        echo "## ${secret_name}"
        echo "| Environment | Region | Status | MD5 | Len | FMT |"
        echo "| :--- | :--- | :--- | :--- | :--- | :--- |"

        grep "|${secret_name}$" "$ENTRIES_FILE" | while IFS='|' read -r folder region profile s_key; do
            result_file="$TMPDIR_KV/results/$(safe_key "${folder}__${s_key}")"

            if [[ ! -f "$result_file" ]]; then
                echo "| ${folder} | ${region} | ❌ No result | - | - | - |"
                continue
            fi

            IFS='|' read -r status md5val length fmt < "$result_file"

            if [[ "$status" == "Exists" ]]; then
                md5_short="${md5val:0:8}..."
                echo "| ${folder} | ${region} | ✅ | \`${md5_short}\` | ${length} | ${fmt} |"
            elif [[ "$status" == "dry-run" ]]; then
                echo "| ${folder} | ${region} | dry-run | - | - | - |"
            else
                echo "| ${folder} | ${region} | ❌ ${status} | - | - | - |"
            fi
        done
        echo ""
    done < "$SECRET_NAMES_FILE"
} | if [[ -n "$OUTPUT_FILE" ]]; then
    tee "$OUTPUT_FILE" > /dev/null
    echo "" >&2
    echo "Report written to ${OUTPUT_FILE}" >&2
else
    cat
fi
