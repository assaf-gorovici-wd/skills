#!/usr/bin/env python3
import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from lib._constants import (
    DEFAULT_EPIC_LINK_FIELD,
    DEFAULT_INVESTMENT_TYPE,
    DEFAULT_MAX_TEAMS,
    DEFAULT_NEW_FEATURE_TYPE,
    DEFAULT_PARENT_LINK_FIELD,
    DEFAULT_PREVIOUS_SPRINTS,
    DEFAULT_PROJECT_KEY,
    DET_ENV,
    JIRA_BASE_URL,
    MAX_PREVIOUS_SPRINTS,
    MODE_ALL_TEAMS,
    MODE_BOARD_ID,
    MODE_GROUP,
    MODE_TEAM,
    MODE_TEAMS,
    SKILL_ROOT,
)
from lib.exit_codes import ExitCode

os.environ.update(DET_ENV)

from orchestrator import RunArgs, Scope, run

_RUNS_ROOT = SKILL_ROOT / "runs"


def _add_scope_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--group", help="HS group (e.g. Platform)")
    parser.add_argument(
        "--team", action="append", default=[], help="team name (repeatable)"
    )
    parser.add_argument("--board-id", help="explicit Jira agile board id")


def _add_sprint_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sprint-id", help="explicit Jira sprint id")
    parser.add_argument("--sprint-name", help="explicit Jira sprint name")
    parser.add_argument(
        "--previous-sprints", type=int, default=DEFAULT_PREVIOUS_SPRINTS
    )


def _add_threshold_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project-key", default=DEFAULT_PROJECT_KEY)
    parser.add_argument("--jira-base-url", default=JIRA_BASE_URL)
    parser.add_argument("--investment-type", default=DEFAULT_INVESTMENT_TYPE)
    parser.add_argument("--new-feature-type", default=DEFAULT_NEW_FEATURE_TYPE)
    parser.add_argument("--parent-link-field", default=DEFAULT_PARENT_LINK_FIELD)
    parser.add_argument("--epic-link-field", default=DEFAULT_EPIC_LINK_FIELD)


def _add_io_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-teams", type=int, default=DEFAULT_MAX_TEAMS)
    parser.add_argument("--runs-dir", type=Path, default=None)
    parser.add_argument("--no-open-browser", action="store_true")
    parser.add_argument("--resume", action="store_true")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="validate_sprint",
        description="Validate sprint Epic compliance and emit a static HTML report.",
    )
    _add_scope_args(parser)
    _add_sprint_args(parser)
    _add_threshold_args(parser)
    _add_io_args(parser)
    return parser


def _validate_mutual_exclusion(args: argparse.Namespace) -> None:
    if args.board_id and (args.team or args.group):
        raise SystemExit("error: --board-id cannot be combined with --team or --group")
    if args.sprint_id and args.sprint_name:
        raise SystemExit("error: --sprint-id and --sprint-name are mutually exclusive")


def _validate_numeric_args(args: argparse.Namespace) -> None:
    if args.previous_sprints < 0:
        raise SystemExit("error: --previous-sprints must be >= 0")
    if args.previous_sprints > MAX_PREVIOUS_SPRINTS:
        raise SystemExit(f"error: --previous-sprints must be <= {MAX_PREVIOUS_SPRINTS}")
    if args.max_teams < 1:
        raise SystemExit("error: --max-teams must be >= 1")


def _resolve_mode(args: argparse.Namespace) -> str:
    if args.board_id:
        return MODE_BOARD_ID
    if args.team:
        return MODE_TEAMS if len(args.team) > 1 else MODE_TEAM
    if args.group:
        return MODE_GROUP
    return MODE_ALL_TEAMS


def _build_scope(args: argparse.Namespace) -> Scope:
    return Scope(
        mode=_resolve_mode(args),
        group=args.group,
        team_names=tuple(args.team or []),
        board_id=args.board_id,
        sprint_id=args.sprint_id,
        sprint_name=args.sprint_name,
        previous_sprints=args.previous_sprints,
        max_teams=args.max_teams,
    )


def _default_runs_dir() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return _RUNS_ROOT / stamp


def _build_run_args(args: argparse.Namespace) -> RunArgs:
    runs_dir = (args.runs_dir or _default_runs_dir()).expanduser().resolve()
    return RunArgs(
        scope=_build_scope(args),
        runs_dir=runs_dir,
        base_url=args.jira_base_url,
        project_key=args.project_key,
        investment_type=args.investment_type,
        new_feature_type=args.new_feature_type,
        parent_link_field=args.parent_link_field,
        epic_link_field=args.epic_link_field,
        open_browser=not args.no_open_browser,
        resume=args.resume,
    )


def _exit_for(exc: BaseException) -> ExitCode:
    if isinstance(exc, LookupError):
        return ExitCode.NOT_FOUND
    if isinstance(exc, (RuntimeError, FileNotFoundError)):
        return ExitCode.UPSTREAM_ERROR
    return ExitCode.VALIDATION_ERROR


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    _validate_mutual_exclusion(args)
    _validate_numeric_args(args)
    try:
        return run(_build_run_args(args))
    except (
        ValueError,
        PermissionError,
        LookupError,
        RuntimeError,
        FileNotFoundError,
    ) as exc:
        print(f"validate_sprint: {exc}", file=sys.stderr)
        return _exit_for(exc)


if __name__ == "__main__":
    sys.exit(main())
