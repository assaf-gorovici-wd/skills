#!/usr/bin/env python3
"""Extract provisioning fields from a HiredScore Statement of Work (SOW)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from provisioning.sow.service import SowExtractionService  # noqa: E402


def _load_supplement(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        msg = "Supplement JSON must be an object."
        raise ValueError(msg)
    return data


def _cmd_extract(args: argparse.Namespace) -> int:
    service = SowExtractionService()
    supplement = _load_supplement(args.supplement)

    if args.text_file:
        text = args.text_file.read_text(encoding="utf-8")
        result = service.extract_from_text(
            text,
            extraction_method="text_file",
            supplement=supplement,
            source_name=args.text_file.name,
        )
    elif args.pdf:
        result = service.extract_from_path(args.pdf, supplement=supplement)
    else:
        msg = "Provide --pdf or --text-file."
        raise ValueError(msg)

    print(json.dumps(result.to_dict(), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract provisioning fields from a HiredScore SOW document.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser(
        "extract",
        help="Parse a SOW PDF/text file into provisioning partial fields.",
    )
    extract.add_argument("--pdf", type=Path, help="Path to a SOW PDF.")
    extract.add_argument(
        "--text-file",
        type=Path,
        help="Path to plain-text SOW content (or agent-extracted text).",
    )
    extract.add_argument(
        "--supplement",
        type=Path,
        help=(
            "Optional JSON file with manually extracted SOW values to merge "
            "(used when the PDF has no text layer)."
        ),
    )
    extract.set_defaults(func=_cmd_extract)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, json.JSONDecodeError, FileNotFoundError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
