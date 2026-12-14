"""The rendered report reflects config rather than hardcoded team values."""

from __future__ import annotations

from conftest import make_issue
from lib.html_report import generate_assignee_color, generate_html
from lib.metrics import calculate_metrics
from lib.team_config import build_config

SPRINT = "Acme/26/Jul/2"


def _render(issues, cfg, previous=None):
    metrics = calculate_metrics(issues, SPRINT, cfg)
    previous_metrics = (
        calculate_metrics(issues, "Acme/26/Jul/1", previous) if previous else None
    )
    return generate_html(metrics, cfg, previous_metrics)


def test_report_is_a_single_self_contained_file(sprint_issues, sample_cfg):
    html = _render(sprint_issues, sample_cfg)
    assert html.startswith("<!DOCTYPE html>")
    assert html.rstrip().endswith("</html>")
    assert "cdn.tailwindcss.com" in html
    for table_id in ("cycleTimeTable", "incompleteTable", "goalTable", "issuesTable"):
        assert f'id="{table_id}"' in html


def test_header_and_targets_come_from_config(sprint_issues, sample_cfg):
    html = _render(sprint_issues, sample_cfg)
    assert "Acme Squad" in html
    assert f"Sprint: {SPRINT}" in html
    assert "Target: &lt;20h" in html
    assert "Target: &lt;4d" in html
    assert "Target: 80-100%" in html
    assert "Target: 90%" in html


def test_another_team_gets_its_own_name_and_targets(sprint_issues, sample_teams_doc):
    cfg = build_config(
        sample_teams_doc,
        None,
        {
            "display_name": "HS - Platform - Stream",
            "targets": {"breakdown_hours": 24, "cycle_time_days": 5},
        },
        fallback_key="stream",
    )
    html = _render(sprint_issues, cfg)
    assert "HS - Platform - Stream" in html
    assert "Acme Squad" not in html
    assert "Target: &lt;24h" in html
    assert "Target: &lt;5d" in html


def test_cycle_time_columns_follow_tracked_statuses(sprint_issues, sample_teams_doc):
    cfg = build_config(
        sample_teams_doc, "acme", {"tracked_statuses": ["Backlog", "Doing", "Verify"]}
    )
    html = _render(sprint_issues, cfg)
    for index, label in enumerate(("Backlog", "Doing", "Verify")):
        assert f"sortTableById('cycleTimeTable', {4 + index})\">\n" in html
        assert label in html
    # cycle time and lead time shift to sit after the three status columns
    assert "sortTableById('cycleTimeTable', 7)" in html
    assert "sortTableById('cycleTimeTable', 8)" in html
    assert "sortTableById('cycleTimeTable', 9)" not in html
    assert "In Review" not in html


def test_jira_links_use_the_configured_base_url(sprint_issues, sample_teams_doc):
    cfg = build_config(sample_teams_doc, "acme", {"jira_base_url": "https://jira.test"})
    html = _render(sprint_issues, cfg)
    assert 'href="https://jira.test/browse/HSDEV-1"' in html
    assert "const JIRA_BROWSE_BASE = 'https://jira.test/browse'" in html
    assert "jira2.workday.com" not in html


def test_goal_and_placeholder_badges_render(sprint_issues, sample_cfg):
    html = _render(sprint_issues, sample_cfg)
    assert "🎯 Goal" in html
    assert "📌 Placeholder" in html


def test_previous_sprint_comparison_is_rendered(
    sprint_issues, sample_cfg, sample_teams_doc
):
    previous = build_config(
        sample_teams_doc, "acme", {"targets": {"breakdown_hours": 16}}
    )
    html = _render(sprint_issues, sample_cfg, previous=previous)
    assert "Compared against: Acme/26/Jul/1" in html
    assert "Previous: 8.7h" in html


def test_summaries_are_html_escaped(sample_cfg):
    issue = make_issue("HSDEV-7", created_day=1, resolved_day=2, estimate_hours=2)
    issue["fields"]["summary"] = "<script>alert('xss')</script> & more"
    html = _render([issue], sample_cfg)
    assert "<script>alert" not in html
    assert "&lt;script&gt;alert" in html


def test_assignee_colors_are_stable_and_distinct():
    assert generate_assignee_color("Ada Lovelace") == generate_assignee_color(
        "Ada Lovelace"
    )
    assert generate_assignee_color("Unassigned") == (
        "bg-gray-100 text-gray-600 border-gray-300"
    )
    assert generate_assignee_color("Ada Lovelace") != generate_assignee_color(
        "Unassigned"
    )
