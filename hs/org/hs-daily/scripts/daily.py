#!/usr/bin/env python3
import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from lib._constants import (
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SLACK_TOP_N,
    DEFAULT_SLACK_WORKSPACE,
    JIRA_BASE_URL,
    MAX_LOOKBACK_DAYS,
    MAX_SLACK_TOP_N,
    SKILL_ROOT,
)
from orchestrator import RunArgs, run

_RUNS_ROOT = SKILL_ROOT / "runs"
_NOT_FOUND = 3
_FILE_NOT_FOUND = 4
_VALIDATION_ERROR = 5
_UPSTREAM_ERROR = 8


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily",
        description="Personal daily stand-up brief (Jira + optional Slack) as Markdown.",
    )
    parser.add_argument("--user", help="Jira username (defaults to the token owner)")
    parser.add_argument("--email", help="Jira email (alternative to --user)")
    parser.add_argument("--team", default="", help="team label for the brief header")
    parser.add_argument("--snapshot-date", default="today")
    parser.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK_DAYS)
    parser.add_argument("--slack-top-n", type=int, default=DEFAULT_SLACK_TOP_N)
    parser.add_argument("--jira-base-url", default=JIRA_BASE_URL)
    parser.add_argument(
        "--slack-workspace",
        default=os.environ.get("SLACK_WORKSPACE", DEFAULT_SLACK_WORKSPACE),
    )
    parser.add_argument("--runs-dir", type=Path, default=None)
    parser.add_argument("--no-print", action="store_true")
    return parser


def _validate_numeric_args(args: argparse.Namespace) -> None:
    if not 1 <= args.lookback <= MAX_LOOKBACK_DAYS:
        raise ValueError(f"--lookback must be 1..{MAX_LOOKBACK_DAYS}")
    if not 1 <= args.slack_top_n <= MAX_SLACK_TOP_N:
        raise ValueError(f"--slack-top-n must be 1..{MAX_SLACK_TOP_N}")


def _default_runs_dir() -> Path:
    return _RUNS_ROOT / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-hs-daily")


def _build_run_args(args: argparse.Namespace) -> RunArgs:
    runs_dir = (args.runs_dir or _default_runs_dir()).expanduser().resolve()
    return RunArgs(
        runs_dir=runs_dir,
        user=args.user,
        email=args.email,
        team=args.team,
        snapshot_date=args.snapshot_date,
        lookback=args.lookback,
        slack_top_n=args.slack_top_n,
        base_url=args.jira_base_url,
        slack_workspace=args.slack_workspace,
        print_brief=not args.no_print,
    )


def _exit_for(exc: BaseException) -> int:
    if isinstance(exc, LookupError):
        return _NOT_FOUND
    if isinstance(exc, FileNotFoundError):
        return _FILE_NOT_FOUND
    if isinstance(exc, RuntimeError):
        return _UPSTREAM_ERROR
    return _VALIDATION_ERROR


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        _validate_numeric_args(args)
        return run(_build_run_args(args))
    except (
        ValueError,
        PermissionError,
        LookupError,
        RuntimeError,
        FileNotFoundError,
    ) as exc:
        print(f"daily: {exc}", file=sys.stderr)
        return _exit_for(exc)


if __name__ == "__main__":
    sys.exit(main())
