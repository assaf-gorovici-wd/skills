import json
from pathlib import Path

from lib import jira_fetcher
from lib._constants import (
    DEFAULT_INVESTMENT_TYPE,
    DEFAULT_NEW_FEATURE_TYPE,
    JIRA_BASE_URL,
)

_DEFAULT_STATUS = {
    "name": "In Progress",
    "category": "indeterminate",
    "color": "yellow",
}

_DEFAULT_ASSIGNEE = {"name": "alice", "display_name": "Alice Example"}


def jira_url(key: str) -> str:
    return jira_fetcher.jira_url(JIRA_BASE_URL, key)


def _sprint_url(sprint_id: str) -> str:
    return jira_fetcher.sprint_url(JIRA_BASE_URL, "1", sprint_id)


def _ref(key: str) -> dict:
    return {"key": key, "url": jira_url(key)}


def make_target(key: str, issue_type: str, summary: str = "") -> dict:
    return {**_ref(key), "issue_type": issue_type, "summary": summary}


def make_contained(key: str, issue_type: str = DEFAULT_NEW_FEATURE_TYPE) -> dict:
    return make_target(key, issue_type)


def make_issue(key: str, **opts: object) -> dict:
    assignee = opts["assignee"] if "assignee" in opts else dict(_DEFAULT_ASSIGNEE)
    orig = opts["original_estimate_hours"] if "original_estimate_hours" in opts else 8.0
    rem = opts["remaining_estimate_hours"] if "remaining_estimate_hours" in opts else 0
    return {
        **_ref(key),
        "summary": f"Summary {key}",
        "status": dict(opts.get("status") or _DEFAULT_STATUS),
        "issue_type": opts.get("issue_type", "Story"),
        "assignee": assignee,
        "epic_key": opts.get("epic_key"),
        "parent_key": opts.get("parent_key"),
        "original_estimate_hours": float(orig or 0),
        "remaining_estimate_hours": float(rem or 0),
    }


def make_epic(
    key: str, parent_link_key: str | None = None, contained_in: list[dict] | None = None
) -> dict:
    return {
        **_ref(key),
        "summary": f"Epic {key}",
        "issue_type": "Epic",
        "status": dict(_DEFAULT_STATUS),
        "parent_link": parent_link_key,
        "parent_link_url": jira_url(parent_link_key) if parent_link_key else "",
        "contains_inward_targets": list(contained_in or []),
    }


def make_sprint(sprint_id: str, name: str, **opts: object) -> dict:
    return {
        "sprint_id": sprint_id,
        "sprint_name": name,
        "sprint_state": opts.get("state", "active"),
        "sprint_url": _sprint_url(sprint_id),
        "start_date": "2025-12-01",
        "end_date": opts.get("end_date", "2026-01-01"),
        "is_current": bool(opts.get("is_current", False)),
        "sprint_status": opts.get("sprint_status", "ok"),
        "error_message": None,
        "_issues": list(opts.get("issues") or []),
        "_epics": list(opts.get("epics") or []),
        "_targets": list(opts.get("targets") or []),
    }


def make_team(team_id: str, **opts: object) -> dict:
    board = {
        "id": team_id,
        "group": opts.get("group", "Platform"),
        "team": opts.get("team", "Auto"),
        "name": opts.get("board_name", "Auto Streamboard"),
    }
    return {
        "board": board,
        "team_status": opts.get("team_status", "ok"),
        "error_message": None,
        "sprints": list(opts.get("sprints") or []),
    }


def compliant_epic() -> dict:
    return make_epic("HSDEV-2", "POI-685", [make_contained("HSDEV-9")])


def investment_target() -> dict:
    return make_target("POI-685", DEFAULT_INVESTMENT_TYPE)


def write_inputs(inputs_dir: Path, teams: list[dict]) -> None:
    inputs_dir.mkdir(parents=True, exist_ok=True)
    _write_json(inputs_dir / "boards.json", [t["board"] for t in teams])
    for team in teams:
        _write_team(inputs_dir / "per_team" / team["board"]["id"], team)


def _write_team(team_dir: Path, team: dict) -> None:
    team_dir.mkdir(parents=True, exist_ok=True)
    meta = {"team_status": team["team_status"], "error_message": team["error_message"]}
    _write_json(team_dir / "meta.json", meta)
    for sprint in team["sprints"]:
        _write_sprint(team_dir / "sprints" / sprint["sprint_id"], sprint)


def _write_sprint(sprint_dir: Path, sprint: dict) -> None:
    sprint_dir.mkdir(parents=True, exist_ok=True)
    meta = {k: v for k, v in sprint.items() if not k.startswith("_")}
    _write_json(sprint_dir / "sprint_meta.json", meta)
    _write_json(sprint_dir / "issues.json", sprint["_issues"])
    _write_json(sprint_dir / "epics.json", sprint["_epics"])
    _write_json(sprint_dir / "parent_link_targets.json", sprint["_targets"])


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
