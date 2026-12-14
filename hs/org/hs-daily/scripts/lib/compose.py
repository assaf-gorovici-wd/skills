from pathlib import Path

from lib import (
    jira_compute,
    slack_compute,
    standup_text,
)
from lib._constants import (
    CRITICAL_CONFIG_PATH,
    DEFAULT_SLACK_TOP_N,
    DONE_CATEGORY,
    HOURS_DIGITS,
    IN_PROGRESS_CATEGORY,
    SCHEMA_VERSION,
    TODO_CATEGORY,
)
from lib.io import atomic_write, load_json, stable_dumps

OUTPUTS = ("standup.md", "metrics.json")
_STATE_BUCKETS = {
    DONE_CATEGORY: "done",
    IN_PROGRESS_CATEGORY: "in_progress",
    TODO_CATEGORY: "todo",
}


def load_critical_config() -> dict:
    config = load_json(CRITICAL_CONFIG_PATH, {})
    return config if isinstance(config, dict) else {}


def _resolve_config(slack_top_n: int) -> dict:
    cfg = load_critical_config()
    return {**cfg, "top_n": slack_top_n} if slack_top_n else cfg


def _slack_section(
    slack_raw: object, channels: dict, subject: dict, cfg: dict, workspace: str
) -> tuple[list[dict], bool]:
    if slack_raw is None:
        return [], False
    messages = slack_compute.normalize_messages(slack_raw, channels)
    ranked = slack_compute.rank_messages(
        messages, cfg, subject.get("slack_user_id", "")
    )
    for message in ranked:
        if not message["permalink"]:
            message["permalink"] = slack_compute.message_permalink(
                workspace, message["channel_id"], message["ts"]
            )
    return ranked, True


def _subject_view(subject: dict) -> dict:
    return {
        "name": subject.get("name", ""),
        "display_name": subject.get("display_name", ""),
        "email": subject.get("email", ""),
        "team": subject.get("team", ""),
        "slack_user_id": subject.get("slack_user_id", ""),
    }


def _state_counts(worked: list[dict]) -> dict:
    counts = {"done": 0, "in_progress": 0, "todo": 0, "other": 0}
    for item in worked:
        category = (item.get("status") or {}).get("category")
        counts[_STATE_BUCKETS.get(category, "other")] += 1
    return counts


def _totals(
    worked: list[dict],
    today: list[dict],
    blockers: list[dict],
    slack_items: list[dict],
) -> dict:
    return {
        "yesterday_count": len(worked),
        "today_count": len(today),
        "blockers_count": len(blockers),
        "slack_count": len(slack_items),
        "logged_hours": round(sum(w["logged_hours"] for w in worked), HOURS_DIGITS),
        "yesterday_by_state": _state_counts(worked),
    }


def build_brief(
    subject: dict,
    window: dict,
    worked: list[dict],
    today_result: dict,
    slack_items: list[dict],
    *,
    slack_present: bool,
) -> dict:
    today = today_result["today"]
    blockers = today_result["blockers"]
    return {
        "schema_version": SCHEMA_VERSION,
        "subject": _subject_view(subject),
        "window": window,
        "yesterday": worked,
        "today": today,
        "blockers": blockers,
        "slack": slack_items,
        "totals": _totals(worked, today, blockers, slack_items),
        "sources": {"jira": True, "slack": bool(slack_present)},
    }


def _read_inputs(inputs: Path) -> dict:
    return {
        "subject": load_json(inputs / "identity.json", {}),
        "worked_raw": load_json(inputs / "worked_issues.json", []),
        "today_raw": load_json(inputs / "today_issues.json", []),
        "slack_raw": load_json(inputs / "slack_messages.json", None),
        "channels": slack_compute.channel_map(
            load_json(inputs / "slack_channels.json", [])
        ),
    }


def compute_brief(
    inputs_dir: Path,
    out_dir: Path,
    *,
    window: dict,
    slack_top_n: int = DEFAULT_SLACK_TOP_N,
    slack_workspace: str = "",
) -> dict:
    inputs, out = Path(inputs_dir), Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    data = _read_inputs(inputs)
    worked = jira_compute.compute_worked(data["worked_raw"], data["subject"], window)
    today_result = jira_compute.compute_today(data["today_raw"], worked)
    slack_items, slack_present = _slack_section(
        data["slack_raw"],
        data["channels"],
        data["subject"],
        _resolve_config(slack_top_n),
        slack_workspace,
    )
    brief = build_brief(
        data["subject"],
        window,
        worked,
        today_result,
        slack_items,
        slack_present=slack_present,
    )
    atomic_write(out / "metrics.json", stable_dumps(brief) + "\n")
    atomic_write(out / "standup.md", standup_text.render_markdown(brief))
    return brief
