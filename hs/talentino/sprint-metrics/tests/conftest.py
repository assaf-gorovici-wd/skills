"""Fixtures for the sprint-metrics tests.

Everything runs offline: the Jira payloads are built by hand so the metric math
is asserted against known numbers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

_TESTS_DIR = Path(__file__).resolve().parent
_SCRIPTS = _TESTS_DIR.parent / "scripts"
for _path in (_SCRIPTS, _TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from lib.jira_fetcher import TOKEN_ENV_VARS  # noqa: E402
from lib.team_config import build_config, load_teams_file  # noqa: E402

HOURS = 3600

# A team that does not exist in config/teams.json. Behavioral tests (metric math,
# config merging, HTML rendering) build their config from this instead of the
# real committed file, so they keep passing no matter what any real team's
# labels or targets are set to. Only test_team_config.py's "real config" tests
# read the committed file, to check that it still parses.
SAMPLE_TEAMS_DOC: dict[str, Any] = {
    "schema_version": 1,
    "defaults": {
        "project_key": "DEMO",
        "jira_base_url": "https://jira2.workday.com",
        "board_id": None,
        "board_query": None,
        "sprint_name_prefix": None,
        "placeholder_labels": ["placeholder"],
        "goal_labels": [],
        "goal_label_all_tokens": ["sprint", "goal"],
        "done_statuses": ["Done", "Closed", "Resolved"],
        "initial_status": "Open",
        "tracked_statuses": ["Open", "In Progress", "In Review", "QA"],
        "cycle_start_statuses": ["In Progress"],
        "active_status_keywords": ["Progress", "Review"],
        "blocked_statuses": ["Blocked"],
        "bug_types": ["Bug"],
        "story_types": ["Story"],
        "task_types": ["Task", "Story"],
        "targets": {
            "breakdown_hours": 20,
            "cycle_time_days": 4,
            "velocity_pct": [80, 100],
            "sprint_goal_pct": 90,
        },
    },
    "teams": {
        "acme": {
            "display_name": "Acme Squad",
            "aliases": ["acme squad", "acme-squad"],
            "board_query": "AcmeBoard",
            "sprint_name_prefix": "Acme/",
        }
    },
}


def _stamp(day: int, hour: int = 9) -> str:
    return f"2026-07-{day:02d}T{hour:02d}:00:00.000+0000"


def make_issue(
    key: str,
    *,
    issue_type: str = "Task",
    status: str = "Done",
    estimate_hours: float = 0.0,
    created_day: int = 1,
    resolved_day: int | None = None,
    transitions: tuple[tuple[int, str], ...] = (),
    labels: tuple[str, ...] = (),
    assignee: str | None = "Ada Lovelace",
    time_spent_hours: float = 0.0,
    field_changes: tuple[tuple[int, str, str, str], ...] = (),
    initial_status: str = "Open",
    changelog_total: int | None = None,
) -> dict[str, Any]:
    """One Jira issue payload, including the changelog the metrics depend on.

    ``field_changes`` entries are ``(day, field, from, to)`` and carry both the raw
    and display forms, as Jira does -- an as-of rebuild reads the ``from`` side.
    """
    histories = []
    previous_status = initial_status
    for day, to_status in transitions:
        histories.append(
            {
                "created": _stamp(day),
                "items": [
                    {
                        "field": "status",
                        "fromString": previous_status,
                        "toString": to_status,
                    }
                ],
            }
        )
        previous_status = to_status
    for day, field, from_value, to_value in field_changes:
        histories.append(
            {
                "created": _stamp(day),
                "items": [
                    {
                        "field": field,
                        "from": from_value,
                        "fromString": from_value,
                        "to": to_value,
                        "toString": to_value,
                    }
                ],
            }
        )
    changelog: dict[str, Any] = {"histories": histories}
    if changelog_total is not None:
        changelog["total"] = changelog_total
    return {
        "key": key,
        "fields": {
            "summary": f"Summary for {key}",
            "status": {"name": status},
            "issuetype": {"name": issue_type},
            "assignee": {"displayName": assignee} if assignee else None,
            "labels": list(labels),
            "timeoriginalestimate": int(estimate_hours * HOURS),
            "timespent": int(time_spent_hours * HOURS),
            "created": _stamp(created_day),
            "resolutiondate": _stamp(resolved_day) if resolved_day else None,
        },
        "changelog": changelog,
    }


@pytest.fixture
def sample_teams_doc() -> dict[str, Any]:
    """A fresh copy so no test can mutate another's view of the fixture."""
    return json.loads(json.dumps(SAMPLE_TEAMS_DOC))


@pytest.fixture
def sample_cfg(sample_teams_doc):
    return build_config(sample_teams_doc, "acme")


@pytest.fixture
def sample_teams_file(tmp_path, sample_teams_doc) -> Path:
    """The synthetic doc written to disk, for tests that exercise the CLI."""
    path = tmp_path / "teams.json"
    path.write_text(json.dumps(sample_teams_doc), encoding="utf-8")
    return path


@pytest.fixture
def real_teams_doc() -> dict[str, Any]:
    """The actual committed config/teams.json -- only for testing that file itself."""
    return load_teams_file()


@pytest.fixture
def sprint_issues() -> list[dict[str, Any]]:
    """A six-issue sprint with known cycle, velocity and goal outcomes."""
    return [
        # cycle 2d, lead 3d, 1d Open then 2d In Progress
        make_issue(
            "HSDEV-1",
            estimate_hours=8,
            created_day=1,
            resolved_day=4,
            transitions=((2, "In Progress"), (4, "Done")),
            time_spent_hours=6,
        ),
        # bug: cycle 1d, lead 1d
        make_issue(
            "HSDEV-2",
            issue_type="Bug",
            estimate_hours=4,
            created_day=1,
            resolved_day=2,
            transitions=((1, "In Progress"), (2, "Done")),
            assignee=None,
        ),
        # committed but never started
        make_issue("HSDEV-3", status="Open", estimate_hours=24, created_day=1),
        # placeholder: a 13-day cycle that must not reach the medians
        make_issue(
            "HSDEV-4",
            labels=("placeholder",),
            created_day=1,
            resolved_day=14,
            transitions=((1, "In Progress"), (14, "Done")),
        ),
        # goal issue, done: cycle 3d, lead 5d
        make_issue(
            "HSDEV-5",
            labels=("sprint-goal",),
            estimate_hours=8,
            created_day=1,
            resolved_day=6,
            transitions=((3, "In Progress"), (6, "Done")),
        ),
        # goal issue, not done (other label spelling)
        make_issue(
            "HSDEV-6",
            status="In Progress",
            labels=("sprint_goal",),
            estimate_hours=8,
            created_day=1,
            transitions=((2, "In Progress"),),
        ),
    ]


@pytest.fixture
def no_jira_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in TOKEN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
