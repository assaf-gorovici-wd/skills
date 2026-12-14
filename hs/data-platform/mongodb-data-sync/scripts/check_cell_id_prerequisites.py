#!/usr/bin/env python3
"""Verify local repos required for cell_id resolution exist.

Checks for sibling gimme and HSAccountSettings clones under $HSCODE.
Emits JSON to stdout; exit 0 when ready, 1 when repos are missing.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

GIMME_REPO = "gimme"
HS_ACCOUNT_SETTINGS_REPO = "HSAccountSettings"
DEFAULT_HSCODE = Path.home() / "hiredscore" / "git"

CLONE_URLS = {
    GIMME_REPO: "git@github.com:HiredScore/gimme.git",
    HS_ACCOUNT_SETTINGS_REPO: "git@github.com:HiredScore/HSAccountSettings.git",
}


def resolve_hscode() -> Path:
    return Path(os.environ.get("HSCODE", DEFAULT_HSCODE))


def resolve_gimme_root(hscode: Path) -> Path:
    if root := os.environ.get("GIMME_ROOT"):
        return Path(root)
    return hscode / GIMME_REPO


def resolve_hs_settings_root(hscode: Path) -> Path:
    if root := os.environ.get("HIREDSCORE_SETTINGS_PATH"):
        return Path(root)
    for candidate in (
        hscode / HS_ACCOUNT_SETTINGS_REPO,
        Path.home() / HS_ACCOUNT_SETTINGS_REPO,
    ):
        if candidate.is_dir():
            return candidate
    return hscode / HS_ACCOUNT_SETTINGS_REPO


def check_prerequisites(
    *,
    hscode: Path | None = None,
    gimme_root: Path | None = None,
    hs_settings_root: Path | None = None,
) -> dict:
    hscode = hscode or resolve_hscode()
    gimme_path = gimme_root or resolve_gimme_root(hscode)
    hs_path = hs_settings_root or resolve_hs_settings_root(hscode)

    missing: list[dict[str, str]] = []

    if not gimme_path.is_dir() or not (gimme_path / "hs_gimme").is_dir():
        missing.append(
            {
                "repo": GIMME_REPO,
                "expected_path": str(gimme_path),
                "clone_url": CLONE_URLS[GIMME_REPO],
            }
        )

    if not hs_path.is_dir() or not (hs_path / "account_settings").is_dir():
        missing.append(
            {
                "repo": HS_ACCOUNT_SETTINGS_REPO,
                "expected_path": str(hs_path),
                "clone_url": CLONE_URLS[HS_ACCOUNT_SETTINGS_REPO],
            }
        )

    instructions: list[str] = []
    if missing:
        instructions.append(f"mkdir -p {hscode}")
        for item in missing:
            instructions.append(
                f"git clone {item['clone_url']} {item['expected_path']}"
            )
        if any(item["repo"] == GIMME_REPO for item in missing):
            gimme_target = next(
                item["expected_path"] for item in missing if item["repo"] == GIMME_REPO
            )
            instructions.append(
                f"cd {gimme_target} && pip install -e .  # or uv pip install -e ."
            )

    return {
        "ready": not missing,
        "hscode": str(hscode),
        "gimme_root": str(gimme_path),
        "hs_account_settings_root": str(hs_path),
        "missing": missing,
        "clone_instructions": instructions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check gimme and HSAccountSettings clones for cell_id lookup."
    )
    parser.add_argument(
        "--hscode",
        type=Path,
        help="Parent directory for sibling repos (default: $HSCODE or ~/hiredscore/git)",
    )
    args = parser.parse_args(argv)

    result = check_prerequisites(hscode=args.hscode)
    print(json.dumps(result, indent=2))
    return 0 if result["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
