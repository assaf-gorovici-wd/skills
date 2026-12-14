import re

from lib._constants import (
    BLOCKER_LABEL_TOKENS,
    BLOCKER_STATUS_TOKENS,
    DONE_CATEGORY,
    HOURS_DIGITS,
    IN_PROGRESS_CATEGORY,
    TODO_CATEGORY,
)
from lib.windows import in_window, parse_leading_date

# Match a blocker token at the start of a word (stem match): "Blocked", "On Hold",
# and "Waiting" all match, but a mid-word coincidence like "Stakeholder" (which
# contains "hold") does not.
_BLOCKER_STATUS_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in BLOCKER_STATUS_TOKENS) + r")",
    re.IGNORECASE,
)
_BLOCKER_LABEL_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in BLOCKER_LABEL_TOKENS) + r")",
    re.IGNORECASE,
)

_STATUS_RANK = {
    IN_PROGRESS_CATEGORY: 0,
    TODO_CATEGORY: 1,
    "undefined": 2,
    DONE_CATEGORY: 3,
}


def normalize_subject(raw: dict, slack_user_id: str = "", team: str = "") -> dict:
    name = str(raw.get("name") or raw.get("key") or "")
    return {
        "name": name,
        "key": str(raw.get("key") or name),
        "display_name": str(raw.get("displayName") or name),
        "email": str(raw.get("emailAddress") or "").strip().lower(),
        "slack_user_id": str(slack_user_id or ""),
        "team": str(team or ""),
    }


def _identifiers(data: dict | None, keys: tuple[str, ...]) -> set[str]:
    if not isinstance(data, dict):
        return set()
    return {str(data[k]).strip().lower() for k in keys if data.get(k)}


def _author_matches(author: dict | None, subject: dict) -> bool:
    # Match only on identifiers that are unique per user. Display name is
    # deliberately excluded: two people can share one ("John Smith"), which would
    # cross-attribute worklogs and status transitions.
    author_ids = _identifiers(author, ("name", "key", "emailAddress"))
    subject_ids = _identifiers(subject, ("name", "key", "email"))
    return bool(author_ids & subject_ids)


def _is_done(status: dict | None) -> bool:
    return (status or {}).get("category") == DONE_CATEGORY


def _is_blocker(status: dict | None, labels: list | None) -> bool:
    if _BLOCKER_STATUS_RE.search((status or {}).get("name", "")):
        return True
    return any(_BLOCKER_LABEL_RE.search(str(label)) for label in (labels or []))


def _status_rank(status: dict | None) -> int:
    return _STATUS_RANK.get((status or {}).get("category"), 2)


def _issue_view(issue: dict) -> dict:
    return {
        "key": issue["key"],
        "url": issue.get("url", ""),
        "summary": issue.get("summary", ""),
        "issue_type": issue.get("issue_type", ""),
        "status": issue.get("status", {}),
    }


def _my_worklog_seconds(issue: dict, subject: dict, window: dict) -> int:
    return sum(
        int(w.get("seconds") or 0)
        for w in issue.get("worklog") or []
        if _author_matches(w.get("author"), subject)
        and in_window(w.get("started", ""), window)
    )


def _my_histories(issue: dict, subject: dict, window: dict) -> list[dict]:
    histories = [
        h
        for h in issue.get("changelog") or []
        if _author_matches(h.get("author"), subject)
        and in_window(h.get("created", ""), window)
    ]
    return sorted(histories, key=lambda h: h.get("created", ""))


def _transitions(histories: list[dict]) -> list[dict]:
    out = []
    for history in histories:
        at = parse_leading_date(history.get("created", ""))
        for item in history.get("items") or []:
            if item.get("field") == "status":
                out.append(
                    {
                        "from": item.get("from_string", ""),
                        "to": item.get("to_string", ""),
                        "at": at,
                    }
                )
    return out


def _net_transition(transitions: list[dict]) -> dict | None:
    if not transitions:
        return None
    return {"from": transitions[0]["from"], "to": transitions[-1]["to"]}


def _worked_item(issue: dict, subject: dict, window: dict) -> dict | None:
    seconds = _my_worklog_seconds(issue, subject, window)
    transitions = _transitions(_my_histories(issue, subject, window))
    # "Worked" = I logged time or moved the status in the window. A bare field
    # edit (label/rank/sprint) is grooming, not work, so it does not qualify.
    if seconds <= 0 and not transitions:
        return None
    return {
        **_issue_view(issue),
        "logged_hours": round(seconds / 3600, HOURS_DIGITS),
        "transitions": transitions,
        "net_transition": _net_transition(transitions),
        "is_blocker": _is_blocker(issue.get("status"), issue.get("labels")),
    }


def compute_worked(issues: list[dict], subject: dict, window: dict) -> list[dict]:
    items = [
        item
        for issue in issues
        if (item := _worked_item(issue, subject, window)) is not None
    ]
    return sorted(items, key=lambda i: (-i["logged_hours"], i["key"]))


def _today_shape(
    issue: dict, *, in_active_sprint: bool, is_carryover: bool, is_blocker: bool
) -> dict:
    return {
        **_issue_view(issue),
        "in_active_sprint": in_active_sprint,
        "is_carryover": is_carryover,
        "is_blocker": is_blocker,
    }


def _today_item(issue: dict, worked_keys: set[str]) -> dict:
    return _today_shape(
        issue,
        in_active_sprint=bool(issue.get("in_active_sprint")),
        is_carryover=issue["key"] in worked_keys,
        is_blocker=_is_blocker(issue.get("status"), issue.get("labels")),
    )


def _carryover_item(item: dict) -> dict:
    return _today_shape(
        item,
        in_active_sprint=False,
        is_carryover=True,
        is_blocker=bool(item.get("is_blocker")),
    )


def _carryover_from_worked(worked: list[dict], present: set[str]) -> list[dict]:
    out = []
    for item in worked:
        if item["key"] in present or _is_done(item.get("status")):
            continue
        out.append(_carryover_item(item))
    return out


def _dedupe_keep_first(items: list[dict]) -> list[dict]:
    by_key: dict[str, dict] = {}
    for item in items:
        by_key.setdefault(item["key"], item)
    return list(by_key.values())


def _sort_key(item: dict) -> tuple[int, int, str]:
    return (_status_rank(item["status"]), 0 if item["is_carryover"] else 1, item["key"])


def _blocker_item(item: dict) -> dict:
    return {
        "key": item["key"],
        "url": item["url"],
        "summary": item["summary"],
        "status": item["status"],
        "reason": item["status"].get("name", ""),
    }


def _blockers(today: list[dict]) -> list[dict]:
    blockers = [_blocker_item(item) for item in today if item["is_blocker"]]
    return sorted(blockers, key=lambda b: b["key"])


def compute_today(today_issues: list[dict], worked: list[dict]) -> dict:
    worked_keys = {item["key"] for item in worked}
    items = [
        _today_item(issue, worked_keys)
        for issue in today_issues
        if not _is_done(issue.get("status"))
    ]
    present = {item["key"] for item in items}
    today = sorted(
        _dedupe_keep_first(items + _carryover_from_worked(worked, present)),
        key=_sort_key,
    )
    return {"today": today, "blockers": _blockers(today)}
