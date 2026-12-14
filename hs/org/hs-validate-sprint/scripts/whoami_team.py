#!/usr/bin/env python3
"""Infer the caller's most likely HSDEV Scrum team from Jira.

Read-only: hits /rest/api/2/myself, /rest/api/2/field, /rest/api/2/search
and /rest/agile/1.0/board/<id>. Used by the validate-sprint skill when the
agent is invoked without --team/--board-id/--group so it can auto-detect
the user's team and only prompt the user when confidence is ambiguous.

Emits JSON to stdout:
  {
    "user": {"name": "...", "display_name": "..."},
    "confidence": "high" | "medium" | "low",
    "top": [{"team_id": "...", "team_name": "...", "group": "...", "votes": N}, ...]
  }
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass

import requests
from lib._constants import DET_ENV, JIRA_BASE_URL
from lib._http import get as _get, make_session
from lib.exit_codes import ExitCode
from lib.jira_fetcher import normalize_board, resolve_token
from lib.stable_json import stable_dumps

os.environ.update(DET_ENV)

_RECENT_TICKETS_LIMIT = 20
_FALLBACK_TICKETS_LIMIT = 30
_SPRINT_LEGACY_ID_RE = re.compile(r"\bid=(\d+)")
_SPRINT_LEGACY_BOARD_RE = re.compile(r"\b(?:rapidViewId|boardId)=(\d+)")
_SPRINT_FIELD_CUSTOM_TYPE = "com.pyxis.greenhopper.jira:gh-sprint"
_PROJECT_KEY = "HSDEV"


@dataclass(frozen=True)
class BoardVote:
    board_id: str
    votes: int


def _myself(sess: requests.Session, base: str, token: str) -> dict:
    raw = _get(sess, f"{base.rstrip('/')}/rest/api/2/myself", {}, token)
    return {
        "name": str(raw.get("name") or ""),
        "display_name": str(raw.get("displayName") or raw.get("name") or ""),
    }


def _discover_sprint_field(sess: requests.Session, base: str, token: str) -> str:
    raw = _get(sess, f"{base.rstrip('/')}/rest/api/2/field", {}, token)
    if not isinstance(raw, list):
        raise RuntimeError("unexpected /rest/api/2/field response")
    for field in raw:
        schema = (field.get("schema") or {}) if isinstance(field, dict) else {}
        if schema.get("custom") == _SPRINT_FIELD_CUSTOM_TYPE:
            return str(field.get("id") or "")
    raise LookupError("no Sprint custom field on this Jira instance")


def _search_tickets(
    sess: requests.Session, base: str, token: str, jql: str, fields: str, limit: int
) -> list[dict]:
    url = f"{base.rstrip('/')}/rest/api/2/search"
    params = {"jql": jql, "fields": fields, "maxResults": limit}
    page = _get(sess, url, params, token)
    return list(page.get("issues") or [])


def _user_tickets_with_sprints(
    sess: requests.Session, base: str, token: str, sprint_field: str
) -> list[dict]:
    active_jql = (
        f"assignee = currentUser() AND project = {_PROJECT_KEY} "
        "AND sprint in openSprints() ORDER BY updated DESC"
    )
    issues = _search_tickets(
        sess, base, token, active_jql, sprint_field, _RECENT_TICKETS_LIMIT
    )
    if issues:
        return issues
    fallback_jql = (
        f"assignee = currentUser() AND project = {_PROJECT_KEY} "
        "AND updated >= -90d ORDER BY updated DESC"
    )
    return _search_tickets(
        sess, base, token, fallback_jql, sprint_field, _FALLBACK_TICKETS_LIMIT
    )


def _parse_sprint_legacy(raw: str) -> tuple[str, str] | None:
    sid = _SPRINT_LEGACY_ID_RE.search(raw)
    bid = _SPRINT_LEGACY_BOARD_RE.search(raw)
    if not sid or not bid:
        return None
    return sid.group(1), bid.group(1)


def _parse_sprint_dict(raw: dict) -> tuple[str, str] | None:
    sid = str(raw.get("id") or "")
    bid = str(raw.get("boardId") or raw.get("rapidViewId") or "")
    if not sid or not bid:
        return None
    return sid, bid


def _extract_sprint_board_pairs(field_value: object) -> list[tuple[str, str]]:
    if field_value is None:
        return []
    items = field_value if isinstance(field_value, list) else [field_value]
    pairs: list[tuple[str, str]] = []
    for item in items:
        if isinstance(item, dict):
            pair = _parse_sprint_dict(item)
        elif isinstance(item, str):
            pair = _parse_sprint_legacy(item)
        else:
            pair = None
        if pair is not None:
            pairs.append(pair)
    return pairs


def _tally_boards(issues: list[dict], sprint_field: str) -> list[BoardVote]:
    counts: dict[str, int] = {}
    for issue in issues:
        fields = (issue.get("fields") or {}) if isinstance(issue, dict) else {}
        for _sprint_id, board_id in _extract_sprint_board_pairs(
            fields.get(sprint_field)
        ):
            counts[board_id] = counts.get(board_id, 0) + 1
    return sorted(
        (BoardVote(b, n) for b, n in counts.items()),
        key=lambda v: (-v.votes, int(v.board_id) if v.board_id.isdigit() else 0),
    )


def _fetch_board(
    sess: requests.Session, base: str, token: str, board_id: str
) -> dict | None:
    try:
        raw = _get(
            sess,
            f"{base.rstrip('/')}/rest/agile/1.0/board/{board_id}",
            {},
            token,
        )
    except (LookupError, PermissionError, RuntimeError):
        return None
    return normalize_board(raw)


def _confidence(votes: list[BoardVote]) -> str:
    if not votes:
        return "low"
    top = votes[0].votes
    if len(votes) == 1:
        return "high" if top >= 3 else ("medium" if top >= 2 else "low")
    runner = votes[1].votes
    if top >= 2 and top >= 2 * runner:
        return "high"
    if top >= 2:
        return "medium"
    return "low"


def _materialize_top(
    sess: requests.Session, base: str, token: str, votes: list[BoardVote]
) -> list[dict]:
    out: list[dict] = []
    for vote in votes:
        board = _fetch_board(sess, base, token, vote.board_id)
        if board is None:
            continue
        out.append(
            {
                "team_id": board["id"],
                "team_name": board["team"],
                "group": board["group"],
                "votes": vote.votes,
            }
        )
    return out


def whoami_team(base_url: str = JIRA_BASE_URL) -> dict:
    token = resolve_token()
    with make_session(token) as sess:
        user = _myself(sess, base_url, token)
        sprint_field = _discover_sprint_field(sess, base_url, token)
        issues = _user_tickets_with_sprints(sess, base_url, token, sprint_field)
        votes = _tally_boards(issues, sprint_field)
        top = _materialize_top(sess, base_url, token, votes)
    return {"user": user, "confidence": _confidence(votes), "top": top}


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Infer the caller's HSDEV Scrum team from Jira",
    )
    parser.add_argument("--jira-base-url", default=JIRA_BASE_URL)
    parser.add_argument(
        "--json", action="store_true", help="emit JSON (default human-readable text)"
    )
    return parser.parse_args(argv)


def _format_text(payload: dict) -> str:
    user = payload["user"]
    header = f"User: {user['display_name']} ({user['name']})"
    confidence = f"Confidence: {payload['confidence']}"
    if not payload["top"]:
        return (
            f"{header}\n{confidence}\n"
            "No recent HSDEV assignments found — can't infer team."
        )
    rows = "\n".join(
        f"  {row['votes']:>3}  {row['group']} / {row['team_name']} "
        f"(board {row['team_id']})"
        for row in payload["top"]
    )
    return f"{header}\n{confidence}\nTop boards by recent assignment:\n{rows}"


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    try:
        payload = whoami_team(args.jira_base_url)
    except (PermissionError, LookupError, ValueError, RuntimeError) as exc:
        print(f"whoami_team: {exc}", file=sys.stderr)
        return ExitCode.UPSTREAM_ERROR
    output = stable_dumps(payload) if args.json else _format_text(payload)
    sys.stdout.write(output + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
