#!/usr/bin/env bash
# AWS-side deterministic health check for ONE Amazon MQ (RabbitMQ) broker.
#
# Checks (via aws-cli, read-only):
#   - aws mq list-brokers  -- resolve broker-id from a name hint (broker names
#     follow "${environment}-${cell}-mq-${service}", see
#     terragrunt/modules/aws/rabbitmq/main.tf local.broker_name; the hint may
#     also just be the rabbitmq_cluster label or a partial match)
#   - aws mq describe-broker --broker-id <id>
#       .BrokerState            -- must be RUNNING; REBOOT_IN_PROGRESS /
#                                  CREATION_IN_PROGRESS explain a transient gap
#       .PendingMaintenanceAction (deprecated field on some engine versions,
#                                  best-effort)
#       .Logs.General           -- confirms CloudWatch logging is on (helps
#                                  the runbook step that greps broker logs)
#
# Usage:
#   check-amazonmq-broker.sh --broker-name-hint <name-or-rabbitmq-cluster> --region <region> --output-dir <dir> [--profile <aws-profile>]
#
# Writes <output-dir>/broker_health.json (always, even on partial failure)
# with shape:
#   { "brokerNameHint": "...", "region": "...", "checkedAt": "<ISO8601>",
#     "findings": [ { "priority": "P0|P1|P2|P3", "object": "broker/<name>",
#                     "reason": "...", "evidence": "..." } ],
#     "counts": { "P0": n, "P1": n, "P2": n, "P3": n } }
set -uo pipefail

export AWS_PAGER=""
export AWS_CLI_AUTO_PROMPT=off

HINT=""
REGION=""
OUT_DIR=""
PROFILE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --broker-name-hint) HINT="$2"; shift 2 ;;
    --region)           REGION="$2"; shift 2 ;;
    --output-dir)       OUT_DIR="$2"; shift 2 ;;
    --profile)          PROFILE="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$HINT" || -z "$REGION" || -z "$OUT_DIR" ]]; then
  echo "Usage: $0 --broker-name-hint <name> --region <region> --output-dir <dir> [--profile <profile>]" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/broker_health.json"
AWS_ARGS=(--region "$REGION")
[[ -n "$PROFILE" ]] && AWS_ARGS+=(--profile "$PROFILE")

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
    --arg hint "$HINT" --arg region "$REGION" \
    --argjson findings "$FINDINGS_JSON" \
    --argjson p0 "$P0" --argjson p1 "$P1" --argjson p2 "$P2" --argjson p3 "$P3" \
    '{brokerNameHint:$hint, region:$region, checkedAt:(now|todate), findings:$findings, counts:{P0:$p0,P1:$p1,P2:$p2,P3:$p3}}' \
    > "$OUT_FILE"
  echo "Wrote $OUT_FILE (P0=$P0 P1=$P1 P2=$P2 P3=$P3)"
  exit "$exit_code"
}

if ! command -v aws >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then
  add_finding "P1" "n/a" "missing aws-cli/jq on runner" "tooling unavailable -- cannot verify broker state"
  write_and_exit 1
fi

if ! aws sts get-caller-identity "${AWS_ARGS[@]}" >/dev/null 2>&1; then
  add_finding "P1" "broker/${HINT}" "AWS authentication failed" \
    "aws sts get-caller-identity failed for region ${REGION} (profile: ${PROFILE:-default}) -- check SSO/credentials, cannot confirm broker state"
  write_and_exit 1
fi

BROKERS_JSON="$(aws mq list-brokers "${AWS_ARGS[@]}" --output json 2>/dev/null || echo '{"BrokerSummaries":[]}')"
BROKER_COUNT="$(echo "$BROKERS_JSON" | jq '.BrokerSummaries | length')"

if [[ "$BROKER_COUNT" -eq 0 ]]; then
  add_finding "P1" "broker/${HINT}" "aws mq list-brokers returned no brokers in ${REGION}" \
    "either wrong region/account for this hint, or aws-cli lacks mq:ListBrokers permission"
  write_and_exit 1
fi

# Match by substring against BrokerName (broker names embed env/cell/service,
# e.g. production-0000-mq-brain; rabbitmq_cluster labels may use underscores
# where broker names use hyphens, so normalize both before matching).
NORM_HINT="$(echo "$HINT" | tr '_.' '--' | tr '[:upper:]' '[:lower:]')"
BROKER_ID="$(echo "$BROKERS_JSON" | jq -r --arg h "$NORM_HINT" '
  [.BrokerSummaries[] | (.BrokerName | ascii_downcase | gsub("[_.]"; "-")) as $n
   | select(($n | contains($h)) or ($h | contains($n)))]
  | sort_by(-(.BrokerName | length)) | .[0].BrokerId // ""')"

if [[ -z "$BROKER_ID" ]]; then
  ALL_NAMES="$(echo "$BROKERS_JSON" | jq -r '[.BrokerSummaries[].BrokerName] | join(", ")')"
  add_finding "P2" "broker/${HINT}" "no broker name matched hint '${HINT}' by substring" \
    "candidates in ${REGION}: ${ALL_NAMES} -- verify region/hint or match manually via aws mq list-brokers"
  write_and_exit 1
fi

DESC_JSON="$(aws mq describe-broker "${AWS_ARGS[@]}" --broker-id "$BROKER_ID" --output json 2>/dev/null || echo '{}')"
if [[ "$DESC_JSON" == "{}" ]]; then
  add_finding "P1" "broker/${BROKER_ID}" "aws mq describe-broker failed" "matched broker-id ${BROKER_ID} but describe-broker returned no data"
  write_and_exit 1
fi

BROKER_NAME="$(echo "$DESC_JSON" | jq -r '.BrokerName // "unknown"')"
STATE="$(echo "$DESC_JSON" | jq -r '.BrokerState // "UNKNOWN"')"
ENGINE_TYPE="$(echo "$DESC_JSON" | jq -r '.EngineType // "unknown"')"
ENGINE_VERSION="$(echo "$DESC_JSON" | jq -r '.EngineVersion // "unknown"')"
DEPLOYMENT_MODE="$(echo "$DESC_JSON" | jq -r '.DeploymentMode // "unknown"')"

case "$STATE" in
  RUNNING)
    ;;
  REBOOT_IN_PROGRESS|CREATION_IN_PROGRESS|RESTART_FAILURE)
    add_finding "P2" "broker/${BROKER_NAME}" "broker state is ${STATE}" \
      "engine=${ENGINE_TYPE} ${ENGINE_VERSION}, deploymentMode=${DEPLOYMENT_MODE} -- likely a rolling maintenance reboot; matches rabbitmq_maintenance_suppression label if within a maintenance window. A prolonged REBOOT_IN_PROGRESS (>10m) escalates to P1."
    ;;
  *)
    add_finding "P0" "broker/${BROKER_NAME}" "broker state is ${STATE} (not RUNNING)" \
      "engine=${ENGINE_TYPE} ${ENGINE_VERSION}, deploymentMode=${DEPLOYMENT_MODE} -- broker is not serving traffic; this alone explains a metrics scrape failure"
    ;;
esac

# Pending maintenance / upgrade action, when present (engine-version dependent field).
PENDING="$(echo "$DESC_JSON" | jq -r '.PendingEngineVersion // .PendingHostInstanceType // ""')"
if [[ -n "$PENDING" ]]; then
  add_finding "P3" "broker/${BROKER_NAME}" "broker has a pending change queued (applies at next maintenance window)" \
    "pending=${PENDING} -- informational, not itself a cause of the current scrape failure unless a maintenance window is active now"
fi

INSTANCES_COUNT="$(echo "$DESC_JSON" | jq '.BrokerInstances | length')"
if [[ "$INSTANCES_COUNT" -eq 0 ]]; then
  add_finding "P0" "broker/${BROKER_NAME}" "BrokerInstances is empty" \
    "describe-broker returned zero instances while state=${STATE} -- broker has no active endpoints"
fi

LOGS_GENERAL="$(echo "$DESC_JSON" | jq -r '.Logs.General // false')"
if [[ "$LOGS_GENERAL" != "true" ]]; then
  add_finding "P3" "broker/${BROKER_NAME}" "CloudWatch general logging disabled" \
    "Logs.General=${LOGS_GENERAL} -- root-causing via broker logs (RabbitMQ auth/connection errors) will require enabling logging first"
fi

if [[ ${#FINDINGS[@]} -eq 0 ]]; then
  add_finding "P3" "broker/${BROKER_NAME}" "broker healthy per describe-broker" \
    "state=RUNNING, ${INSTANCES_COUNT} instance(s) -- AWS side looks fine; check scripts/check-scrape-config.sh for the k8s/network side"
fi

write_and_exit 0
