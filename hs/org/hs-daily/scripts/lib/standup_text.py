import re

_WS_RE = re.compile(r"\s+")
_MD_SPECIAL_RE = re.compile(r"([\\`*_\[\]()<>~|$])")
_SLACK_LINK_RE = re.compile(r"<(https?://[^>|]+)\|([^>]+)>")
_SLACK_BARE_LINK_RE = re.compile(r"<(https?://[^>]+)>")
_SLACK_USER_RE = re.compile(r"<@[A-Z0-9]+(?:\|[^>]+)?>")
_SLACK_EMOJI_RE = re.compile(r":[a-z][a-z0-9_'+-]+:")
_EMPTY = {
    "yesterday": "_Nothing logged in Jira for this window._",
    "today": "_No open Jira issues assigned to you._",
    "blockers": "_No blockers flagged._",
    "slack": "_No Slack signals (or Slack not fetched)._",
}


_STATE_LABELS = (("done", "done"), ("in_progress", "in progress"), ("todo", "to do"))
_REASON_LABELS = {
    "critical-channel": "critical channel",
    "broadcast": "@here/@channel",
    "mention": "mentions you",
}


def _hours(value: float) -> str:
    return f"{value:g}h"


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _overview(brief: dict) -> str:
    totals = brief["totals"]
    state = totals.get("yesterday_by_state", {})
    parts = [
        f"{totals['yesterday_count']} worked",
        f"{_hours(totals['logged_hours'])} logged",
    ]
    parts += [f"{state[key]} {label}" for key, label in _STATE_LABELS if state.get(key)]
    parts += [
        f"{totals['today_count']} planned",
        _plural(totals["blockers_count"], "blocker"),
    ]
    return f"_Overview: {' · '.join(parts)}_"


def _clean(text: str) -> str:
    # Collapse whitespace to a single line; show the whole message (no clipping).
    return _WS_RE.sub(" ", str(text or "")).strip()


def _escape_md(text: str) -> str:
    return _MD_SPECIAL_RE.sub(r"\\\1", text)


def _ref(item: dict) -> str:
    summary = _escape_md(_clean(item.get("summary", "")))
    return f"[{item['key']}]({item['url']}) {summary}"


def _yesterday_line(item: dict) -> str:
    net = item.get("net_transition")
    detail = (
        f"{net['from']} -> {net['to']}"
        if net
        else item.get("status", {}).get("name", "")
    )
    parts = [f"- {_ref(item)}" + (f" — {detail}" if detail else "")]
    if item.get("logged_hours", 0) > 0:
        parts.append(f"({_hours(item['logged_hours'])} logged)")
    if item.get("is_blocker"):
        parts.append("[blocked]")
    return " ".join(parts)


def _today_line(item: dict) -> str:
    tags = []
    if item.get("is_carryover"):
        tags.append("carryover")
    if item.get("in_active_sprint"):
        tags.append("sprint")
    suffix = (" · " + " · ".join(tags)) if tags else ""
    return f"- {_ref(item)} — {item.get('status', {}).get('name', '')}{suffix}"


def _blocker_line(item: dict) -> str:
    reason = item.get("reason", "")
    return f"- {_ref(item)}" + (f" — {reason}" if reason else "")


def _slack_reason(msg: dict) -> str:
    friendly = []
    for reason in msg.get("reasons", []):
        if reason in _REASON_LABELS:
            friendly.append(_REASON_LABELS[reason])
        elif reason.startswith("keywords:"):
            friendly.append("keywords")
        elif reason.startswith("thread:"):
            friendly.append(reason.split(":", 1)[1] + " replies")
    return ", ".join(friendly)


def _humanize_slack(text: str) -> str:
    out = str(text or "").replace("<!here>", "@here").replace("<!channel>", "@channel")
    out = _SLACK_LINK_RE.sub(r"\2", out)
    out = _SLACK_BARE_LINK_RE.sub(r"\1", out)
    out = _SLACK_USER_RE.sub("@user", out)
    return _SLACK_EMOJI_RE.sub("", out)


def _slack_line(msg: dict) -> str:
    name = msg.get("channel_name", "")
    channel = f"#{name}" if name else msg.get("channel_id", "")
    if sender := msg.get("sender", ""):
        channel += f" · @{_escape_md(sender)}"
    text = _escape_md(_clean(_humanize_slack(msg.get("text", ""))))
    parts = [f'- {channel} — "{text}"']
    if reason := _slack_reason(msg):
        parts.append(f"({reason})")
    if permalink := msg.get("permalink", ""):
        parts.append(f"[open]({permalink})")
    return " ".join(parts)


def _section(title: str, key: str, lines: list[str]) -> list[str]:
    body = lines if lines else [_EMPTY[key]]
    return [f"## {title}", "", *body, ""]


def _header(subject: dict, window: dict) -> list[str]:
    bits = [subject.get("display_name") or subject.get("name") or "Unknown"]
    if subject.get("team"):
        bits.append(subject["team"])
    bits.append(window["snapshot_date"])
    return [f"# 📅 Daily — {' · '.join(bits)}", "", f"_Window: {window['label']}_", ""]


def render_markdown(brief: dict) -> str:
    lines = _header(brief["subject"], brief["window"])
    lines += [_overview(brief), ""]
    lines += _section(
        "✅ Yesterday", "yesterday", [_yesterday_line(i) for i in brief["yesterday"]]
    )
    lines += _section("📋 Today", "today", [_today_line(i) for i in brief["today"]])
    lines += _section(
        "🚧 Blockers / waiting",
        "blockers",
        [_blocker_line(i) for i in brief["blockers"]],
    )
    lines += _section(
        "💬 Critical Slack", "slack", [_slack_line(i) for i in brief["slack"]]
    )
    return "\n".join(lines).rstrip("\n") + "\n"
