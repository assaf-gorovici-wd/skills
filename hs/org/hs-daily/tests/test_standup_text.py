from _builders import SUBJECT, slack_message, status, today_issue, worked_out
from lib import compose, slack_compute, standup_text, windows

WINDOW = windows.resolve_window("2026-06-30", 1)


def _brief(*, worked=None, today=None, slack=None, slack_present=False) -> dict:
    today_result = {"today": today or [], "blockers": []}
    return compose.build_brief(
        SUBJECT,
        WINDOW,
        worked or [],
        today_result,
        slack or [],
        slack_present=slack_present,
    )


def test_empty_brief_markdown_formatting() -> None:
    md = standup_text.render_markdown(_brief())
    assert md.startswith("# 📅 Daily — Or Hasson · Stream · 2026-06-30\n")
    assert "_Window: yesterday (2026-06-29)_" in md
    assert "_Overview: 0 worked · 0h logged · 0 planned · 0 blockers_" in md
    for heading, placeholder in (
        ("## ✅ Yesterday", "_Nothing logged in Jira for this window._"),
        ("## 📋 Today", "_No open Jira issues assigned to you._"),
        ("## 🚧 Blockers / waiting", "_No blockers flagged._"),
        ("## 💬 Critical Slack", "_No Slack signals (or Slack not fetched)._"),
    ):
        assert heading in md
        assert placeholder in md
    assert md.endswith("\n") and not md.endswith("\n\n")


def test_overview_line_summarizes_worklog_and_state() -> None:
    done = worked_out("HSDEV-1", status("Resolved", "done"))
    wip = worked_out("HSDEV-2", status("In Progress", "indeterminate"))
    md = standup_text.render_markdown(
        _brief(worked=[done, wip], today=[today_issue("HSDEV-3")])
    )
    assert (
        "_Overview: 2 worked · 2h logged · 1 done · 1 in progress · 1 planned · 0 blockers_"
        in md
    )


def test_yesterday_line_includes_hours_and_transition() -> None:
    item = worked_out("HSDEV-1")
    item["logged_hours"] = 1.5
    item["net_transition"] = {"from": "To Do", "to": "In Review"}
    md = standup_text.render_markdown(_brief(worked=[item]))
    assert "[HSDEV-1](" in md
    assert "To Do -> In Review" in md
    assert "(1.5h logged)" in md


def test_today_line_tags_carryover_and_sprint() -> None:
    item = today_issue("HSDEV-2", status=status("In Progress", "indeterminate"))
    item["is_carryover"] = True
    md = standup_text.render_markdown(_brief(today=[item]))
    assert "carryover" in md
    assert "sprint" in md


def test_slack_line_renders_channel_and_reason(critical_config: dict) -> None:
    msg = slack_message("1.0", channel_name="incidents", text="prod outage sev1")
    ranked = slack_compute.rank_messages([msg], critical_config, "U_ME")
    md = standup_text.render_markdown(_brief(slack=ranked, slack_present=True))
    assert "#incidents" in md
    assert "critical channel" in md


def test_slack_text_is_humanized(critical_config: dict) -> None:
    msg = slack_message(
        "1.0",
        channel_name="incidents",
        text="sev1 outage <!here> ping <@U999> see <https://x.co|runbook>",
    )
    ranked = slack_compute.rank_messages([msg], critical_config, "U_ME")
    md = standup_text.render_markdown(_brief(slack=ranked, slack_present=True))
    assert "@here" in md
    assert "<!here>" not in md
    assert "<@U999>" not in md
    assert "runbook" in md


def test_summary_markdown_metachars_are_escaped() -> None:
    item = worked_out("HSDEV-1")
    item["summary"] = "Fix [URGENT] (v2) _now_"
    md = standup_text.render_markdown(_brief(worked=[item]))
    assert r"Fix \[URGENT\] \(v2\) \_now\_" in md


def test_slack_line_links_permalink(critical_config: dict) -> None:
    msg = slack_message(
        "1.0",
        channel_name="incidents",
        text="prod outage sev1",
        permalink="https://slack.example/x",
    )
    ranked = slack_compute.rank_messages([msg], critical_config, "U_ME")
    md = standup_text.render_markdown(_brief(slack=ranked, slack_present=True))
    assert "#incidents" in md
    assert "[open](https://slack.example/x)" in md


def test_slack_line_shows_sender(critical_config: dict) -> None:
    msg = slack_message(
        "1.0", channel_name="incidents", text="prod outage sev1", sender="alice"
    )
    ranked = slack_compute.rank_messages([msg], critical_config, "U_ME")
    md = standup_text.render_markdown(_brief(slack=ranked, slack_present=True))
    assert "#incidents · @alice" in md


def test_slack_message_is_not_truncated() -> None:
    long_text = ("word " * 60).strip()  # ~300 chars, well past the old 140 cap
    line = standup_text._slack_line({"channel_name": "c", "text": long_text})
    assert "…" not in line
    assert line.count("word") == 60


def test_slack_emoji_shortcodes_are_stripped() -> None:
    assert ":smile:" not in standup_text._humanize_slack("hi :smile: there")
    assert "slightly_smiling_face" not in standup_text._humanize_slack(
        "Hey :slightly_smiling_face: team"
    )


def test_slack_text_markdown_is_escaped() -> None:
    line = standup_text._slack_line(
        {"channel_name": "c", "text": "see [x](y) and *bold*"}
    )
    assert r"\[x\]\(y\)" in line
    assert r"\*bold\*" in line


def test_summary_dollar_and_underscore_are_escaped() -> None:
    item = worked_out("HSDEV-1")
    item["summary"] = "Cost $5 for prod_legacy"
    md = standup_text.render_markdown(_brief(worked=[item]))
    assert r"\$5" in md
    assert r"prod\_legacy" in md
