"""Rebuilding issue state as of a closed sprint's close date.

The sprint below closes on 10 July. Everything that happens on 20 July is the
post-close drift that made live reports for old sprints unusable: a ticket
closed late, an estimate corrected, hours logged, a label added.
"""

from __future__ import annotations

from conftest import make_issue
from lib.jira_fetcher import sprint_cutoff
from lib.metrics import calculate_metrics, parse_issue, parse_jira_datetime

CLOSE = parse_jira_datetime("2026-07-10T18:00:00.000+0000")


def _drifting_issues() -> list[dict]:
    return [
        # Done inside the sprint: identical either way.
        make_issue(
            "HSDEV-1",
            estimate_hours=8,
            created_day=1,
            resolved_day=4,
            transitions=((2, "In Progress"), (4, "Done")),
        ),
        # Still Open at close, closed ten days later.
        make_issue(
            "HSDEV-2",
            estimate_hours=8,
            created_day=1,
            resolved_day=20,
            transitions=((2, "In Progress"), (20, "Done")),
        ),
    ]


def test_late_close_is_not_credited_to_the_sprint(sample_cfg):
    frozen = calculate_metrics(_drifting_issues(), "S", sample_cfg, as_of=CLOSE)
    assert frozen["metrics"]["velocity"]["value"] == 50.0

    live = calculate_metrics(_drifting_issues(), "S", sample_cfg)
    assert live["metrics"]["velocity"]["value"] == 100.0


def test_status_and_resolution_roll_back(sample_cfg):
    frozen = calculate_metrics(_drifting_issues(), "S", sample_cfg, as_of=CLOSE)
    late = next(i for i in frozen["issues"] if i["key"] == "HSDEV-2")
    assert late["status"] == "In Progress"
    assert late["is_done"] is False
    assert late["resolved"] is None
    # No resolution means no cycle or lead time to report.
    assert late["cycle_time"] is None
    assert late["lead_time"] is None


def test_estimate_and_logged_time_roll_back(sample_cfg):
    issue = make_issue(
        "HSDEV-3",
        estimate_hours=40,
        created_day=1,
        resolved_day=5,
        transitions=((2, "In Progress"), (5, "Done")),
        time_spent_hours=30,
        field_changes=(
            (20, "timeoriginalestimate", "28800", "144000"),
            (20, "timespent", "36000", "108000"),
        ),
    )
    frozen = parse_issue(issue, sample_cfg, as_of=CLOSE)
    assert frozen["original_estimate"] == 8.0
    assert frozen["time_spent"] == 10.0

    live = parse_issue(issue, sample_cfg)
    assert live["original_estimate"] == 40.0
    assert live["time_spent"] == 30.0


def test_labels_roll_back(sample_cfg):
    issue = make_issue(
        "HSDEV-4",
        status="Open",
        created_day=1,
        labels=("sprint-goal", "placeholder"),
        field_changes=((20, "labels", "", "sprint-goal placeholder"),),
    )
    frozen = parse_issue(issue, sample_cfg, as_of=CLOSE)
    assert frozen["labels"] == []
    assert frozen["is_goal"] is False
    assert frozen["is_placeholder"] is False

    assert parse_issue(issue, sample_cfg)["is_goal"] is True


def test_issues_created_after_close_are_dropped(sample_cfg):
    issues = [
        make_issue("HSDEV-1", estimate_hours=8, created_day=1, resolved_day=4),
        make_issue("HSDEV-9", estimate_hours=8, created_day=20, resolved_day=21),
    ]
    frozen = calculate_metrics(issues, "S", sample_cfg, as_of=CLOSE)
    assert frozen["total_issues"] == 1
    assert [i["key"] for i in frozen["issues"]] == ["HSDEV-1"]


def test_open_issue_keeps_accruing_only_until_close(sample_cfg):
    """An unfinished issue's status clock stops at the cutoff, not at today."""
    issue = make_issue(
        "HSDEV-5",
        status="In Progress",
        created_day=1,
        transitions=((2, "In Progress"),),
    )
    frozen = parse_issue(issue, sample_cfg, as_of=CLOSE)
    assert round(frozen["status_times"]["In Progress"], 1) == 8.4
    assert round(frozen["status_times"]["Open"], 1) == 1.0

    live = parse_issue(issue, sample_cfg)
    assert live["status_times"]["In Progress"] > frozen["status_times"]["In Progress"]


def test_partial_changelog_is_reported(sample_cfg):
    issues = [
        make_issue(
            "HSDEV-6",
            created_day=1,
            resolved_day=4,
            transitions=((2, "In Progress"), (4, "Done")),
            changelog_total=200,
        ),
        make_issue(
            "HSDEV-7",
            created_day=1,
            resolved_day=4,
            transitions=((2, "In Progress"), (4, "Done")),
            changelog_total=2,
        ),
    ]
    frozen = calculate_metrics(issues, "S", sample_cfg, as_of=CLOSE)
    assert frozen["incomplete_history"] == ["HSDEV-6"]
    # A live run makes no claim about history, so it never warns.
    assert calculate_metrics(issues, "S", sample_cfg)["incomplete_history"] == []


def test_as_of_is_recorded_in_the_payload(sample_cfg, sprint_issues):
    frozen = calculate_metrics(sprint_issues, "S", sample_cfg, as_of=CLOSE)
    assert frozen["as_of"] == CLOSE.isoformat()
    assert calculate_metrics(sprint_issues, "S", sample_cfg)["as_of"] is None


class TestSprintCutoff:
    def test_active_sprint_has_none(self):
        assert (
            sprint_cutoff({"state": "active", "end_date": "2026-07-10T18:00:00Z"}) == ""
        )

    def test_closed_sprint_prefers_the_actual_close(self):
        sprint = {
            "state": "closed",
            "end_date": "2026-07-10T18:00:00.000+0000",
            "complete_date": "2026-07-12T08:30:00.000+0000",
        }
        assert sprint_cutoff(sprint) == "2026-07-12T08:30:00.000+0000"

    def test_closed_sprint_falls_back_to_planned_end(self):
        sprint = {"state": "closed", "end_date": "2026-07-10T18:00:00.000+0000"}
        assert sprint_cutoff(sprint) == "2026-07-10T18:00:00.000+0000"

    def test_missing_sprint_has_none(self):
        assert sprint_cutoff(None) == ""
