#!/usr/bin/env python3
"""Patch Groundcover X-Backend-Id in Cursor and Claude MCP configs; write state lock."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HEADER_PREFIX = "X-Backend-Id:"
GROUNDCOVER_SERVER = "groundcover"
STATE_TTL_SECONDS = int(os.environ.get("GROUNDCOVER_STATE_TTL_SECONDS", "3600"))


def _home() -> Path:
    override = os.environ.get("GROUNDCOVER_MCP_HOME")
    return Path(override).expanduser() if override else Path.home()


def primary_state_path(home: Path | None = None) -> Path:
    root = home or _home()
    return root / ".config" / "hs-ai-knowledge" / ".groundcover-backend-state.json"


def legacy_state_paths(home: Path | None = None) -> list[Path]:
    root = home or _home()
    return [
        root
        / ".cursor"
        / "skills"
        / "groundcover-mcp-backend"
        / ".groundcover-backend-state.json",
        root
        / ".cursor"
        / "skills"
        / "hs-switch-groundcover-backend"
        / ".groundcover-backend-state.json",
    ]


def find_state_path(home: Path | None = None) -> Path:
    primary = primary_state_path(home)
    if primary.is_file():
        return primary
    for legacy in legacy_state_paths(home):
        if legacy.is_file():
            return legacy
    return primary


def mcp_config_paths(home: Path | None = None) -> list[Path]:
    root = home or _home()
    return [
        path
        for path in (root / ".cursor" / "mcp.json", root / ".claude.json")
        if path.is_file()
    ]


def get_backend(entry: dict) -> tuple[str, str]:
    headers = entry.get("headers")
    if isinstance(headers, dict):
        raw = headers.get("X-Backend-Id")
        if isinstance(raw, str):
            return raw, "json_header"
    for item in entry.get("args") or []:
        if isinstance(item, str) and item.startswith(HEADER_PREFIX):
            return item[len(HEADER_PREFIX) :], "args_token"
    raise ValueError("X-Backend-Id not found for Groundcover MCP entry")


def set_backend(entry: dict, backend: str) -> str:
    headers = entry.get("headers")
    if isinstance(headers, dict) and isinstance(headers.get("X-Backend-Id"), str):
        headers["X-Backend-Id"] = backend
        return "json_header"
    args = entry.get("args")
    if isinstance(args, list):
        for i, item in enumerate(args):
            if isinstance(item, str) and item.startswith(HEADER_PREFIX):
                args[i] = f"{HEADER_PREFIX}{backend}"
                return "args_token"
    raise ValueError("X-Backend-Id not found for Groundcover MCP entry")


def verify_backend(target_backend: str, home: Path | None = None) -> tuple[str, str]:
    """Return (OK|MISMATCH|FAIL, detail)."""
    paths = mcp_config_paths(home)
    if not paths:
        return (
            "FAIL",
            "No MCP config found (~/.cursor/mcp.json or ~/.claude.json)",
        )

    actuals: list[tuple[Path, str]] = []
    for mcp_path in paths:
        try:
            with mcp_path.open(encoding="utf-8") as f:
                data = json.load(f)
            actual, _mode = get_backend(data["mcpServers"][GROUNDCOVER_SERVER])
        except FileNotFoundError:
            return "FAIL", f"{mcp_path} not found"
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            return "FAIL", f"{mcp_path}: {e}"
        actuals.append((mcp_path, actual))

    mismatches = [
        (path, actual) for path, actual in actuals if actual != target_backend
    ]
    if mismatches:
        detail = ", ".join(f"{actual} ({path})" for path, actual in mismatches)
        return "MISMATCH", detail

    if len(actuals) == 1:
        return "OK", actuals[0][1]
    labels = ", ".join(f"{actual} [{path.name}]" for path, actual in actuals)
    return "OK", labels


def main(target_backend: str) -> None:
    paths = mcp_config_paths()
    if not paths:
        print(
            "Error: no MCP config found (~/.cursor/mcp.json or ~/.claude.json)",
            file=sys.stderr,
        )
        sys.exit(1)

    # Phase 1: read + validate + patch in-memory (raises before any write if invalid)
    all_patched: list[tuple[Path, dict, str]] = []
    for mcp_path in paths:
        with mcp_path.open(encoding="utf-8") as f:
            data = json.load(f)
        mode = set_backend(data["mcpServers"][GROUNDCOVER_SERVER], target_backend)
        all_patched.append((mcp_path, data, mode))

    # Phase 2: write (only reached if all configs validated successfully)
    for mcp_path, data, _mode in all_patched:
        with mcp_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")

    state_path = primary_state_path()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with state_path.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "current_backend": target_backend,
                "mode": all_patched[-1][2],
                "switched_at_epoch": int(time.time()),
            },
            f,
            indent=2,
        )
        f.write("\n")

    for legacy in legacy_state_paths():
        if legacy.is_file():
            legacy.unlink()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "verify":
        status, detail = verify_backend(sys.argv[2])
        print(f"{status}\t{detail}")
    elif len(sys.argv) == 2:
        main(sys.argv[1])
    else:
        print(
            "Usage: switch_backend.py <backend-id>\n"
            "       switch_backend.py verify <backend-id>",
            file=sys.stderr,
        )
        sys.exit(1)
