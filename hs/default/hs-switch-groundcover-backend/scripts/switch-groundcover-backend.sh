#!/usr/bin/env bash
set -euo pipefail

TARGET_BACKEND="${1:-}"
if [[ -z "${TARGET_BACKEND}" ]]; then
  echo "Usage: $0 <backend-id>"
  exit 1
fi

SCRIPTS_DIR="$(dirname "$0")"

if [[ ! -f "${HOME}/.cursor/mcp.json" && ! -f "${HOME}/.claude.json" ]]; then
  echo "Error: neither ${HOME}/.cursor/mcp.json nor ${HOME}/.claude.json found"
  exit 1
fi

python3 "${SCRIPTS_DIR}/switch_backend.py" "${TARGET_BACKEND}"

echo "GROUND COVER BACKEND SWITCH: -> ${TARGET_BACKEND}"
GRACE_SECONDS="${MCP_RECONNECT_GRACE_SECONDS:-12}"
echo "MCP config updated (~/.cursor/mcp.json and/or ~/.claude.json). Waiting ${GRACE_SECONDS}s for automatic MCP reconnect..."
sleep "${GRACE_SECONDS}"
echo "Reconnect grace period finished. Verifying MCP config integrity..."

VERIFY_RESULT="$(python3 "${SCRIPTS_DIR}/switch_backend.py" verify "${TARGET_BACKEND}")"

VERIFY_STATUS="${VERIFY_RESULT%%$'\t'*}"
VERIFY_DETAIL="${VERIFY_RESULT#*$'\t'}"

if [[ "${VERIFY_STATUS}" == "OK" ]]; then
  echo "GROUND COVER BACKEND VERIFY: OK (${VERIFY_DETAIL})"
else
  echo "GROUND COVER BACKEND VERIFY: FAIL — ${VERIFY_DETAIL}"
  echo "ABORT: MCP config was externally modified during the reconnect window."
  echo "Do NOT run any Groundcover MCP queries — the active backend is unreliable."
  echo "Next steps: run release-groundcover-backend.sh to clean up state, inform the user, and ask whether to retry."
  exit 2
fi
