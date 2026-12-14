#!/usr/bin/env python3
"""Check groundcover backend state file. Prints NONE, EXPIRED\t<backend>, or ACTIVE\t<backend>."""

import json
import sys
import time
from pathlib import Path

_DIR = Path(__file__).resolve().parent
if str(_DIR) not in sys.path:
    sys.path.insert(0, str(_DIR))

from switch_backend import (  # noqa: E402
    STATE_TTL_SECONDS,
    find_state_path,
    legacy_state_paths,
    primary_state_path,
)

state_path = find_state_path()

if not state_path.is_file():
    print("NONE")
    sys.exit(0)

try:
    with state_path.open(encoding="utf-8") as f:
        data = json.load(f)
except (json.JSONDecodeError, OSError):
    print("NONE")
    sys.exit(0)

age = int(time.time()) - data.get("switched_at_epoch", 0)
current_backend = data.get("current_backend", "<unknown>")

if age > STATE_TTL_SECONDS:
    state_path.unlink(missing_ok=True)
    for legacy in legacy_state_paths():
        legacy.unlink(missing_ok=True)
    print(f"EXPIRED\t{current_backend}")
else:
    if state_path != primary_state_path():
        primary = primary_state_path()
        primary.parent.mkdir(parents=True, exist_ok=True)
        primary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        state_path.unlink(missing_ok=True)
    print(f"ACTIVE\t{current_backend}")
