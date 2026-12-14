#!/usr/bin/env bash
set -euo pipefail

SCRIPTS_DIR="$(dirname "$0")"

CURRENT_BACKEND="$(python3 "${SCRIPTS_DIR}/release_state.py")"
echo "GROUND COVER BACKEND RELEASED: ${CURRENT_BACKEND} (MCP config unchanged)"
