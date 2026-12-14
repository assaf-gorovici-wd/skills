import pytest
from lib import jira_fetcher, windows


class _Resp:
    status_code = 200

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def _issues(*keys: str) -> _Resp:
    return _Resp({"issues": [{"key": k} for k in keys], "total": len(keys)})


class _SearchSession:
    # Echoes the jql back as an issue key so each concurrent search is distinct.
    def get(
        self, url: str, params: dict | None = None, timeout: int | None = None
    ) -> _Resp:
        return _issues((params or {}).get("jql", ""))


class _RoutedSession:
    # Routes /myself to an identity doc and /search to a fixed issue page.
    def get(
        self, url: str, params: dict | None = None, timeout: int | None = None
    ) -> _Resp:
        if url.endswith("/myself"):
            return _Resp({"name": "owner", "key": "owner"})
        return _issues("K-1")


def test_author_expr() -> None:
    assert jira_fetcher._author_expr(None) == "currentUser()"
    assert jira_fetcher._author_expr("or.hasson") == '"or.hasson"'


def test_run_searches_preserves_spec_order() -> None:
    specs = [
        jira_fetcher._SearchSpec("a", "JQL-A", "summary"),
        jira_fetcher._SearchSpec("b", "JQL-B", "summary"),
        jira_fetcher._SearchSpec("c", "JQL-C", "summary"),
    ]
    results = jira_fetcher._run_searches(
        _SearchSession(), jira_fetcher.FetchConfig(), "t", specs
    )
    assert [r[0]["key"] for r in results] == ["JQL-A", "JQL-B", "JQL-C"]


def test_today_prefers_sprint_and_falls_back_to_recent() -> None:
    sprint, recent = [{"key": "S-1"}], [{"key": "R-1"}]
    # Active sprint present -> only sprint items; the recent noise is dropped.
    with_sprint = jira_fetcher._today_from_raw(sprint, recent, "https://j")
    assert [i["key"] for i in with_sprint] == ["S-1"]
    assert with_sprint[0]["in_active_sprint"] is True
    # No active sprint -> fall back to recently-updated open issues.
    no_sprint = jira_fetcher._today_from_raw([], recent, "https://j")
    assert [i["key"] for i in no_sprint] == ["R-1"]
    assert no_sprint[0]["in_active_sprint"] is False


def test_worklog_truncation_warns(capsys: pytest.CaptureFixture[str]) -> None:
    raw = {
        "key": "HSDEV-9",
        "fields": {
            "worklog": {
                "total": 50,
                "worklogs": [
                    {
                        "timeSpentSeconds": 60,
                        "started": "2026-06-30T09:00:00.000+0000",
                        "author": {"name": "or.hasson"},
                    }
                ],
            }
        },
    }
    out = jira_fetcher.normalize_worked_issue(raw, "https://j")
    assert len(out["worklog"]) == 1  # still uses the inline entries
    assert "1/50" in capsys.readouterr().err  # warned that it was truncated


def test_fetch_all_default_fetches_identity_and_issues() -> None:
    subject_raw, worked, today = jira_fetcher.fetch_all(
        _RoutedSession(),
        jira_fetcher.FetchConfig(),
        "t",
        None,
        windows.resolve_window("2026-06-30", 1),
    )
    assert subject_raw["name"] == "owner"
    assert [i["key"] for i in worked] == ["K-1"]
    assert [i["key"] for i in today] == ["K-1"]
