#!/usr/bin/env python3
"""Run a debug command and record a credential-free execution receipt."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def find_fresh_run(log_root: Path, started_at: float) -> Path | None:
    if not log_root.is_dir():
        return None

    candidates = [
        directory
        for directory in log_root.iterdir()
        if directory.is_dir() and (directory / "_summary.json").is_file()
    ]
    fresh_candidates = [
        directory
        for directory in candidates
        if (directory / "_summary.json").stat().st_mtime >= started_at - 5
    ]
    if not fresh_candidates:
        return None
    return max(
        fresh_candidates,
        key=lambda directory: (directory / "_summary.json").stat().st_mtime,
    )


def write_receipt(path: Path, receipt: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a debug command and record its pipeline evidence."
    )
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Maximum debug command runtime in seconds (default: 1800)",
    )
    parser.add_argument(
        "--pipeline",
        choices=("req_parser", "candidate_parser", "application_enrichment"),
        required=True,
    )
    parser.add_argument("--debug-log-root", type=Path, required=True)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command[:1] == ["--"]:
        args.command = args.command[1:]
    if not args.command:
        parser.error("a debug command is required after --")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    return args


def main() -> int:
    args = parse_args()
    started_at = time.time()
    receipt: dict[str, object] = {
        "schema_version": 1,
        "pipeline": args.pipeline,
        "debug_log_root": str(args.debug_log_root),
        "started_at": timestamp(),
        "started_at_epoch": started_at,
    }

    try:
        completed = subprocess.run(args.command, check=False, timeout=args.timeout)
        exit_code = completed.returncode
    except subprocess.TimeoutExpired:
        exit_code = 124
        receipt["execution_error"] = f"command timed out after {args.timeout} seconds"
    except FileNotFoundError:
        exit_code = 127
    except OSError as error:
        exit_code = 126
        receipt["execution_error"] = str(error)

    receipt["finished_at"] = timestamp()
    receipt["exit_code"] = exit_code
    discovered_run = find_fresh_run(args.debug_log_root, started_at)
    receipt["debug_run_dir"] = str(discovered_run) if discovered_run else None
    write_receipt(args.receipt, receipt)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
