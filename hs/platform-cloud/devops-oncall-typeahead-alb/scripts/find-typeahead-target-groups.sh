#!/usr/bin/env bash
# Discover ALB target groups belonging to typeahead-service.
#
# The production alerts filter target groups with the regex `.*typeahea.*`
# (see ALBUnhealthyHostsHighCritical PromQL) — this script mirrors that same
# substring match against real AWS target-group names so results line up
# 1:1 with what fired in VictoriaMetrics/Groundcover.
#
# Usage:
#   find-typeahead-target-groups.sh --region <region> --account-id <id> [--profile <name>] [--output <file>]
#
# Writes a JSON array of {name, arn, loadBalancerArns} to --output (default:
# stdout). Read-only — makes no changes to AWS resources.
set -euo pipefail
export AWS_PAGER=""
export AWS_CLI_AUTO_PROMPT=off

REGION=""
ACCOUNT_ID=""
PROFILE=""
OUTPUT="/dev/stdout"

usage() {
  cat <<EOF
Usage: $(basename "$0") --region <region> --account-id <id> [options]

Required:
  --region        AWS region (e.g. us-east-1)
  --account-id    AWS account ID (e.g. 992382387429)

Optional:
  --profile       AWS CLI profile override (default: auto from account-id)
  --output        File to write JSON to (default: stdout)
  -h, --help      Show this help
EOF
  exit 1
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --region) REGION="$2"; shift 2 ;;
    --account-id) ACCOUNT_ID="$2"; shift 2 ;;
    --profile) PROFILE="$2"; shift 2 ;;
    --output) OUTPUT="$2"; shift 2 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

[[ -z "$REGION" || -z "$ACCOUNT_ID" ]] && usage

get_profile() {
  case "$1" in
    992382387429) echo "production" ;;
    273354670651) echo "preprod" ;;
    703671905811) echo "dev-dplane" ;;
    749425658711) echo "legacy" ;;
    *) echo "default" ;;
  esac
}
[[ -z "$PROFILE" ]] && PROFILE="$(get_profile "$ACCOUNT_ID")"

if ! aws sts get-caller-identity --profile "$PROFILE" --region "$REGION" >/dev/null 2>&1; then
  echo "ERROR: AWS authentication failed for profile '$PROFILE'. Run: aws sso login --profile $PROFILE" >&2
  exit 1
fi

aws elbv2 describe-target-groups \
  --profile "$PROFILE" \
  --region "$REGION" \
  --output json \
| jq -c '
    [ .TargetGroups[]
      | select(.TargetGroupName | test("typeahea"; "i"))
      | {
          name: .TargetGroupName,
          arn: .TargetGroupArn,
          port: .Port,
          healthCheckPath: .HealthCheckPath,
          loadBalancerArns: .LoadBalancerArns
        }
    ]
  ' > "$OUTPUT"

if [[ "$OUTPUT" != "/dev/stdout" ]]; then
  COUNT="$(jq 'length' "$OUTPUT")"
  echo "Found $COUNT typeahead target group(s) -> $OUTPUT"
fi
