#!/usr/bin/env python3
"""Remove the groundcover backend state lock — does NOT modify MCP configs."""

import json
import sys
from pathlib import Path

_DIR = Path(__file__).resolve().parent
if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))

from switch_backend import (  # noqa: E402
    find_state_path,
    legacy_state_paths,
    primary_state_path,
)

state_path = find_state_path()

if not state_path.is_file():
    print("<no-state>", file=sys.stdout)
    sys.exit(0)

try:
    with state_path.open(encoding="utf-8") as f:
        data = json.load(f)
except (json.JSONDecodeError, OSError):
    state_path.unlink(missing_ok=True)
    for legacy in legacy_state_paths():
        legacy.unlink(missing_ok=True)
    print("<unknown>")
    sys.exit(0)

current_backend = data.get("current_backend", "<unknown>")
state_path.unlink(missing_ok=True)
for legacy in legacy_state_paths():
    legacy.unlink(missing_ok=True)
primary_state_path().unlink(missing_ok=True)
print(current_backend)
