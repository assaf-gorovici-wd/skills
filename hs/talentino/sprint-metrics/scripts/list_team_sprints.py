#!/usr/bin/env python3
"""List a team's recent sprints so the agent can offer them in AskQuestion.

    python scripts/list_team_sprints.py --team talentino --json

The current sprint is marked with ``*`` in text mode and ``is_current`` in JSON.
"""

from __future__ import annotations

import argparse
import json
import sys

from lib.exit_codes import ExitCode
from lib.jira_fetcher import (
    FETCH_ERRORS,
    FetchConfig,
    fetch_sprints_for_board,
    filter_sprints_by_prefix,
    make_session,
    pick_current_sprint,
    resolve_board_id,
    resolve_token,
)
from lib.team_config import (
    build_config,
    known_team_names,
    load_teams_file,
    resolve_team_key,
)

DEFAULT_LIMIT = 8


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="List a team's recent sprints")
    parser.add_argument("--team", help="team key, display name or alias")
    parser.add_argument("--teams-file", help="alternative teams.json path")
    parser.add_argument("--board-id", help="Jira Agile board id (skips team lookup)")
    parser.add_argument("--board-query", help="board name to search for")
    parser.add_argument("--sprint-name-prefix", help="only sprints with this prefix")
    parser.add_argument("--project-key", help="Jira project key")
    parser.add_argument("--jira-base-url", help="Jira base URL")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--json", action="store_true", help="emit JSON")
    return parser.parse_args(argv)


def _recency_key(sprint: dict) -> tuple[str, int]:
    return sprint.get("end_date") or "", int(sprint.get("id") or 0)


def list_sprints(args: argparse.Namespace) -> list[dict]:
    doc = load_teams_file(args.teams_file)
    team_key = resolve_team_key(doc, args.team) if args.team else None
    if args.team and team_key is None and not (args.board_id or args.board_query):
        raise LookupError(
            f"unknown team {args.team!r}. Known teams: {known_team_names(doc)}"
        )
    overrides = {
        name: getattr(args, name)
        for name in (
            "board_id",
            "board_query",
            "sprint_name_prefix",
            "project_key",
            "jira_base_url",
        )
        if getattr(args, name)
    }
    cfg = build_config(doc, team_key, overrides, fallback_key=args.team or "custom")

    token = resolve_token()
    fetch_cfg = FetchConfig(base_url=cfg.jira_base_url, project_key=cfg.project_key)
    with make_session(token) as sess:
        board_id = cfg.board_id
        if not board_id and cfg.board_query:
            board_id = resolve_board_id(sess, fetch_cfg, token, cfg.board_query)
        if not board_id:
            raise ValueError("no board configured; pass --board-id or --board-query")
        sprints = filter_sprints_by_prefix(
            fetch_sprints_for_board(sess, fetch_cfg, board_id, token),
            cfg.sprint_name_prefix,
        )

    current = pick_current_sprint(sprints)
    current_id = current["id"] if current else None
    ordered = sorted(sprints, key=_recency_key, reverse=True)
    if current and current in ordered:
        ordered.remove(current)
        ordered.insert(0, current)
    return [
        {
            "sprint_id": sprint["id"],
            "sprint_name": sprint["name"],
            "state": sprint["state"],
            "start_date": sprint.get("start_date") or "",
            "end_date": sprint.get("end_date") or "",
            "is_current": sprint["id"] == current_id,
        }
        for sprint in ordered[: max(1, args.limit)]
    ]


def _format_text(rows: list[dict]) -> str:
    if not rows:
        return "(no sprints found)"
    return "\n".join(
        f"{'*' if row['is_current'] else ' '} {row['sprint_id']:>8}  "
        f"{row['state']:<7}  {row['end_date'] or '-'}  {row['sprint_name']}"
        for row in rows
    )


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    try:
        rows = list_sprints(args)
    except FileNotFoundError as exc:
        print(f"list_team_sprints: {exc}", file=sys.stderr)
        return ExitCode.FILE_NOT_FOUND
    except ValueError as exc:
        print(f"list_team_sprints: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    except LookupError as exc:
        print(f"list_team_sprints: {exc}", file=sys.stderr)
        return ExitCode.NOT_FOUND
    except FETCH_ERRORS as exc:
        print(f"list_team_sprints: {exc}", file=sys.stderr)
        return ExitCode.UPSTREAM_ERROR
    output = json.dumps(rows, indent=2) if args.json else _format_text(rows)
    sys.stdout.write(output + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
