"""Jira reads for the sprint metrics report.

Sprints are resolved through the Agile board API rather than by parsing sprint
names, so any team's naming scheme works. Issues are always fetched with
``expand=changelog`` -- the changelog is what makes time-in-status, cycle time
and lead time computable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests
from lib._http import (
    PAGE_SIZE_ISSUES as _PAGE_SIZE_ISSUES,
    PAGE_SIZE_META as _PAGE_SIZE_META,
    get as _get,
    make_session as make_session,
    paginate as _paginate,
)

JIRA_BASE_URL = "https://jira2.workday.com"
TOKEN_ENV_VARS: tuple[str, ...] = ("MCP_JIRA_TOKEN", "JIRA_TOKEN", "JIRA_PAT")

ISSUE_FIELDS = (
    "summary,status,issuetype,assignee,labels,"
    "timeoriginalestimate,timespent,created,resolutiondate"
)

FETCH_ERRORS: tuple[type[BaseException], ...] = (
    ValueError,
    PermissionError,
    LookupError,
    RuntimeError,
    requests.RequestException,
    KeyError,
)


@dataclass(frozen=True)
class FetchConfig:
    base_url: str = JIRA_BASE_URL
    project_key: str = "HSDEV"


def resolve_token() -> str:
    for name in TOKEN_ENV_VARS:
        if value := os.environ.get(name):
            return value
    raise ValueError(
        "No Jira token found. Set one of MCP_JIRA_TOKEN, JIRA_TOKEN, or JIRA_PAT to a "
        "Workday-Jira Bearer PAT (jira2.workday.com -> My Account -> Personal Access "
        "Tokens)."
    )


def jira_url(base: str, key: str) -> str:
    return f"{base.rstrip('/')}/browse/{key}"


def sprint_url(base: str, board_id: str, sprint_id: str) -> str:
    return (
        f"{base.rstrip('/')}/secure/RapidBoard.jspa"
        f"?rapidView={board_id}&view=planning.nodetail&sprint={sprint_id}"
    )


def _is_scrum_board(raw: dict) -> bool:
    return (raw.get("type") or "scrum").lower() == "scrum"


def normalize_board(raw: dict) -> dict:
    return {
        "id": str(raw.get("id") or ""),
        "name": str(raw.get("name") or ""),
        "type": str(raw.get("type") or "scrum"),
    }


def fetch_boards(
    sess: requests.Session, cfg: FetchConfig, token: str, query: str | None = None
) -> list[dict]:
    """All scrum boards for the project, optionally narrowed by Jira-side search."""
    url = f"{cfg.base_url}/rest/agile/1.0/board"
    params: dict[str, str] = {"type": "scrum", "projectKeyOrId": cfg.project_key}
    if query:
        params["name"] = query
    raw = _paginate(sess, url, params, token, key="values", size=_PAGE_SIZE_META)
    boards = [normalize_board(b) for b in raw if _is_scrum_board(b)]
    return sorted(boards, key=lambda b: (b["name"].lower(), b["id"]))


def match_boards(boards: list[dict], query: str) -> list[dict]:
    """Boards whose name matches ``query`` -- exact first, then substring."""
    wanted = (query or "").strip().lower()
    if not wanted:
        return list(boards)
    exact = [b for b in boards if b["name"].lower() == wanted]
    if exact:
        return exact
    return [b for b in boards if wanted in b["name"].lower()]


def resolve_board_id(
    sess: requests.Session, cfg: FetchConfig, token: str, query: str
) -> str:
    """The single board matching ``query``, or a LookupError naming the options."""
    candidates = match_boards(fetch_boards(sess, cfg, token, query), query)
    if not candidates:
        # The Jira-side name filter is strict about spacing; retry unfiltered.
        candidates = match_boards(fetch_boards(sess, cfg, token), query)
    if not candidates:
        raise LookupError(
            f"no scrum board in {cfg.project_key} matches {query!r}; "
            "pass --board-id instead"
        )
    if len(candidates) > 1:
        listed = ", ".join(f"{b['name']} (id {b['id']})" for b in candidates[:10])
        raise LookupError(
            f"{len(candidates)} boards match {query!r}: {listed}. "
            "Narrow --board-query or pass --board-id."
        )
    return candidates[0]["id"]


def _normalize_sprint(raw: dict) -> dict:
    return {
        "id": str(raw.get("id") or ""),
        "name": str(raw.get("name") or ""),
        "state": str(raw.get("state") or ""),
        "start_date": raw.get("startDate") or "",
        "end_date": raw.get("endDate") or "",
        # When the sprint was actually completed, which is what a closed sprint's
        # metrics are frozen to. Absent while the sprint is still running.
        "complete_date": raw.get("completeDate") or "",
        "goal": raw.get("goal") or "",
    }


def sprint_cutoff(sprint: dict | None) -> str:
    """The instant a sprint's state should be frozen at, or "" while it runs."""
    if not sprint or sprint.get("state") == "active":
        return ""
    return sprint.get("complete_date") or sprint.get("end_date") or ""


def fetch_sprints_for_board(
    sess: requests.Session, cfg: FetchConfig, board_id: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/agile/1.0/board/{board_id}/sprint"
    params = {"state": "active,closed"}
    raw = _paginate(sess, url, params, token, key="values", size=_PAGE_SIZE_META)
    return sorted((_normalize_sprint(s) for s in raw), key=lambda s: int(s["id"] or 0))


def filter_sprints_by_prefix(sprints: list[dict], prefix: str | None) -> list[dict]:
    if not prefix:
        return sprints
    wanted = prefix.lower()
    matched = [s for s in sprints if s["name"].lower().startswith(wanted)]
    return matched or sprints


def _recency_key(sprint: dict) -> tuple[str, int]:
    return sprint.get("end_date") or "", int(sprint.get("id") or 0)


def _by_state(sprints: list[dict], state: str) -> list[dict]:
    return [s for s in sprints if s["state"] == state]


def _find_sprint(
    sprints: list[dict], sprint_id: str | None, sprint_name: str | None
) -> dict:
    if sprint_id:
        for sprint in sprints:
            if sprint["id"] == str(sprint_id):
                return sprint
        raise LookupError(f"sprint id {sprint_id} is not on this board")
    wanted = (sprint_name or "").strip().lower()
    for sprint in sprints:
        if sprint["name"].lower() == wanted:
            return sprint
    partial = [s for s in sprints if wanted and wanted in s["name"].lower()]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        listed = ", ".join(s["name"] for s in partial[:10])
        raise LookupError(f"{sprint_name!r} matches several sprints: {listed}")
    raise LookupError(f"sprint {sprint_name!r} is not on this board")


def pick_current_sprint(sprints: list[dict]) -> dict | None:
    candidates = _by_state(sprints, "active") or _by_state(sprints, "closed")
    return max(candidates, key=_recency_key, default=None)


def pick_previous_sprint(sprints: list[dict], current: dict | None) -> dict | None:
    """The sprint immediately before ``current`` when ordered by end date.

    End dates rather than start dates: Jira sprint boundaries overlap by hours,
    so a sprint often ends after its successor has already started.
    """
    if not current:
        return None
    cutoff = _recency_key(current)
    earlier = [
        s for s in sprints if s["id"] != current["id"] and _recency_key(s) < cutoff
    ]
    return max(earlier, key=_recency_key, default=None)


def resolve_current_and_previous(
    sprints: list[dict],
    sprint_id: str | None = None,
    sprint_name: str | None = None,
) -> tuple[dict | None, dict | None]:
    if sprint_id or sprint_name:
        current = _find_sprint(sprints, sprint_id, sprint_name)
    else:
        current = pick_current_sprint(sprints)
    return current, pick_previous_sprint(sprints, current)


def fetch_sprint_issues(
    sess: requests.Session, cfg: FetchConfig, sprint_id: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/agile/1.0/sprint/{sprint_id}/issue"
    params = {"fields": ISSUE_FIELDS, "expand": "changelog"}
    return _paginate(sess, url, params, token, key="issues", size=_PAGE_SIZE_ISSUES)


def fetch_issues_by_sprint_name(
    sess: requests.Session, cfg: FetchConfig, sprint_name: str, token: str
) -> list[dict]:
    """JQL fallback for when no board is configured, keyed on the sprint name."""
    escaped = sprint_name.replace('"', '\\"')
    jql = f'sprint = "{escaped}" AND project = {cfg.project_key} ORDER BY created ASC'
    url = f"{cfg.base_url}/rest/api/2/search"
    params = {"jql": jql, "fields": ISSUE_FIELDS, "expand": "changelog"}
    return _paginate(sess, url, params, token, key="issues", size=_PAGE_SIZE_ISSUES)


def fetch_board_meta(
    sess: requests.Session, cfg: FetchConfig, board_id: str, token: str
) -> dict:
    url = f"{cfg.base_url}/rest/agile/1.0/board/{board_id}"
    return normalize_board(_get(sess, url, {}, token))
