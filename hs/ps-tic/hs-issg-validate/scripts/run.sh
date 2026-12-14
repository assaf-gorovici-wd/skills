#!/usr/bin/env bash
set -euo pipefail
# Bootstrap a local venv with dependencies and run validate_issg.py.
# Creates <skill-dir>/.venv on first run.

SKILL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$SKILL_DIR/.venv"

if [ ! -f "$VENV/bin/python" ]; then
  echo "Setting up skill environment (first run only)..." >&2
  PY=""
  for candidate in /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3 python3; do
    if command -v "$candidate" &>/dev/null; then
      PY="$candidate"
      break
    fi
  done
  if [ -z "$PY" ]; then
    echo "Error: python3 not found." >&2
    exit 2
  fi
  $PY -m venv "$VENV"
  "$VENV/bin/pip" install openpyxl -q
  echo "Done." >&2
fi

exec "$VENV/bin/python" "$SKILL_DIR/scripts/validate_issg.py" "$@"
