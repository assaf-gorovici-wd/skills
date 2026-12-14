#!/usr/bin/env bash
#
# create-legacy-alpaca-truststore.sh
#
# Manually provisions a HiredScore "legacy account" Alpaca truststore
# (KMS CMK + alias + empty Secrets Manager secret + resource policies)
# in the legacy AWS account 749425658711.
#
# Mirrors what `modules/aws/alpaca` produces with:
#   create_keystore   = false
#   create_truststore = true
#   name_override     = "<env>-0000-alpaca"
#
# Default target: hiredscore-legacy-preprod-eu-central-1
#   (preprod / eu-central-1, secret prefix preprod/0000/alpaca/truststore)
#
# Usage:
#   ./create-legacy-alpaca-truststore.sh \
#       --profile legacy-admin \
#       [--env preprod] \
#       [--region eu-central-1] \
#       [--account 749425658711] \
#       [--provisioner-arn arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod] \
#       [--dry-run]
#
# After it runs, copy the key_arn / secret_arn lines into a PR on
# sppr/alpaca-publisher -> platsec_config/prod/truststore.yml under
# `hiredscore-legacy-<env>-<region>` (legacy production EU uses the
# `-de-` quirk: `hiredscore-legacy-production-de-eu-central-1`).
#
# Idempotency:
#   - KMS alias presence is checked; if `alias/<env>-0000-alpaca-kms-truststore`
#     already exists in the region, the script aborts before creating anything.
#   - Same check for the Secrets Manager secret name.
#   - On any failure between create-key and put-resource-policy, the script
#     prints the partially-created resource IDs so they can be cleaned up
#     manually (`kms schedule-key-deletion`, `secretsmanager delete-secret`).

set -euo pipefail

PROFILE=""
ENV="preprod"
REGION="eu-central-1"
ACCOUNT="749425658711"
PROVISIONER_ARN="arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod"
DRY_RUN=0

usage() {
  sed -n '2,33p' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)         PROFILE="$2"; shift 2 ;;
    --env)             ENV="$2"; shift 2 ;;
    --region)          REGION="$2"; shift 2 ;;
    --account)         ACCOUNT="$2"; shift 2 ;;
    --provisioner-arn) PROVISIONER_ARN="$2"; shift 2 ;;
    --dry-run)         DRY_RUN=1; shift ;;
    -h|--help)         usage 0 ;;
    *) echo "Unknown arg: $1" >&2; usage 1 ;;
  esac
done

[[ -n "$PROFILE" ]] || { echo "ERROR: --profile is required" >&2; exit 2; }

BASE_NAME="${ENV}-0000-alpaca"
SECRET_PREFIX="${ENV}/0000/alpaca"
SECRET_NAME="${SECRET_PREFIX}/truststore"
ALIAS_NAME="alias/${BASE_NAME}-kms-truststore"
KMS_DESCRIPTION="${BASE_NAME}-kms-truststore"

COMMON=(--profile "$PROFILE" --region "$REGION")

echo "===================================================================="
echo "Plan"
echo "  Profile           : $PROFILE"
echo "  Account           : $ACCOUNT"
echo "  Region            : $REGION"
echo "  Environment       : $ENV"
echo "  Provisioner role  : $PROVISIONER_ARN"
echo
echo "  KMS description   : $KMS_DESCRIPTION"
echo "  KMS alias         : $ALIAS_NAME"
echo "  Secret name       : $SECRET_NAME"
echo "  Encryption ctx    : kms:EncryptionContext:SecretARN like"
echo "                      arn:aws:secretsmanager:$REGION:$ACCOUNT:secret:${SECRET_PREFIX}/truststore*"
echo "===================================================================="

# ----- pre-flight: confirm we're in the right account -----------------------
WHOAMI_ACCT=$(aws sts get-caller-identity "${COMMON[@]}" --query Account --output text)
if [[ "$WHOAMI_ACCT" != "$ACCOUNT" ]]; then
  echo "ERROR: profile $PROFILE resolved to account $WHOAMI_ACCT, expected $ACCOUNT" >&2
  exit 3
fi
echo "[ok] sts get-caller-identity -> $WHOAMI_ACCT"

# ----- pre-flight: alias and secret must not exist --------------------------
if aws kms list-aliases "${COMMON[@]}" --query "Aliases[?AliasName=='$ALIAS_NAME'] | length(@)" --output text | grep -qv '^0$'; then
  echo "ERROR: KMS alias $ALIAS_NAME already exists in $REGION" >&2
  exit 4
fi
echo "[ok] KMS alias $ALIAS_NAME does not exist yet"

if aws secretsmanager describe-secret "${COMMON[@]}" --secret-id "$SECRET_NAME" >/dev/null 2>&1; then
  echo "ERROR: Secrets Manager secret $SECRET_NAME already exists in $REGION" >&2
  exit 5
fi
echo "[ok] Secret $SECRET_NAME does not exist yet"

if [[ "$DRY_RUN" == "1" ]]; then
  echo
  echo "[dry-run] All preconditions passed. No AWS changes performed."
  exit 0
fi

# ----- policy files (in a temp dir we clean up) -----------------------------
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

KMS_POLICY_FILE="$TMP/kms-truststore-policy.json"
SECRET_POLICY_FILE="$TMP/secret-policy.json"

cat > "$KMS_POLICY_FILE" <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "Enable IAM User Permissions",
      "Effect": "Allow",
      "Principal": { "AWS": "arn:aws:iam::${ACCOUNT}:root" },
      "Action": "kms:*",
      "Resource": "*"
    },
    {
      "Sid": "Allow Alpaca Provisioner",
      "Effect": "Allow",
      "Principal": { "AWS": "${PROVISIONER_ARN}" },
      "Action": ["kms:Encrypt", "kms:GenerateDataKey"],
      "Resource": "*",
      "Condition": {
        "StringEquals": {
          "kms:ViaService": "secretsmanager.${REGION}.amazonaws.com"
        },
        "StringLike": {
          "kms:EncryptionContext:SecretARN": "arn:aws:secretsmanager:${REGION}:${ACCOUNT}:secret:${SECRET_PREFIX}/truststore*"
        }
      }
    }
  ]
}
EOF

cat > "$SECRET_POLICY_FILE" <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AlpacaPublisherSecretAccess",
      "Effect": "Allow",
      "Principal": { "AWS": "${PROVISIONER_ARN}" },
      "Action": ["secretsmanager:PutSecretValue", "secretsmanager:UpdateSecret"],
      "Resource": "*"
    }
  ]
}
EOF

# ----- 1) create KMS CMK ----------------------------------------------------
echo
echo "[1/5] aws kms create-key ..."
KEY_ID=$(aws kms create-key "${COMMON[@]}" \
  --description "$KMS_DESCRIPTION" \
  --policy "file://$KMS_POLICY_FILE" \
  --tags "TagKey=Name,TagValue=${BASE_NAME}-kms-truststore" \
  --query 'KeyMetadata.KeyId' --output text)
echo "      KeyId  = $KEY_ID"

# trap from here on prints partial state on failure
on_err() {
  echo
  echo "!!! Script aborted. Partially created resources:"
  echo "    KMS KeyId       : ${KEY_ID:-<none>}"
  echo "    Secret name     : ${SECRET_NAME}"
  echo "    Clean up with:"
  echo "      aws kms schedule-key-deletion ${COMMON[*]} --key-id $KEY_ID --pending-window-in-days 7"
  echo "      aws secretsmanager delete-secret ${COMMON[*]} --secret-id $SECRET_NAME --force-delete-without-recovery   # only if step 4 ran"
}
trap on_err ERR

KEY_ARN=$(aws kms describe-key "${COMMON[@]}" --key-id "$KEY_ID" --query 'KeyMetadata.Arn' --output text)
echo "      KeyArn = $KEY_ARN"

# ----- 2) enable annual rotation -------------------------------------------
echo
echo "[2/5] aws kms enable-key-rotation ..."
aws kms enable-key-rotation "${COMMON[@]}" --key-id "$KEY_ID"

# ----- 3) create alias -----------------------------------------------------
echo
echo "[3/5] aws kms create-alias ..."
aws kms create-alias "${COMMON[@]}" \
  --alias-name "$ALIAS_NAME" \
  --target-key-id "$KEY_ID"

# ----- 4) create Secrets Manager secret ------------------------------------
echo
echo "[4/5] aws secretsmanager create-secret ..."
SECRET_ARN=$(aws secretsmanager create-secret "${COMMON[@]}" \
  --name "$SECRET_NAME" \
  --description "Truststore for ${BASE_NAME}" \
  --kms-key-id "$KEY_ARN" \
  --tags "Key=Name,Value=${BASE_NAME}-truststore-secret" \
  --query 'ARN' --output text)
echo "      SecretArn = $SECRET_ARN"

# ----- 5) attach secret resource policy ------------------------------------
echo
echo "[5/5] aws secretsmanager put-resource-policy ..."
aws secretsmanager put-resource-policy "${COMMON[@]}" \
  --secret-id "$SECRET_ARN" \
  --resource-policy "file://$SECRET_POLICY_FILE" >/dev/null

# ----- output for the alpaca-publisher PR ----------------------------------
INSTANCE_NAME="hiredscore-legacy-${ENV}-${REGION}"
echo
echo "===================================================================="
echo "Done. Add the following entry to sppr/alpaca-publisher"
echo "  -> platsec_config/prod/truststore.yml"
echo
echo "${INSTANCE_NAME}:"
echo "  - key_arn:    ${KEY_ARN}"
echo "    secret_arn: ${SECRET_ARN}"
echo
echo "Note: legacy production / eu-central-1 uses the historical instance"
echo "      name 'hiredscore-legacy-production-de-eu-central-1' (with -de-)."
echo "      Adjust the key if you are creating that one."
echo "===================================================================="
