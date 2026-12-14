#!/usr/bin/env python3
"""Generate a single-file HTML sprint metrics report from Jira.

Teams keep their labels, targets, statuses and board in config/teams.json, so a
configured team needs no arguments beyond its name:

    python scripts/sprint_metrics.py --team talentino

Every config value can be overridden per run, which is how a team that is not in
teams.json yet gets a report before its entry is committed.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from lib.exit_codes import ExitCode
from lib.html_report import basis_label, generate_html
from lib.jira_fetcher import (
    FETCH_ERRORS,
    FetchConfig,
    fetch_issues_by_sprint_name,
    fetch_sprint_issues,
    fetch_sprints_for_board,
    filter_sprints_by_prefix,
    make_session,
    resolve_board_id,
    resolve_current_and_previous,
    resolve_token,
    sprint_cutoff,
)
from lib.metrics import calculate_metrics, parse_jira_datetime
from lib.team_config import (
    TeamConfig,
    build_config,
    known_team_names,
    list_teams,
    load_teams_file,
    resolve_team_key,
)

_AD_HOC_HINT = (
    "Add the team to config/teams.json, or pass --display-name plus "
    "--board-id/--board-query to run without an entry."
)


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate an HTML sprint metrics report from Jira",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--team",
        help="team key, display name or alias from config/teams.json",
    )
    parser.add_argument("--teams-file", help="alternative teams.json path")
    parser.add_argument(
        "--list-teams", action="store_true", help="print configured teams and exit"
    )
    parser.add_argument(
        "--print-team-entry",
        action="store_true",
        help="print the resolved teams.json entry for this run and exit",
    )

    sprint = parser.add_argument_group("sprint selection")
    sprint.add_argument("--sprint-id", help="Jira sprint id (skips board lookup)")
    sprint.add_argument("--sprint-name", help="exact sprint name")
    sprint.add_argument("--previous-sprint-id", help="override the comparison sprint")
    sprint.add_argument("--previous-sprint-name", help="override the comparison sprint")
    sprint.add_argument(
        "--no-previous",
        action="store_true",
        help="skip the previous-sprint comparison",
    )

    scope = parser.add_argument_group("team overrides")
    scope.add_argument("--display-name", help="team name shown in the report header")
    scope.add_argument("--board-id", help="Jira Agile board id")
    scope.add_argument("--board-query", help="board name to search for")
    scope.add_argument(
        "--sprint-name-prefix", help="only consider sprints with this prefix"
    )
    scope.add_argument("--project-key", help="Jira project key")
    scope.add_argument("--jira-base-url", help="Jira base URL")
    scope.add_argument(
        "--placeholder-label",
        action="append",
        dest="placeholder_labels",
        help="label marking placeholder tickets (repeatable)",
    )
    scope.add_argument(
        "--goal-label",
        action="append",
        dest="goal_labels",
        help="label marking sprint-goal tickets (repeatable)",
    )
    scope.add_argument(
        "--goal-label-token",
        action="append",
        dest="goal_label_all_tokens",
        help="treat any label containing all these tokens as a goal (repeatable)",
    )
    scope.add_argument(
        "--done-status",
        action="append",
        dest="done_statuses",
        help="status counted as complete (repeatable)",
    )
    scope.add_argument(
        "--tracked-status",
        action="append",
        dest="tracked_statuses",
        help="status to time in the cycle time table (repeatable, ordered)",
    )
    scope.add_argument(
        "--cycle-start-status",
        action="append",
        dest="cycle_start_statuses",
        help="status whose first entry starts the cycle clock (repeatable)",
    )
    scope.add_argument("--initial-status", help="status issues start in")
    scope.add_argument(
        "--blocked-status",
        action="append",
        dest="blocked_statuses",
        help="status counted as blocked (repeatable)",
    )
    scope.add_argument(
        "--bug-type",
        action="append",
        dest="bug_types",
        help="issue type counted as a bug (repeatable)",
    )
    scope.add_argument(
        "--story-type",
        action="append",
        dest="story_types",
        help="issue type shown with the story icon (repeatable)",
    )
    scope.add_argument(
        "--task-type",
        action="append",
        dest="task_types",
        help="issue type counted in the tasks cycle time split (repeatable)",
    )

    goals = parser.add_argument_group("targets")
    goals.add_argument("--target-breakdown-hours", type=float)
    goals.add_argument("--target-cycle-days", type=float)
    goals.add_argument("--target-velocity-min", type=float)
    goals.add_argument("--target-velocity-max", type=float)
    goals.add_argument("--target-goal-pct", type=float)

    sprint.add_argument(
        "--live",
        action="store_true",
        help="report a closed sprint as Jira looks now, instead of freezing it "
        "at its close date",
    )

    out = parser.add_argument_group("output")
    out.add_argument("--output", help="explicit HTML output path")
    out.add_argument(
        "--output-dir", help="directory for the report (default: temp dir)"
    )
    out.add_argument("--json", action="store_true", help="also write the metrics JSON")
    out.add_argument("--no-open", action="store_true", help="do not open a browser")

    return parser.parse_args(argv)


def _scalar_overrides(args: argparse.Namespace) -> dict[str, Any]:
    names = (
        "display_name",
        "board_id",
        "board_query",
        "sprint_name_prefix",
        "project_key",
        "jira_base_url",
        "initial_status",
        "placeholder_labels",
        "goal_labels",
        "goal_label_all_tokens",
        "done_statuses",
        "tracked_statuses",
        "cycle_start_statuses",
        "blocked_statuses",
        "bug_types",
        "story_types",
        "task_types",
    )
    return {name: getattr(args, name) for name in names if getattr(args, name)}


def _target_overrides(args: argparse.Namespace) -> dict[str, Any]:
    targets: dict[str, Any] = {}
    if args.target_breakdown_hours is not None:
        targets["breakdown_hours"] = args.target_breakdown_hours
    if args.target_cycle_days is not None:
        targets["cycle_time_days"] = args.target_cycle_days
    if args.target_goal_pct is not None:
        targets["sprint_goal_pct"] = args.target_goal_pct
    if args.target_velocity_min is not None or args.target_velocity_max is not None:
        low = args.target_velocity_min if args.target_velocity_min is not None else 90.0
        high = (
            args.target_velocity_max if args.target_velocity_max is not None else 100.0
        )
        targets["velocity_pct"] = [low, high]
    return {"targets": targets} if targets else {}


def _build_overrides(args: argparse.Namespace) -> dict[str, Any]:
    return {**_scalar_overrides(args), **_target_overrides(args)}


def _resolve_config(args: argparse.Namespace) -> TeamConfig:
    doc = load_teams_file(args.teams_file)
    overrides = _build_overrides(args)
    team_key = resolve_team_key(doc, args.team) if args.team else None

    if args.team and team_key is None:
        identifies_board = bool(args.board_id or args.board_query or args.display_name)
        if not identifies_board:
            raise LookupError(
                f"unknown team {args.team!r}. Known teams: {known_team_names(doc)}. "
                f"{_AD_HOC_HINT}"
            )
        overrides.setdefault("display_name", args.team)
        return build_config(doc, None, overrides, fallback_key=args.team)

    if team_key is None and not overrides.get("display_name"):
        raise ValueError(
            f"--team is required. Known teams: {known_team_names(doc)}. {_AD_HOC_HINT}"
        )
    return build_config(doc, team_key, overrides)


def _sprint_label(sprint: dict[str, str]) -> str:
    return f"{sprint['name']} (id {sprint['id']}, {sprint['state']})"


def _resolve_sprints(
    sess: Any, cfg: TeamConfig, fetch_cfg: FetchConfig, token: str, args
) -> tuple[dict[str, str] | None, dict[str, str] | None]:
    """Current and previous sprint from the board, or None when going by name."""
    board_id = cfg.board_id
    if not board_id and cfg.board_query:
        board_id = resolve_board_id(sess, fetch_cfg, token, cfg.board_query)
    if not board_id:
        if not args.sprint_name:
            raise ValueError(
                "no board configured for this team; pass --board-id/--board-query, "
                "or --sprint-name to query by name instead"
            )
        return None, None

    sprints = filter_sprints_by_prefix(
        fetch_sprints_for_board(sess, fetch_cfg, board_id, token),
        cfg.sprint_name_prefix,
    )
    if not sprints:
        raise LookupError(f"board {board_id} has no active or closed sprints")

    current, previous = resolve_current_and_previous(
        sprints, args.sprint_id, args.sprint_name
    )
    if current is None:
        raise LookupError(f"board {board_id} has no resolvable current sprint")
    if args.previous_sprint_id or args.previous_sprint_name:
        previous, _ = resolve_current_and_previous(
            sprints, args.previous_sprint_id, args.previous_sprint_name
        )
    return current, previous


def _as_of(sprint: dict[str, str] | None, live: bool) -> datetime | None:
    """Closed sprints are frozen at their close date; running sprints are live."""
    if live:
        return None
    return parse_jira_datetime(sprint_cutoff(sprint))


def _fetch_metrics(
    sess: Any,
    fetch_cfg: FetchConfig,
    token: str,
    cfg: TeamConfig,
    sprint: dict[str, str] | None,
    sprint_name: str,
    as_of: datetime | None,
) -> dict[str, Any] | None:
    if sprint:
        raw = fetch_sprint_issues(sess, fetch_cfg, sprint["id"], token)
    else:
        raw = fetch_issues_by_sprint_name(sess, fetch_cfg, sprint_name, token)
    return calculate_metrics(raw, sprint_name, cfg, as_of)


def _output_path(args: argparse.Namespace, sprint_name: str) -> Path:
    if args.output:
        return Path(args.output).expanduser().resolve()
    slug = sprint_name.replace("/", "_").replace(" ", "_")
    base = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else Path(tempfile.gettempdir()) / "sprint-metrics"
    )
    base.mkdir(parents=True, exist_ok=True)
    return base / f"sprint_metrics_{slug}.html"


def _print_banner(
    cfg: TeamConfig,
    metrics: dict[str, Any],
    previous_name: str | None,
    path: Path,
    json_path: Path | None,
) -> None:
    m = metrics["metrics"]
    targets = cfg.targets
    verdict = {"green": "GREEN", "red": "RED"}
    lines = [
        "",
        f"Sprint metrics — {cfg.display_name} — {metrics['sprint_name']}",
        f"  State: {basis_label(metrics['as_of'])}",
        f"  Issues: {metrics['total_issues']}"
        + (f"   Compared against: {previous_name}" if previous_name else ""),
        f"  Breakdown meter : {m['breakdown_meter']['value']}h "
        f"(target {targets.breakdown_label}) {verdict[m['breakdown_meter']['status']]}",
        f"  Cycle time      : {m['cycle_time']['value']}d "
        f"(target {targets.cycle_time_label}) {verdict[m['cycle_time']['status']]}"
        f"  [lead time {m['lead_time']['value']}d]",
        f"  Velocity        : {m['velocity']['value']}% "
        f"(target {targets.velocity_label}) {verdict[m['velocity']['status']]}"
        f"  [{m['velocity']['completed']}h of {m['velocity']['committed']}h]",
        f"  Sprint goal     : {m['sprint_goal']['value']}% "
        f"(target {targets.sprint_goal_label}) {verdict[m['sprint_goal']['status']]}"
        f"  [{m['sprint_goal']['done']}/{m['sprint_goal']['total']}]",
        f"  Report: {path}",
    ]
    if json_path:
        lines.append(f"  Metrics JSON: {json_path}")
    if m["sprint_goal"]["total"] == 0:
        lines.append(
            "  Note: no issues carry a sprint-goal label — check --goal-label."
        )
    if metrics["incomplete_history"]:
        truncated = ", ".join(metrics["incomplete_history"])
        lines.append(
            f"  Warning: Jira returned a partial changelog for {truncated}; "
            "their close-date state may be wrong."
        )
    print("\n".join(lines))


def _run(args: argparse.Namespace) -> int:
    cfg = _resolve_config(args)
    if args.print_team_entry:
        print(json.dumps({cfg.key: cfg.as_entry()}, indent=2))
        return ExitCode.OK

    token = resolve_token()
    fetch_cfg = FetchConfig(base_url=cfg.jira_base_url, project_key=cfg.project_key)

    with make_session(token) as sess:
        current, previous = _resolve_sprints(sess, cfg, fetch_cfg, token, args)
        sprint_name = current["name"] if current else args.sprint_name
        as_of = _as_of(current, args.live)
        print(
            f"Fetching {cfg.display_name} sprint: {sprint_name} "
            f"({basis_label(as_of.isoformat() if as_of else None)})",
            file=sys.stderr,
        )
        metrics = _fetch_metrics(
            sess, fetch_cfg, token, cfg, current, sprint_name, as_of
        )
        if not metrics:
            print(f"No issues found in sprint {sprint_name!r}", file=sys.stderr)
            return ExitCode.NOT_FOUND

        previous_metrics = None
        previous_name = None
        if not args.no_previous:
            previous_name = (
                previous["name"] if previous else args.previous_sprint_name or None
            )
            if previous_name:
                previous_as_of = _as_of(previous, args.live)
                print(
                    f"Fetching comparison sprint: {previous_name} "
                    f"({basis_label(previous_as_of.isoformat() if previous_as_of else None)})",
                    file=sys.stderr,
                )
                try:
                    previous_metrics = _fetch_metrics(
                        sess,
                        fetch_cfg,
                        token,
                        cfg,
                        previous,
                        previous_name,
                        previous_as_of,
                    )
                except FETCH_ERRORS as exc:
                    print(f"  comparison skipped: {exc}", file=sys.stderr)
                    previous_metrics = None
            if previous_metrics is None:
                previous_name = None

    html = generate_html(metrics, cfg, previous_metrics)
    path = _output_path(args, sprint_name)
    path.write_text(html, encoding="utf-8")

    json_path = None
    if args.json:
        json_path = path.with_suffix(".json")
        json_path.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    _print_banner(cfg, metrics, previous_name, path, json_path)
    if not args.no_open:
        webbrowser.open(path.as_uri())
    return ExitCode.OK


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    if args.list_teams:
        doc = load_teams_file(args.teams_file)
        for row in list_teams(doc):
            aliases = (
                f" (aliases: {', '.join(row['aliases'])})" if row["aliases"] else ""
            )
            print(f"{row['key']}: {row['display_name']}{aliases}")
        return ExitCode.OK
    try:
        return _run(args)
    except FileNotFoundError as exc:
        print(f"sprint-metrics: {exc}", file=sys.stderr)
        return ExitCode.FILE_NOT_FOUND
    except ValueError as exc:
        print(f"sprint-metrics: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    except LookupError as exc:
        print(f"sprint-metrics: {exc}", file=sys.stderr)
        return ExitCode.NOT_FOUND
    except FETCH_ERRORS as exc:
        print(f"sprint-metrics: {exc}", file=sys.stderr)
        return ExitCode.UPSTREAM_ERROR


if __name__ == "__main__":
    sys.exit(main())
