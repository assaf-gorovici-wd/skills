"""Metric math against the fixture sprint in conftest."""

from __future__ import annotations

import pytest
from conftest import make_issue
from lib.metrics import calculate_metrics, calculate_status_times, parse_jira_datetime
from lib.team_config import build_config


@pytest.fixture
def report(sprint_issues, sample_cfg):
    return calculate_metrics(sprint_issues, "Acme/26/Jul/2", sample_cfg)


def test_empty_sprint_returns_none(sample_cfg):
    assert calculate_metrics([], "Acme/26/Jul/2", sample_cfg) is None


def test_parse_jira_datetime_handles_millis_and_offset():
    parsed = parse_jira_datetime("2026-07-04T09:30:15.123+0300")
    assert (parsed.year, parsed.month, parsed.day) == (2026, 7, 4)
    assert (parsed.hour, parsed.minute, parsed.second) == (9, 30, 15)
    assert parse_jira_datetime("") is None
    assert parse_jira_datetime("not-a-date") is None


def test_breakdown_meter_averages_estimates(report):
    breakdown = report["metrics"]["breakdown_meter"]
    # 8 + 4 + 24 + 0 + 8 + 8 = 52h over 6 issues
    assert breakdown["value"] == 8.7
    assert breakdown["committed"] == 6
    assert breakdown["status"] == "green"


def test_cycle_and_lead_time_medians_skip_placeholders(report):
    cycle = report["metrics"]["cycle_time"]
    # cycle times 1.0, 2.0, 3.0 -- the 13-day placeholder is excluded
    assert cycle["qualifying"] == 3
    assert cycle["value"] == 2.0
    assert cycle["status"] == "green"
    # lead times 1.0, 3.0, 5.0
    assert report["metrics"]["lead_time"]["value"] == 3.0


def test_cycle_time_split_by_issue_type(report):
    by_type = report["metrics"]["cycle_time"]["by_type"]
    assert by_type["bugs"] == {"median": 1.0, "average": 1.0, "count": 1}
    assert by_type["tasks"] == {"median": 3.0, "average": 2.5, "count": 2}


def test_velocity_counts_only_done_estimates(report):
    velocity = report["metrics"]["velocity"]
    assert velocity["committed"] == 52.0
    assert velocity["completed"] == 20.0
    assert velocity["not_completed"] == 32.0
    assert velocity["value"] == 38.5
    assert velocity["status"] == "red"


def test_sprint_goal_matches_both_label_spellings(report):
    goal = report["metrics"]["sprint_goal"]
    assert goal["total"] == 2
    assert goal["done"] == 1
    assert goal["value"] == 50
    assert goal["status"] == "red"


def test_placeholder_and_goal_flags_land_on_issues(report):
    by_key = {issue["key"]: issue for issue in report["issues"]}
    assert by_key["HSDEV-4"]["is_placeholder"] is True
    assert by_key["HSDEV-5"]["is_goal"] is True
    assert by_key["HSDEV-6"]["is_goal"] is True
    assert by_key["HSDEV-1"]["is_goal"] is False
    assert by_key["HSDEV-2"]["assignee"] == "Unassigned"


def test_status_times_split_across_tracked_statuses(sample_cfg):
    issue = make_issue(
        "HSDEV-9",
        created_day=1,
        resolved_day=6,
        transitions=((2, "In Progress"), (4, "In Review"), (5, "QA"), (6, "Done")),
    )
    result = calculate_status_times(
        issue["changelog"],
        issue["fields"]["created"],
        issue["fields"]["resolutiondate"],
        sample_cfg,
    )
    times = result["times"]
    assert times["Open"] == pytest.approx(1.0)
    assert times["In Progress"] == pytest.approx(2.0)
    assert times["In Review"] == pytest.approx(1.0)
    assert times["QA"] == pytest.approx(1.0)
    assert result["cycle_start"].day == 2


def test_targets_drive_the_green_red_verdicts(sprint_issues, sample_teams_doc):
    strict = build_config(
        sample_teams_doc,
        "acme",
        {"targets": {"breakdown_hours": 4, "cycle_time_days": 1}},
    )
    report = calculate_metrics(sprint_issues, "sprint", strict)
    assert report["metrics"]["breakdown_meter"]["status"] == "red"
    assert report["metrics"]["cycle_time"]["status"] == "red"

    lenient = build_config(
        sample_teams_doc, "acme", {"targets": {"velocity_pct": [10, 100]}}
    )
    report = calculate_metrics(sprint_issues, "sprint", lenient)
    assert report["metrics"]["velocity"]["status"] == "green"


def test_custom_labels_and_types_change_what_counts(sprint_issues, sample_teams_doc):
    cfg = build_config(
        sample_teams_doc,
        "acme",
        {
            "placeholder_labels": ["carryover"],
            "goal_labels": ["sprint-goal"],
            "goal_label_all_tokens": [],
            "bug_types": ["Defect"],
        },
    )
    report = calculate_metrics(sprint_issues, "sprint", cfg)
    # nothing is a placeholder now, so the 13-day issue joins the medians
    assert report["metrics"]["cycle_time"]["qualifying"] == 4
    # only the exact 'sprint-goal' spelling counts
    assert report["metrics"]["sprint_goal"]["total"] == 1
    assert report["metrics"]["cycle_time"]["by_type"]["bugs"]["count"] == 0
