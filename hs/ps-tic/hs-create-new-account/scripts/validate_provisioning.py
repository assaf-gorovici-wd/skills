#!/usr/bin/env python3
"""Validate provisioning inputs and build Jira payloads for new HSDLV accounts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from provisioning.jira_payload import (  # noqa: E402
    build_create_issue_script,
    build_issue_payload,
    build_transition_script,
)
from provisioning.service import ProvisioningService  # noqa: E402


def _load_input(path: Path | None) -> dict[str, Any]:
    if path is None:
        text = sys.stdin.read()
    else:
        text = path.read_text(encoding="utf-8")
    data = json.loads(text or "{}")
    if not isinstance(data, dict):
        msg = "Input JSON must be an object."
        raise ValueError(msg)
    return data


def _cmd_validate(args: argparse.Namespace) -> int:
    service = ProvisioningService.with_default_catalog()
    result = service.validate_raw(_load_input(args.input))
    if result.ok:
        print(json.dumps({"ok": True}, indent=2))
        return 0

    payload = {
        "ok": False,
        "issues": [
            {"field": issue.field, "message": issue.message} for issue in result.issues
        ],
    }
    print(json.dumps(payload, indent=2))
    return 1


def _cmd_build_payload(args: argparse.Namespace) -> int:
    service = ProvisioningService.with_default_catalog()
    result = service.validate_raw(_load_input(args.input))
    if not result.ok or result.fields is None:
        payload = {
            "ok": False,
            "issues": [
                {"field": issue.field, "message": issue.message}
                for issue in result.issues
            ],
        }
        print(json.dumps(payload, indent=2))
        return 1

    fields = result.fields
    output = {
        "ok": True,
        "issue_payload": build_issue_payload(fields),
        "create_issue_script": build_create_issue_script(fields),
    }
    print(json.dumps(output, indent=2))
    return 0


def _cmd_transition_script(args: argparse.Namespace) -> int:
    print(build_transition_script(args.issue_key))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate HSDLV customer tenant provisioning inputs and "
            "build Jira API payloads."
        )
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser(
        "validate",
        help="Validate a JSON input file or stdin.",
    )
    validate.add_argument(
        "--input",
        type=Path,
        help="Path to JSON input (default: stdin).",
    )
    validate.set_defaults(func=_cmd_validate)

    build = subparsers.add_parser(
        "build-payload",
        help="Validate input and emit the Jira issue payload plus executeApi JS.",
    )
    build.add_argument(
        "--input",
        type=Path,
        help="Path to JSON input (default: stdin).",
    )
    build.set_defaults(func=_cmd_build_payload)

    transition = subparsers.add_parser(
        "transition-script",
        help="Print executeApi JavaScript for Selected for Development.",
    )
    transition.add_argument("issue_key", help="Jira issue key, e.g. HSDLV-58791.")
    transition.set_defaults(func=_cmd_transition_script)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
