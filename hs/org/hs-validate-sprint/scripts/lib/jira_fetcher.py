import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass

import requests
from lib._constants import (
    DEFAULT_EPIC_LINK_FIELD,
    DEFAULT_PARENT_LINK_FIELD,
    JIRA_BASE_URL,
    JIRA_KEY_NUMBER,
    JIRA_KEY_PROJECT,
    MODE_BOARD_ID,
    MODE_GROUP,
    TEAM_MODES,
)
from lib._http import (
    PAGE_SIZE_ISSUES as _PAGE_SIZE_ISSUES,
    PAGE_SIZE_META as _PAGE_SIZE_META,
    get as _get,
    make_session as make_session,
    paginate as _paginate,
)

_TOKEN_ENV_VARS: tuple[str, ...] = ("MCP_JIRA_TOKEN", "JIRA_TOKEN", "JIRA_PAT")
_GROUP_BOARD_NAME_REGEX = re.compile(r"^HS\s*-\s*([^-]+?)\s*-\s*(.+?)\s*$")
_GROUP_FALLBACK_NAME = "Other"
_VARIANT_SUFFIX_REGEX = re.compile(
    r"\s*[-(]\s*(?:with\s+swimlanes|kanban|copy|backup|old|legacy|v\d+)\s*\)?\s*$",
    re.IGNORECASE,
)
_MAX_KEYS_PER_BATCH = 100
_JIRA_KEY_RE = re.compile(rf"^{JIRA_KEY_PROJECT}-{JIRA_KEY_NUMBER}$")

FETCH_ERRORS: tuple[type[BaseException], ...] = (
    ValueError,
    PermissionError,
    LookupError,
    RuntimeError,
    requests.RequestException,
    KeyError,
)
_ISSUE_FIELDS = (
    "summary,status,issuetype,assignee,labels,parent,timeoriginalestimate,timeestimate"
)
_EPIC_FIELDS = "summary,status,issuetype,issuelinks"
_TARGET_FIELDS = "summary,status,issuetype,project"


@dataclass(frozen=True)
class FetchConfig:
    base_url: str = JIRA_BASE_URL
    project_key: str = "HSDEV"
    epic_link_field: str = DEFAULT_EPIC_LINK_FIELD
    parent_link_field: str = DEFAULT_PARENT_LINK_FIELD


def jira_url(base: str, key: str) -> str:
    return f"{base.rstrip('/')}/browse/{key}"


def sprint_url(base: str, board_id: str, sprint_id: str) -> str:
    return (
        f"{base.rstrip('/')}/secure/RapidBoard.jspa"
        f"?rapidView={board_id}&view=planning.nodetail&sprint={sprint_id}"
    )


def resolve_token() -> str:
    for name in _TOKEN_ENV_VARS:
        if value := os.environ.get(name):
            return value
    raise ValueError(
        "No Jira token found. Set one of MCP_JIRA_TOKEN, JIRA_TOKEN, or JIRA_PAT to a "
        "Workday-Jira Bearer PAT (jira2.workday.com -> My Account -> Personal Access Tokens)."
    )


def _derive_group(board_name: str) -> tuple[str, str]:
    match = _GROUP_BOARD_NAME_REGEX.match(board_name or "")
    if not match:
        return _GROUP_FALLBACK_NAME, board_name or ""
    return match.group(1).strip(), match.group(2).strip()


def normalize_board(raw: dict) -> dict:
    name = str(raw.get("name") or "")
    group, team = _derive_group(name)
    return {
        "id": str(raw.get("id") or ""),
        "name": name,
        "type": str(raw.get("type") or "scrum"),
        "group": group,
        "team": team,
    }


def _is_scrum_board(b: dict) -> bool:
    return (b.get("type") or "scrum").lower() == "scrum"


def _canonical_team(team: str) -> str:
    return _VARIANT_SUFFIX_REGEX.sub("", team or "").strip()


def _board_priority(b: dict) -> tuple[int, int]:
    is_variant = 1 if _VARIANT_SUFFIX_REGEX.search(b["team"]) else 0
    try:
        bid = int(b["id"])
    except (TypeError, ValueError):
        bid = 0
    return (is_variant, bid)


def _log_deduped(loser: dict, winner: dict) -> None:
    print(
        f"validate-sprint: deduped board {loser['id']} '{loser['name']}' "
        f"(variant of {winner['team']!r})",
        file=sys.stderr,
    )


def dedupe_variant_boards(boards: list[dict]) -> list[dict]:
    winners: dict[tuple[str, str], dict] = {}
    for b in boards:
        key = (b["group"], _canonical_team(b["team"]).lower())
        current = winners.get(key)
        if current is None:
            winners[key] = b
            continue
        keep, drop = (
            (b, current)
            if _board_priority(b) < _board_priority(current)
            else (current, b)
        )
        winners[key] = keep
        _log_deduped(drop, keep)
    return list(winners.values())


def _fetch_one_board(
    sess: requests.Session, cfg: FetchConfig, board_id: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/agile/1.0/board/{board_id}"
    raw = _get(sess, url, {}, token)
    if not _is_scrum_board(raw):
        raise LookupError(f"board {board_id} is not a scrum board")
    return [normalize_board(raw)]


def fetch_boards(
    sess: requests.Session, cfg: FetchConfig, board_id: str | None, token: str
) -> list[dict]:
    if board_id:
        return _fetch_one_board(sess, cfg, board_id, token)
    url = f"{cfg.base_url}/rest/agile/1.0/board"
    params = {"type": "scrum", "projectKeyOrId": cfg.project_key}
    raw = _paginate(sess, url, params, token, key="values", size=_PAGE_SIZE_META)
    normalized = [normalize_board(b) for b in raw if _is_scrum_board(b)]
    return dedupe_variant_boards(normalized)


def _matches_scope(
    b: dict, mode: str, group: str | None, wanted_teams: set[str], board_id: str | None
) -> bool:
    if mode == MODE_BOARD_ID:
        return b["id"] == board_id
    if mode == MODE_GROUP:
        return b["group"] == group
    if mode in TEAM_MODES:
        return b["team"].lower() in wanted_teams
    return True


def filter_boards_to_scope(
    boards: list[dict],
    mode: str,
    group: str | None,
    team_names: tuple[str, ...],
    board_id: str | None,
    max_teams: int,
) -> list[dict]:
    wanted = {n.lower() for n in team_names}
    out = sorted(
        (b for b in boards if _matches_scope(b, mode, group, wanted, board_id)),
        key=lambda b: (b["group"], b["name"].lower()),
    )
    return out[:max_teams] if max_teams > 0 else out


def _normalize_sprint(raw: dict) -> dict:
    return {
        "id": str(raw.get("id") or ""),
        "name": str(raw.get("name") or ""),
        "state": str(raw.get("state") or ""),
        "start_date": raw.get("startDate") or "",
        "end_date": raw.get("endDate") or "",
        "goal": raw.get("goal") or "",
    }


def fetch_sprints_for_board(
    sess: requests.Session, cfg: FetchConfig, board_id: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/agile/1.0/board/{board_id}/sprint"
    params = {"state": "active,closed"}
    raw = _paginate(sess, url, params, token, key="values", size=_PAGE_SIZE_META)
    return sorted((_normalize_sprint(s) for s in raw), key=lambda s: int(s["id"] or 0))


def _recency_key(s: dict) -> tuple[str, int]:
    return s.get("end_date") or "", int(s.get("id") or 0)


def _sort_recent(sprints: list[dict]) -> list[dict]:
    return sorted(sprints, key=_recency_key, reverse=True)


def _by_state(sprints: list[dict], state: str) -> list[dict]:
    return [s for s in sprints if s["state"] == state]


def _pick_current_sprint(sprints: list[dict]) -> dict | None:
    candidates = _by_state(sprints, "active") or _by_state(sprints, "closed")
    return max(candidates, key=_recency_key, default=None)


def _warn_missing_start_date(current: dict) -> None:
    print(
        f"validate-sprint: warning: sprint {current.get('id')} "
        f"'{current.get('name')}' has no start_date; "
        "previous-sprints resolution returned empty.",
        file=sys.stderr,
    )


def _pick_previous_sprints(
    sprints: list[dict], current: dict | None, n: int
) -> list[dict]:
    if not current or n <= 0:
        return []
    cutoff = current.get("start_date") or ""
    if not cutoff:
        _warn_missing_start_date(current)
        return []
    closed = [
        s
        for s in _by_state(sprints, "closed")
        if s["id"] != current["id"] and (s.get("end_date") or "") < cutoff
    ]
    return _sort_recent(closed)[:n]


def resolve_current_and_previous(
    sprints: list[dict],
    previous_sprints: int,
    sprint_id: str | None = None,
    sprint_name: str | None = None,
) -> tuple[dict | None, list[dict]]:
    if sprint_id:
        return next((s for s in sprints if s["id"] == sprint_id), None), []
    if sprint_name:
        wanted = sprint_name.lower()
        return next((s for s in sprints if s["name"].lower() == wanted), None), []
    current = _pick_current_sprint(sprints)
    return current, _pick_previous_sprints(sprints, current, previous_sprints)


def _normalize_assignee(raw: dict | None) -> dict | None:
    if not isinstance(raw, dict):
        return None
    return {
        "display_name": raw.get("displayName") or "",
        "name": raw.get("name") or "",
        "email": raw.get("emailAddress") or "",
    }


def _normalize_status(raw: dict | None) -> dict:
    safe = raw or {}
    cat = safe.get("statusCategory") or {}
    return {
        "name": safe.get("name") or "",
        "category": cat.get("name") or "Other",
        "color": (cat.get("key") or "default").lower(),
    }


def _base_record(raw: dict, base_url: str, default_type: str = "") -> tuple[dict, dict]:
    fields = raw.get("fields") or {}
    key = str(raw.get("key") or "")
    return fields, {
        "key": key,
        "url": jira_url(base_url, key),
        "summary": fields.get("summary") or "",
        "issue_type": (fields.get("issuetype") or {}).get("name") or default_type,
        "status": _normalize_status(fields.get("status")),
    }


def _normalize_issue(raw: dict, base_url: str, epic_link_field: str) -> dict:
    fields, base = _base_record(raw, base_url)
    return {
        **base,
        "assignee": _normalize_assignee(fields.get("assignee")),
        "labels": list(fields.get("labels") or []),
        "epic_key": str(fields.get(epic_link_field) or ""),
        "parent_key": str((fields.get("parent") or {}).get("key") or ""),
        "original_estimate_hours": _seconds_to_hours(
            fields.get("timeoriginalestimate")
        ),
        "remaining_estimate_hours": _seconds_to_hours(fields.get("timeestimate")),
    }


def _seconds_to_hours(value: object) -> float:
    if not isinstance(value, int | float) or value <= 0:
        return 0.0
    return round(value / 3600, 2)


def _normalize_parent_link_value(raw: object) -> str:
    if raw is None:
        return ""
    candidate = str(raw).strip()
    if not candidate or candidate.lower() == "none":
        return ""
    return candidate if _JIRA_KEY_RE.match(candidate) else ""


def _normalize_contained_targets(issuelinks: list, base_url: str) -> list[dict]:
    targets = (
        _normalize_target(inward, base_url)
        for link in issuelinks or []
        if (link.get("type") or {}).get("name") == "Contains"
        and (inward := link.get("inwardIssue"))
    )
    return sorted(targets, key=lambda t: t["key"])


def _normalize_epic(raw: dict, base_url: str, parent_link_field: str) -> dict:
    fields, base = _base_record(raw, base_url, default_type="Epic")
    parent_link = _normalize_parent_link_value(fields.get(parent_link_field))
    return {
        **base,
        "parent_link": parent_link,
        "parent_link_url": jira_url(base_url, parent_link) if parent_link else "",
        "contains_inward_targets": _normalize_contained_targets(
            fields.get("issuelinks") or [], base_url
        ),
    }


def _normalize_target(raw: dict, base_url: str) -> dict:
    fields, base = _base_record(raw, base_url)
    project = fields.get("project") or {}
    key = base["key"]
    fallback = key.split("-", 1)[0] if "-" in key else ""
    return {**base, "project_key": str(project.get("key") or fallback)}


def fetch_issues_for_sprint(
    sess: requests.Session, cfg: FetchConfig, sprint_id: str, token: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/agile/1.0/sprint/{sprint_id}/issue"
    params = {"fields": f"{_ISSUE_FIELDS},{cfg.epic_link_field}"}
    raw = _paginate(sess, url, params, token, key="issues", size=_PAGE_SIZE_ISSUES)
    return sorted(
        (_normalize_issue(it, cfg.base_url, cfg.epic_link_field) for it in raw),
        key=lambda i: i["key"],
    )


def _chunked(keys: Iterable[str], size: int) -> list[list[str]]:
    valid = [k for k in keys if _JIRA_KEY_RE.match(k or "")]
    return [valid[i : i + size] for i in range(0, len(valid), size)]


def _build_keys_jql(keys: list[str]) -> str:
    quoted = ",".join(f'"{k}"' for k in keys)
    return f"key in ({quoted})"


def _search_chunk(
    sess: requests.Session, cfg: FetchConfig, chunk: list[str], token: str, fields: str
) -> list[dict]:
    url = f"{cfg.base_url}/rest/api/2/search"
    params = {"jql": _build_keys_jql(chunk), "fields": fields}
    return _paginate(sess, url, params, token, key="issues", size=_PAGE_SIZE_ISSUES)


def _search_by_keys(
    sess: requests.Session,
    cfg: FetchConfig,
    keys: list[str],
    token: str,
    *,
    fields: str,
    normalize,
) -> list[dict]:
    chunks = _chunked(keys, _MAX_KEYS_PER_BATCH)
    raw = [item for c in chunks for item in _search_chunk(sess, cfg, c, token, fields)]
    return sorted((normalize(item) for item in raw), key=lambda x: x["key"])


def fetch_epics_batch(
    sess: requests.Session, cfg: FetchConfig, keys: list[str], token: str
) -> list[dict]:
    fields = f"{_EPIC_FIELDS},{cfg.parent_link_field}"
    return _search_by_keys(
        sess,
        cfg,
        keys,
        token,
        fields=fields,
        normalize=lambda e: _normalize_epic(e, cfg.base_url, cfg.parent_link_field),
    )


def fetch_parent_targets_batch(
    sess: requests.Session, cfg: FetchConfig, keys: list[str], token: str
) -> list[dict]:
    return _search_by_keys(
        sess,
        cfg,
        keys,
        token,
        fields=_TARGET_FIELDS,
        normalize=lambda t: _normalize_target(t, cfg.base_url),
    )


def log_failure(scope_label: str, exc: BaseException) -> None:
    print(f"{scope_label}: {exc.__class__.__name__}: {exc}", file=sys.stderr)
