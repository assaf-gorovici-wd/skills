#!/usr/bin/env python3
"""Resolve cell_id for MongoDB data sync via gimme account settings utils.

Delegates to hs_gimme.account_settings_manager.get_account_cell_id and
get_account_region. Requires a local gimme clone (editable install or
sys.path) and HSAccountSettings on disk.

Emits JSON to stdout:
  {
    "account_id": "...",
    "source_environment": "...",
    "cell_id": "0002",
    "region": "us-east-1" | "eu-central-1" | null,
    "data_region": "us" | "eu" | null,
    "region_warning": "..."  // optional when region is null but --data-region was set
  }

Optional --data-region (us | eu) validates the account AWS region matches the
region the user picked in the mongodb-data-sync skill (Step 1).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

DATA_REGION_AWS: dict[str, str] = {
    "us": "us-east-1",
    "eu": "eu-central-1",
}


def resolve_gimme_root() -> Path:
    if root := os.environ.get("GIMME_ROOT"):
        return Path(root)
    hscode = Path(os.environ.get("HSCODE", Path.home() / "hiredscore" / "git"))
    return hscode / "gimme"


def ensure_hs_settings_path() -> None:
    if os.environ.get("HIREDSCORE_SETTINGS_PATH"):
        return
    hscode = Path(os.environ.get("HSCODE", Path.home() / "hiredscore" / "git"))
    for candidate in (hscode / "HSAccountSettings", Path.home() / "HSAccountSettings"):
        if candidate.is_dir():
            os.environ["HIREDSCORE_SETTINGS_PATH"] = str(candidate)
            return


def import_gimme_account_utils():
    gimme_root = resolve_gimme_root()
    if not gimme_root.is_dir():
        msg = (
            f"gimme repo not found at {gimme_root}. "
            "Clone HiredScore/gimme as a sibling repo or set GIMME_ROOT."
        )
        raise ImportError(msg)

    gimme_path = str(gimme_root)
    if gimme_path not in sys.path:
        sys.path.insert(0, gimme_path)

    from hs_gimme.account_settings_manager import (  # noqa: PLC0415
        get_account_cell_id,
        get_account_region,
        get_account_settings,
    )

    return get_account_cell_id, get_account_region, get_account_settings


def resolve_cell_id(
    *,
    account_id: str,
    source_environment: str,
    get_account_cell_id,
    get_account_region,
    get_account_settings,
    data_region: str | None = None,
) -> dict[str, Any]:
    account_id = account_id.strip()
    source_environment = source_environment.strip()

    if source_environment not in {"production_qa", "production", "preprod"}:
        msg = (
            f"Unsupported source_environment {source_environment!r}. "
            "Expected production_qa, production, or preprod."
        )
        raise ValueError(msg)

    if not get_account_settings(account_id, environment=source_environment):
        msg = (
            f"Account {account_id!r} not found in HSAccountSettings "
            f"for environment {source_environment!r}."
        )
        raise FileNotFoundError(msg)

    cell_id = get_account_cell_id(account_id, environment=source_environment)
    region = get_account_region(account_id, environment=source_environment)
    region_warning: str | None = None

    if data_region is not None:
        if data_region not in DATA_REGION_AWS:
            msg = f"Unsupported data_region {data_region!r}. Expected 'us' or 'eu'."
            raise ValueError(msg)
        expected_aws_region = DATA_REGION_AWS[data_region]
        if region is None:
            region_warning = (
                f"Account {account_id!r} has no region in HSAccountSettings; "
                f"cannot confirm data_region={data_region!r} is correct."
            )
        elif region != expected_aws_region:
            msg = (
                f"Account {account_id!r} is in AWS region {region!r}, but "
                f"data region {data_region!r} expects {expected_aws_region!r}. "
                "Restart the skill and pick the correct region in Step 1."
            )
            raise ValueError(msg)

    result: dict[str, Any] = {
        "account_id": account_id,
        "source_environment": source_environment,
        "cell_id": cell_id,
        "region": region,
        "data_region": data_region,
    }
    if region_warning:
        result["region_warning"] = region_warning
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Resolve cell_id for MongoDB data sync using gimme account settings."
        )
    )
    parser.add_argument("--account-id", required=True, help="HS account folder name")
    parser.add_argument(
        "--source-environment",
        required=True,
        choices=["production_qa", "production", "preprod"],
        help="Mongo export source environment",
    )
    parser.add_argument(
        "--data-region",
        choices=sorted(DATA_REGION_AWS),
        help=("Skill Step 1 region (us | eu). Validates account AWS region matches."),
    )
    args = parser.parse_args(argv)

    try:
        ensure_hs_settings_path()
        get_account_cell_id, get_account_region, get_account_settings = (
            import_gimme_account_utils()
        )
        result = resolve_cell_id(
            account_id=args.account_id,
            source_environment=args.source_environment,
            get_account_cell_id=get_account_cell_id,
            get_account_region=get_account_region,
            get_account_settings=get_account_settings,
            data_region=args.data_region,
        )
    except ImportError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    except (FileNotFoundError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
