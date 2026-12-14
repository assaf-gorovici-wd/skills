#!/usr/bin/env bash
# init-cps-suv.sh
#
# Initializes the HiredScore CPS configuration on a Workday SUV.
#
# Prerequisites (run directly on the SUV):
#   1. CPS Core container is running:  docker ps | grep cps
#   2. jq is installed
#
# Usage:
#   chmod +x init-cps-suv.sh
#   ./init-cps-suv.sh
#
# What this script does:
#   1. Verifies the HiredscoreProxyTenantMappingConfiguration schema is deployed
#   2. Ensures the HIREDSCORE-INGRESS namespace exists (creates it if missing)
#   3. Creates (or verifies) the "suv" config entry
#   4. Restarts Galahad so it picks up the new CPS config immediately
#   5. Ensures the HiredscoreStatefulTenantFeatureConfiguration record Agent
#      Forge's HiredscoreProxyClient reads exists (creates it with the full
#      required property set if missing; merges just its own property in
#      if the record already exists)
# ---------------------------------------------------------------------------

set -euo pipefail

# ── Configuration ────────────────────────────────────────────────────────────
CPS_BASE_URL="http://localhost:17060"
NAMESPACE="HIREDSCORE-INGRESS"
CONFIG_TYPE="HiredscoreProxyTenantMappingConfiguration"
CONFIG_NAME="suv"

# ServiceSNI on SUV: use full URI with https:// prefix.
# On SUV, Galahad does not prepend the scheme automatically (no full Venice mesh),
# so hostname-only values cause "Cannot determine request scheme" errors.
# In prod/preprod (Venice mesh), hostname-only is correct.
SERVICE_SNI="https://envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"

# HiredscoreStatefulTenantFeatureConfiguration wires up Agent Forge's
# HiredscoreProxyClient: FEATURES_PROPERTY_KEY resolves to the hs-servicename
# used for the HS Ingress Proxy call. Real dev/cust tenants get this record
# from normal tenant onboarding; SUVs never go through onboarding, so it must
# be bootstrapped here. Config name is "<tier>-<tenant>" with a "<tier>-default"
# fallback — SUVs always resolve to tier "dev" (proxy-tenant-mapping-rw's own
# StatefulTierFromEnvironment defaults any unrecognized environment, SUV
# included, to "dev" — there is no separate "suv" tier), so "dev-default"
# covers any tenant AIX sends here.
#
# The schema has no optional properties — every key below must be present on
# a freshly created record or CPS rejects the write with a validation error.
# On an existing record we merge, preserving whatever other services already
# wrote, and only set/overwrite our own key.
FEATURES_NAMESPACE="HIREDSCORE-STATEFUL-TENANT-FEATURES"
FEATURES_TYPE="HiredscoreStatefulTenantFeatureConfiguration"
FEATURES_CONFIG_NAME="dev-default"
FEATURES_PROPERTY_KEY="RecruitingAgentSvcAgenticTools"
FEATURES_PROPERTY_VALUE="agentic-tools"
# Full required-property set for a fresh record (used only when nothing
# exists yet at FEATURES_CONFIG_NAME — see proxy-tenant-mapping-rw's
# HiredscoreStatefulTenantFeatureConfiguration schema for the authoritative list).
FEATURES_DEFAULT_PROPERTIES=$(cat <<'EOF'
{
  "ApplicationDisplayName": "HiredScore",
  "Version": "1.0.0",
  "Tier": "dev",
  "WdTenantName": "",
  "HmtaIsGoS": "false",
  "SpotlightIsGoS": "false",
  "FetchIsGoS": "false",
  "TalentMobilityIsGoS": "false",
  "RecruitingAgentIsGoS": "true",
  "HSGeneralConfigIsGos": "false",
  "HmtaSvcHmta": "hs-hmta-gos",
  "SpotlightSvcSpotlight": "hs-spotlight-gos",
  "RecruitingAgentSvcAgenticTools": "agentic-tools",
  "RecruitingAgentSvcTeamsApi": "hs-teamsapi-gos",
  "FetchSvcFetch": "hs-fetch",
  "HSGeneralConfigSvcConfigurationAPIFactory": "hs-generalconfig-gos"
}
EOF
)

# ── Helpers ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

log_step()    { echo -e "\n${CYAN}${BOLD}▶ $*${NC}"; }
log_ok()      { echo -e "  ${GREEN}✔ $*${NC}"; }
log_warn()    { echo -e "  ${YELLOW}⚠ $*${NC}"; }
log_error()   { echo -e "  ${RED}✖ $*${NC}"; }

die() {
  echo -e "\n${RED}${BOLD}FAILED:${NC} $*\n"
  exit 1
}

succeed() {
  echo -e "\n${GREEN}${BOLD}SUCCESS:${NC} $*\n"
}

# Wrapper: run a curl call, capture HTTP status and body separately.
# Usage: cps_curl <method> <path> [<data>]
cps_curl() {
  local method="$1"
  local path="$2"
  local data="${3:-}"
  local args=(-s -o /tmp/cps_body.txt -w "%{http_code}" -X "$method")

  args+=(-H "Content-Type: application/json")
  args+=(-H "authentication: ID 123")
  [[ -n "$data" ]] && args+=(-d "$data")

  local http_code
  http_code=$(curl "${args[@]}" "${CPS_BASE_URL}${path}")
  echo "$http_code"
}

# ── Step 0: Connectivity check ────────────────────────────────────────────────
log_step "Step 0 — Checking CPS Core connectivity (${CPS_BASE_URL})"

http_code=$(cps_curl GET "/v1/namespaces" 2>/dev/null) || \
  die "Cannot reach CPS Core at ${CPS_BASE_URL}. Is CPS Core running?\n  docker ps | grep cps"

if [[ "$http_code" != "200" ]]; then
  die "CPS Core returned HTTP ${http_code}. Check that the CPS Core container is healthy: docker ps | grep cps"
fi
log_ok "CPS Core is reachable"

# ── Step 1: Verify schema is deployed ─────────────────────────────────────────
# Note: There is no /v1/types endpoint in CPS V1 API. To check if a schema
# exists, query configs of that type — an error response means the type is unknown.
log_step "Step 1 — Verifying schema '${CONFIG_TYPE}' is deployed"

http_code=$(cps_curl GET "/v1/configs/${CONFIG_TYPE}?namespace=${NAMESPACE}")

if grep -q "Unknown configuration type\|unknown.*type\|not.*found.*type" /tmp/cps_body.txt 2>/dev/null; then
  die "Schema '${CONFIG_TYPE}' not found in CPS.\nDeploy the schema first (via cps-metadata repo), then re-run this script."
fi
log_ok "Schema '${CONFIG_TYPE}' is deployed (or namespace not yet created)"

# ── Step 2: Ensure namespace exists ───────────────────────────────────────────
log_step "Step 2 — Ensuring namespace '${NAMESPACE}' exists"

http_code=$(cps_curl GET "/v1/namespaces")

if grep -q "\"${NAMESPACE}\"" /tmp/cps_body.txt 2>/dev/null; then
  log_ok "Namespace '${NAMESPACE}' already exists"
else
  log_warn "Namespace '${NAMESPACE}' not found — creating..."
  http_code=$(cps_curl POST "/v1/namespaces" "{\"name\":\"${NAMESPACE}\"}")
  if [[ "$http_code" == "200" || "$http_code" == "201" ]]; then
    log_ok "Namespace '${NAMESPACE}' created successfully"
  else
    die "Failed to create namespace '${NAMESPACE}' (HTTP ${http_code}).\nResponse: $(cat /tmp/cps_body.txt)"
  fi
fi

# ── Step 3: Check if config already exists ────────────────────────────────────
log_step "Step 3 — Checking if config '${CONFIG_NAME}' already exists"

http_code=$(cps_curl GET "/v1/configs/${CONFIG_TYPE}/${CONFIG_NAME}?namespace=${NAMESPACE}")

# CPS's search-by-name GET returns HTTP 200 with an empty "content" array when the
# config is absent, so presence has to be read off the body rather than the status
# code — otherwise a fresh SUV looks like it already has the config.
write_ingress_config=true
if [[ "$http_code" == "200" ]] && jq -e '.content[0]' /tmp/cps_body.txt >/dev/null 2>&1; then
  log_warn "Config '${CONFIG_NAME}' already exists. Current value:"
  cat /tmp/cps_body.txt | jq . 2>/dev/null || cat /tmp/cps_body.txt
  echo
  read -rp "  Overwrite existing config? [y/N] " confirm
  if [[ ! "$confirm" =~ ^[Yy]$ ]]; then
    echo "  Leaving existing config unchanged."
    write_ingress_config=false
  else
    log_warn "Overwriting existing config..."
  fi
fi

# ── Step 4: Create (or overwrite) the SUV config ──────────────────────────────
# Declining the overwrite above skips this write only. Steps 6-7 provision a
# different namespace that the caller never had an opinion about, so the script
# must not exit here.
if [[ "$write_ingress_config" == true ]]; then
  log_step "Step 4 — Creating config '${CONFIG_NAME}' in namespace '${NAMESPACE}'"

  PAYLOAD=$(cat <<EOF
[{
  "references": {},
  "name": "${CONFIG_NAME}",
  "type": "${CONFIG_TYPE}",
  "namespace": "${NAMESPACE}",
  "properties": {
    "ApplicationDisplayName": "HiredScore",
    "WdEnvironmentName": "suv",
    "ServiceSNI": "${SERVICE_SNI}"
  }
}]
EOF
)

  http_code=$(cps_curl POST "/v1/configs?namespace=${NAMESPACE}" "$PAYLOAD")

  if [[ "$http_code" == "200" || "$http_code" == "201" ]]; then
    log_ok "Config '${CONFIG_NAME}' created (HTTP ${http_code})"
  else
    die "Failed to create config (HTTP ${http_code}).\nResponse: $(cat /tmp/cps_body.txt)"
  fi
else
  log_step "Step 4 — Skipped (existing config left unchanged)"
fi

# ── Step 5: Verify config was written correctly ────────────────────────────────
log_step "Step 5 — Verifying config was written correctly"

http_code=$(cps_curl GET "/v1/configs/${CONFIG_TYPE}/${CONFIG_NAME}?namespace=${NAMESPACE}")

if [[ "$http_code" != "200" ]]; then
  die "Verification GET returned HTTP ${http_code} — config may not have been saved."
fi

echo "  Config as stored in CPS:"
cat /tmp/cps_body.txt | jq . 2>/dev/null || cat /tmp/cps_body.txt

# Check ServiceSNI value in response
if grep -q "${SERVICE_SNI}" /tmp/cps_body.txt; then
  log_ok "ServiceSNI value confirmed: ${SERVICE_SNI}"
else
  log_warn "ServiceSNI value not found in response — verify manually."
fi

# ── Step 6: Ensure HiredscoreStatefulTenantFeatureConfiguration exists ────────
# This record is shared across every product/service pair for the tenant, so
# other properties may already be on it (e.g. from other services' testing) —
# merge our property in rather than overwriting the whole object.
log_step "Step 6 — Ensuring '${FEATURES_CONFIG_NAME}' has '${FEATURES_PROPERTY_KEY}' (namespace '${FEATURES_NAMESPACE}')"

http_code=$(cps_curl GET "/v1/namespaces")
if grep -q "\"${FEATURES_NAMESPACE}\"" /tmp/cps_body.txt 2>/dev/null; then
  log_ok "Namespace '${FEATURES_NAMESPACE}' already exists"
else
  log_warn "Namespace '${FEATURES_NAMESPACE}' not found — creating..."
  http_code=$(cps_curl POST "/v1/namespaces" "{\"name\":\"${FEATURES_NAMESPACE}\"}")
  if [[ "$http_code" == "200" || "$http_code" == "201" ]]; then
    log_ok "Namespace '${FEATURES_NAMESPACE}' created successfully"
  else
    die "Failed to create namespace '${FEATURES_NAMESPACE}' (HTTP ${http_code}).\nResponse: $(cat /tmp/cps_body.txt)"
  fi
fi

http_code=$(cps_curl GET "/v1/configs/${FEATURES_TYPE}/${FEATURES_CONFIG_NAME}?namespace=${FEATURES_NAMESPACE}")

# CPS's search-by-name GET returns HTTP 200 with an empty "content" array when
# the config is absent, so check totalElements rather than the status code.
if [[ "$http_code" == "200" ]] && jq -e '.content[0]' /tmp/cps_body.txt >/dev/null 2>&1; then
  EXISTING_PROPERTIES=$(jq -c '.content[0].properties // {}' /tmp/cps_body.txt)
  log_ok "Config '${FEATURES_CONFIG_NAME}' already exists — merging property"
else
  EXISTING_PROPERTIES="{}"
  log_warn "Config '${FEATURES_CONFIG_NAME}' not found — creating with full default property set"
fi

# Defaults, then whatever already exists (preserves other services' values),
# then our own key always wins.
MERGED_PROPERTIES=$(jq -c --argjson defaults "$FEATURES_DEFAULT_PROPERTIES" \
  --arg k "$FEATURES_PROPERTY_KEY" --arg v "$FEATURES_PROPERTY_VALUE" \
  '$defaults + . + {($k): $v}' <<< "$EXISTING_PROPERTIES")

FEATURES_PAYLOAD=$(jq -n \
  --arg name "$FEATURES_CONFIG_NAME" \
  --arg type "$FEATURES_TYPE" \
  --arg ns "$FEATURES_NAMESPACE" \
  --argjson props "$MERGED_PROPERTIES" \
  '[{references: {}, name: $name, type: $type, namespace: $ns, properties: $props}]')

http_code=$(cps_curl POST "/v1/configs?namespace=${FEATURES_NAMESPACE}" "$FEATURES_PAYLOAD")

if [[ "$http_code" == "200" || "$http_code" == "201" ]]; then
  log_ok "Config '${FEATURES_CONFIG_NAME}' upserted (HTTP ${http_code})"
else
  die "Failed to upsert config '${FEATURES_CONFIG_NAME}' (HTTP ${http_code}).\nResponse: $(cat /tmp/cps_body.txt)"
fi

http_code=$(cps_curl GET "/v1/configs/${FEATURES_TYPE}/${FEATURES_CONFIG_NAME}?namespace=${FEATURES_NAMESPACE}")
if [[ "$http_code" != "200" ]]; then
  die "Verification GET returned HTTP ${http_code} — config may not have been saved."
fi
echo "  Config as stored in CPS:"
cat /tmp/cps_body.txt | jq . 2>/dev/null || cat /tmp/cps_body.txt

# ── Step 7: Restart Galahad ───────────────────────────────────────────────────
log_step "Step 7 — Restarting Galahad to clear CPS cache"
echo "  Galahad caches CPS responses (TTL ~24h). A restart is required to pick up the new config."
echo ""

# Detect running Galahad container name
GALAHAD_CONTAINER=$(docker ps --format '{{.Names}}' 2>/dev/null | grep -iE 'galahad' | head -1 || true)

if [[ -z "$GALAHAD_CONTAINER" ]]; then
  log_warn "No running Galahad container detected automatically."
  echo "  Run manually on the SUV:"
  echo ""
  echo "    docker ps | grep -i galahad"
  echo "    docker restart <galahad-container-name>"
  echo ""
else
  echo "  Found Galahad container: ${GALAHAD_CONTAINER}"
  read -rp "  Restart '${GALAHAD_CONTAINER}' now? [Y/n] " restart_confirm
  if [[ ! "$restart_confirm" =~ ^[Nn]$ ]]; then
    docker restart "${GALAHAD_CONTAINER}" && \
      log_ok "Galahad restarted: ${GALAHAD_CONTAINER}" || \
      log_warn "docker restart failed — restart Galahad manually."
  else
    log_warn "Skipping Galahad restart — remember to restart it manually."
  fi
fi

# ── Done ──────────────────────────────────────────────────────────────────────
succeed "CPS SUV initialization complete

  Namespace : ${NAMESPACE}
  Config    : ${CONFIG_NAME}
  Type      : ${CONFIG_TYPE}
  ServiceSNI: ${SERVICE_SNI}

  Namespace : ${FEATURES_NAMESPACE}
  Config    : ${FEATURES_CONFIG_NAME}
  Type      : ${FEATURES_TYPE}
  Property  : ${FEATURES_PROPERTY_KEY}=${FEATURES_PROPERTY_VALUE}

  Next steps:
    • Verify Galahad routing by sending a test request through the SUV
    • Check Galahad app logs (not docker logs):
      docker exec galahad sh -c 'tail -200 /usr/local/workday-galahad/logs/galahad.log | grep -iE \"cps|hiredscore|SNI|error\"'
    • Swagger UI: http://localhost:17060/swagger-ui.html"
