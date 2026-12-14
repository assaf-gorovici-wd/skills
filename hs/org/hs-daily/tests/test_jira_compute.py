from datetime import date

import pytest
from _builders import (
    SUBJECT,
    history,
    other_author,
    status,
    status_item,
    today_issue,
    worked_issue,
    worked_out,
    worklog,
)
from lib import jira_compute, windows

WINDOW = windows.resolve_window("2026-06-30", 1)
IN = "2026-06-29T10:00:00.000+0000"
OUT = "2026-06-25T10:00:00.000+0000"
DONE = status("Done", "done", "green")
TODO = status("To Do", "new", "blue-gray")
PROG = status("In Progress", "indeterminate", "yellow")
BLOCKED = status("Blocked", "indeterminate", "yellow")


def test_window_weekday_single_day() -> None:
    win = windows.resolve_window("2026-06-30", 1)
    assert win["start_date"] == "2026-06-29"
    assert win["end_date"] == "2026-06-29"
    assert win["label"] == "yesterday (2026-06-29)"


def test_window_sunday_rolls_back_over_weekend() -> None:
    # Israeli work week is Sun–Thu; Sunday rolls back over the Fri–Sat weekend to
    # the previous working day (Thursday).
    win = windows.resolve_window("2026-06-28", 1)
    assert win["start_date"] == "2026-06-25"  # Thursday
    assert win["end_date"] == "2026-06-27"  # Saturday
    assert win["is_weekend_rollback"] is True
    assert win["label"] == "weekend (2026-06-25 to 2026-06-27)"


def test_window_monday_is_normal_working_day() -> None:
    # Monday is mid-week in Israel; yesterday (Sunday) is a working day — no rollback.
    win = windows.resolve_window("2026-06-29", 1)
    assert win["start_date"] == win["end_date"] == "2026-06-28"
    assert win["is_weekend_rollback"] is False


def test_resolve_snapshot_tokens_and_validation() -> None:
    assert windows.resolve_snapshot_date("today", date(2026, 6, 30)) == "2026-06-30"
    assert windows.resolve_snapshot_date("yesterday", date(2026, 6, 30)) == "2026-06-29"
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        windows.resolve_snapshot_date("not-a-date", date(2026, 6, 30))


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        ("2026-06-26T10:00:00.000+0000", True),  # Friday, inside the rollback window
        ("2026-06-24T10:00:00.000+0000", False),  # Wednesday, before the window start
        ("", False),
    ],
)
def test_in_window(timestamp: str, expected: bool) -> None:
    # Sunday snapshot → rollback window [Thu 2026-06-25, Sat 2026-06-27].
    assert (
        windows.in_window(timestamp, windows.resolve_window("2026-06-28", 1))
        is expected
    )


def test_worklog_in_window_counts_hours() -> None:
    out = jira_compute.compute_worked(
        [worked_issue("HSDEV-1", worklog=[worklog(5400, IN)])], SUBJECT, WINDOW
    )
    assert out[0]["logged_hours"] == 1.5


def test_my_status_transition_is_worked_without_worklog() -> None:
    changelog = [history(IN, [status_item("To Do", "In Review")])]
    out = jira_compute.compute_worked(
        [worked_issue("HSDEV-2", changelog=changelog)], SUBJECT, WINDOW
    )
    assert out[0]["logged_hours"] == 0.0
    assert out[0]["net_transition"] == {"from": "To Do", "to": "In Review"}


def test_assignee_touched_only_by_others_is_excluded() -> None:
    changelog = [history(IN, [status_item("To Do", "Done")], who=other_author())]
    assert (
        jira_compute.compute_worked(
            [worked_issue("HSDEV-3", changelog=changelog)], SUBJECT, WINDOW
        )
        == []
    )


def test_other_or_out_of_window_work_is_excluded() -> None:
    issues = [
        worked_issue("HSDEV-4", worklog=[worklog(3600, OUT)]),
        worked_issue("HSDEV-5", worklog=[worklog(3600, IN, who=other_author())]),
    ]
    assert jira_compute.compute_worked(issues, SUBJECT, WINDOW) == []


def test_net_transition_collapses_multiple_hops() -> None:
    changelog = [
        history("2026-06-29T09:00:00.000+0000", [status_item("To Do", "In Progress")]),
        history(
            "2026-06-29T15:00:00.000+0000", [status_item("In Progress", "In Review")]
        ),
    ]
    out = jira_compute.compute_worked(
        [worked_issue("HSDEV-6", changelog=changelog)], SUBJECT, WINDOW
    )
    assert out[0]["net_transition"] == {"from": "To Do", "to": "In Review"}
    assert len(out[0]["transitions"]) == 2


def test_worked_sorted_by_hours_then_key() -> None:
    issues = [
        worked_issue("HSDEV-9", worklog=[worklog(1800, IN)]),
        worked_issue("HSDEV-7", worklog=[worklog(7200, IN)]),
        worked_issue("HSDEV-8", changelog=[history(IN, [status_item("A", "B")])]),
    ]
    assert [i["key"] for i in jira_compute.compute_worked(issues, SUBJECT, WINDOW)] == [
        "HSDEV-7",
        "HSDEV-9",
        "HSDEV-8",
    ]


def test_today_excludes_done_and_adds_carryover() -> None:
    out = jira_compute.compute_today(
        [today_issue("HSDEV-1", status=DONE)], [worked_out("HSDEV-2", status_=PROG)]
    )
    assert [i["key"] for i in out["today"]] == ["HSDEV-2"]
    assert out["today"][0]["is_carryover"] is True


def test_today_dedupes_and_sorts_carryover_first() -> None:
    today = [today_issue("HSDEV-8", status=PROG), today_issue("HSDEV-9", status=PROG)]
    worked = [worked_out("HSDEV-9", status_=PROG)]
    assert [i["key"] for i in jira_compute.compute_today(today, worked)["today"]] == [
        "HSDEV-9",
        "HSDEV-8",
    ]


def test_today_sorts_in_progress_before_todo() -> None:
    today = [today_issue("HSDEV-7", status=TODO), today_issue("HSDEV-6", status=PROG)]
    assert [i["key"] for i in jira_compute.compute_today(today, [])["today"]] == [
        "HSDEV-6",
        "HSDEV-7",
    ]


def test_blockers_collected_from_status_and_labels() -> None:
    today = [
        today_issue("HSDEV-10", status=BLOCKED),
        today_issue("HSDEV-12", status=PROG, labels=["blocked"]),
    ]
    assert [b["key"] for b in jira_compute.compute_today(today, [])["blockers"]] == [
        "HSDEV-10",
        "HSDEV-12",
    ]


def test_blocker_matches_whole_word_not_substring() -> None:
    # "Stakeholder" contains "hold" but must not count as a blocker; "On Hold" must.
    today = [
        today_issue("HSDEV-20", status=status("Stakeholder Review")),
        today_issue("HSDEV-21", status=status("On Hold")),
    ]
    assert [b["key"] for b in jira_compute.compute_today(today, [])["blockers"]] == [
        "HSDEV-21"
    ]


def test_field_edit_without_work_is_excluded() -> None:
    # Assignee groomed a non-status field (no worklog, no status change) -> not worked.
    changelog = [
        history(IN, [{"field": "labels", "from_string": "", "to_string": "x"}])
    ]
    assert (
        jira_compute.compute_worked(
            [worked_issue("HSDEV-30", changelog=changelog)], SUBJECT, WINDOW
        )
        == []
    )
