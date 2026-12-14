#!/usr/bin/env python3
"""List current + N previous sprints for a single board.

Used by the validate-sprint skill when the agent is invoked without
--sprint-id/--sprint-name and the user picks "Pick a specific sprint"
in the AskQuestion confirmation.
"""

from __future__ import annotations

import argparse
import os
import sys

from lib._constants import DEFAULT_PREVIOUS_SPRINTS, DET_ENV, JIRA_BASE_URL
from lib.exit_codes import ExitCode
from lib.jira_fetcher import (
    FetchConfig,
    fetch_sprints_for_board,
    make_session,
    resolve_current_and_previous,
    resolve_token,
)
from lib.stable_json import stable_dumps

os.environ.update(DET_ENV)


def _sprint_row(sprint: dict, *, is_current: bool) -> dict:
    return {
        "sprint_id": sprint["id"],
        "sprint_name": sprint["name"],
        "state": sprint["state"],
        "start_date": sprint.get("start_date") or "",
        "end_date": sprint.get("end_date") or "",
        "is_current": is_current,
    }


def list_team_sprints(
    board_id: str, previous_sprints: int, base_url: str
) -> list[dict]:
    token = resolve_token()
    cfg = FetchConfig(base_url=base_url)
    with make_session(token) as sess:
        raw = fetch_sprints_for_board(sess, cfg, board_id, token)
    current, previous = resolve_current_and_previous(raw, previous_sprints)
    rows: list[dict] = []
    if current is not None:
        rows.append(_sprint_row(current, is_current=True))
    rows.extend(_sprint_row(s, is_current=False) for s in previous)
    return rows


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="List current + N previous sprints for a board"
    )
    parser.add_argument("--board-id", required=True)
    parser.add_argument(
        "--previous-sprints", type=int, default=DEFAULT_PREVIOUS_SPRINTS
    )
    parser.add_argument("--jira-base-url", default=JIRA_BASE_URL)
    parser.add_argument(
        "--json", action="store_true", help="emit JSON (default human-readable text)"
    )
    return parser.parse_args(argv)


def _format_text(rows: list[dict]) -> str:
    if not rows:
        return "(no sprints found)"
    lines = []
    for row in rows:
        marker = "*" if row["is_current"] else " "
        lines.append(
            f"{marker} {row['sprint_id']:>8}  {row['state']:<7}  "
            f"{row['end_date'] or '-'}  {row['sprint_name']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    try:
        rows = list_team_sprints(
            args.board_id, args.previous_sprints, args.jira_base_url
        )
    except (PermissionError, LookupError, ValueError, RuntimeError) as exc:
        print(f"list_team_sprints: {exc}", file=sys.stderr)
        return ExitCode.UPSTREAM_ERROR
    output = stable_dumps(rows) if args.json else _format_text(rows)
    sys.stdout.write(output + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
