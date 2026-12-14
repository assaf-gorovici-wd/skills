from lib._constants import JIRA_BASE_URL

SUBJECT = {
    "name": "or.hasson",
    "key": "or.hasson",
    "display_name": "Or Hasson",
    "email": "or.hasson@workday.com",
    "slack_user_id": "U_ME",
    "team": "Stream",
}


def author(
    name: str = "or.hasson",
    display: str = "Or Hasson",
    email: str = "or.hasson@workday.com",
) -> dict:
    return {"name": name, "key": name, "displayName": display, "emailAddress": email}


def other_author() -> dict:
    return author("jane.doe", "Jane Doe", "jane.doe@workday.com")


def status(
    name: str = "In Progress",
    category: str = "indeterminate",
    color: str = "yellow",
) -> dict:
    return {"name": name, "category": category, "color": color}


def worklog(seconds: int, started: str, who: dict | None = None) -> dict:
    return {"author": who or author(), "started": started, "seconds": seconds}


def status_item(from_status: str, to_status: str) -> dict:
    return {"field": "status", "from_string": from_status, "to_string": to_status}


def history(created: str, items: list[dict], who: dict | None = None) -> dict:
    return {"author": who or author(), "created": created, "items": items}


def _url(key: str) -> str:
    return f"{JIRA_BASE_URL}/browse/{key}"


def _issue_base(key: str, **opts: object) -> dict:
    return {
        "key": key,
        "url": _url(key),
        "summary": opts.get("summary") or f"Summary {key}",
        "issue_type": opts.get("issue_type", "Story"),
        "status": opts.get("status") or status(),
        "assignee": opts.get("assignee") or author(),
        "labels": list(opts.get("labels") or []),
        "updated": opts.get("updated", "2026-06-29T10:00:00.000+0000"),
    }


def worked_issue(key: str, **opts: object) -> dict:
    return {
        **_issue_base(key, **opts),
        "worklog": list(opts.get("worklog") or []),
        "changelog": list(opts.get("changelog") or []),
    }


def today_issue(key: str, **opts: object) -> dict:
    return {
        **_issue_base(key, **opts),
        "in_active_sprint": bool(opts.get("in_active_sprint", True)),
    }


def worked_out(key: str, status_: dict | None = None, is_blocker: bool = False) -> dict:
    return {
        "key": key,
        "url": _url(key),
        "summary": f"Summary {key}",
        "issue_type": "Story",
        "status": status_ or status(),
        "logged_hours": 1.0,
        "transitions": [],
        "net_transition": None,
        "is_blocker": is_blocker,
    }


def slack_message(ts: str, **opts: object) -> dict:
    return {
        "ts": ts,
        "channel_id": opts.get("channel_id", "C1"),
        "channel_name": opts.get("channel_name", "stream-eng"),
        "sender": opts.get("sender", "alice"),
        "text": opts.get("text", "a message"),
        "reply_count": int(opts.get("reply_count", 0)),
        "permalink": opts.get("permalink", ""),
    }
