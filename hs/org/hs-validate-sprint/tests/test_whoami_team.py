"""Tests for whoami_team.py — caller's HSDEV team inference.

Mocks the four Jira endpoints (myself, field, search, board) with a stub
session so we can exercise the confidence-tally + sprint-field parsing
logic without hitting Jira.
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest
import requests
import whoami_team


@pytest.fixture(autouse=True)
def _set_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCP_JIRA_TOKEN", "test-token")


def _resp(body: object, status: int = 200) -> MagicMock:
    resp = MagicMock(spec=requests.Response)
    resp.status_code = status
    resp.headers = {}
    resp.text = json.dumps(body)
    resp.url = "https://jira2.workday.com/test"
    resp.json.return_value = body
    return resp


def _route(routes: dict[str, Any]) -> MagicMock:
    """Return a stub Session whose get() responds based on URL substring."""
    sess = MagicMock(spec=requests.Session)

    def get(url: str, params: dict | None = None, timeout: int = 30) -> MagicMock:
        for needle, payload in routes.items():
            if needle in url:
                if callable(payload):
                    return payload(url, params or {})
                return _resp(payload)
        raise AssertionError(f"unexpected URL in test: {url}")

    sess.get.side_effect = get
    return sess


_FIELD_DEFS = [
    {
        "id": "customfield_10005",
        "name": "Sprint",
        "schema": {"custom": whoami_team._SPRINT_FIELD_CUSTOM_TYPE},
    },
    {"id": "summary", "name": "Summary", "schema": {"type": "string"}},
]


def _issue_with_sprints(*sprint_blobs: object) -> dict:
    return {
        "key": "HSDEV-1",
        "fields": {"customfield_10005": list(sprint_blobs)},
    }


def _board(board_id: str, name: str) -> dict:
    return {"id": board_id, "name": name, "type": "scrum"}


def test_high_confidence_when_single_dominant_board(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    issues = [
        _issue_with_sprints({"id": str(i), "boardId": "143459"}) for i in range(1, 6)
    ]
    sess = _route(
        {
            "/myself": {"name": "doron.brand", "displayName": "Doron Brand"},
            "/field": _FIELD_DEFS,
            "/search": {"issues": issues},
            "/board/143459": _board("143459", "HS - Platform - Platform-Cloud"),
        }
    )
    monkeypatch.setattr(whoami_team, "make_session", lambda _t: sess)
    monkeypatch.setattr(sess, "__enter__", lambda *_: sess, raising=False)
    monkeypatch.setattr(sess, "__exit__", lambda *_a: None, raising=False)
    out = whoami_team.whoami_team("https://jira2.workday.com")
    assert out["user"] == {"name": "doron.brand", "display_name": "Doron Brand"}
    assert out["confidence"] == "high"
    assert out["top"] == [
        {
            "team_id": "143459",
            "team_name": "Platform-Cloud",
            "group": "Platform",
            "votes": 5,
        }
    ]


def test_medium_confidence_when_top_two_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # top=3 vs runner=2 -> 3 < 2*2, so confidence is medium not high
    issues = [
        _issue_with_sprints({"id": "1", "boardId": "100"}),
        _issue_with_sprints({"id": "2", "boardId": "100"}),
        _issue_with_sprints({"id": "3", "boardId": "100"}),
        _issue_with_sprints({"id": "4", "boardId": "200"}),
        _issue_with_sprints({"id": "5", "boardId": "200"}),
    ]
    sess = _route(
        {
            "/myself": {"name": "u", "displayName": "U"},
            "/field": _FIELD_DEFS,
            "/search": {"issues": issues},
            "/board/100": _board("100", "HS - Platform - Alpha"),
            "/board/200": _board("200", "HS - Platform - Beta"),
        }
    )
    monkeypatch.setattr(whoami_team, "make_session", lambda _t: sess)
    monkeypatch.setattr(sess, "__enter__", lambda *_: sess, raising=False)
    monkeypatch.setattr(sess, "__exit__", lambda *_a: None, raising=False)
    out = whoami_team.whoami_team()
    assert out["confidence"] == "medium"
    assert [row["team_name"] for row in out["top"]] == ["Alpha", "Beta"]


def test_low_confidence_when_no_recent_assignments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sess = _route(
        {
            "/myself": {"name": "ghost", "displayName": "Ghost"},
            "/field": _FIELD_DEFS,
            "/search": {"issues": []},
        }
    )
    monkeypatch.setattr(whoami_team, "make_session", lambda _t: sess)
    monkeypatch.setattr(sess, "__enter__", lambda *_: sess, raising=False)
    monkeypatch.setattr(sess, "__exit__", lambda *_a: None, raising=False)
    out = whoami_team.whoami_team()
    assert out["confidence"] == "low"
    assert out["top"] == []


def test_search_falls_back_to_recent_when_open_sprints_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def search_resp(_url: str, params: dict) -> MagicMock:
        jql = params.get("jql", "")
        calls.append(jql)
        if "openSprints()" in jql:
            return _resp({"issues": []})
        return _resp({"issues": [_issue_with_sprints({"id": "9", "boardId": "300"})]})

    sess = _route(
        {
            "/myself": {"name": "u", "displayName": "U"},
            "/field": _FIELD_DEFS,
            "/search": search_resp,
            "/board/300": _board("300", "HS - Core - Gamma"),
        }
    )
    monkeypatch.setattr(whoami_team, "make_session", lambda _t: sess)
    monkeypatch.setattr(sess, "__enter__", lambda *_: sess, raising=False)
    monkeypatch.setattr(sess, "__exit__", lambda *_a: None, raising=False)
    out = whoami_team.whoami_team()
    assert len(calls) == 2
    assert "openSprints()" in calls[0]
    assert "updated >= -90d" in calls[1]
    assert [row["team_name"] for row in out["top"]] == ["Gamma"]


def test_legacy_string_sprint_field_is_parsed() -> None:
    legacy = (
        "com.atlassian.greenhopper.service.sprint.Sprint@1a2b3c"
        "[id=42,rapidViewId=199,state=ACTIVE,name=Foo,startDate=...]"
    )
    pairs = whoami_team._extract_sprint_board_pairs([legacy])
    assert pairs == [("42", "199")]


def test_dict_sprint_field_with_rapid_view_id_is_parsed() -> None:
    pairs = whoami_team._extract_sprint_board_pairs([{"id": 7, "rapidViewId": 22}])
    assert pairs == [("7", "22")]


def test_unmatched_sprint_field_entries_are_ignored() -> None:
    pairs = whoami_team._extract_sprint_board_pairs([None, "garbage", {"id": 1}, 3.14])
    assert pairs == []


def test_json_output_is_stable_dumps_sorted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    issues = [_issue_with_sprints({"id": "1", "boardId": "100"})] * 3
    sess = _route(
        {
            "/myself": {"name": "u", "displayName": "U"},
            "/field": _FIELD_DEFS,
            "/search": {"issues": issues},
            "/board/100": _board("100", "HS - Platform - Alpha"),
        }
    )
    monkeypatch.setattr(whoami_team, "make_session", lambda _t: sess)
    monkeypatch.setattr(sess, "__enter__", lambda *_: sess, raising=False)
    monkeypatch.setattr(sess, "__exit__", lambda *_a: None, raising=False)
    rc = whoami_team.main(["--json"])
    assert rc == 0
    out = capsys.readouterr().out.strip()
    parsed = json.loads(out)
    assert parsed["confidence"] == "high"
    assert list(parsed.keys()) == ["confidence", "top", "user"]
