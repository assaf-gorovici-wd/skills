import re
from datetime import date, timedelta

from lib._constants import (
    DEFAULT_LOOKBACK_DAYS,
    MAX_LOOKBACK_DAYS,
    WEEKEND_ROLLBACK_DAYS,
)

_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
# HiredScore's work week is Sunday–Thursday (Israel); the weekend is Fri–Sat, so
# the first working day is Sunday. On Sunday "yesterday" would be Saturday (a
# weekend day), so the window rolls back over Fri–Sat to Thursday, the last
# working day. weekday(): Mon=0 … Fri=4, Sat=5, Sun=6.
_SUNDAY = 6


def resolve_snapshot_date(token: str, today: date) -> str:
    value = (token or "today").strip().lower()
    if value == "today":
        return today.isoformat()
    if value == "yesterday":
        return (today - timedelta(days=1)).isoformat()
    try:
        return date.fromisoformat(token.strip()).isoformat()
    except ValueError as exc:
        raise ValueError(
            f"--snapshot-date must be today, yesterday, or YYYY-MM-DD (got {token!r})"
        ) from exc


def _effective_lookback(snap: date, lookback_days: int) -> tuple[int, bool]:
    requested = max(1, min(MAX_LOOKBACK_DAYS, lookback_days))
    if snap.weekday() == _SUNDAY and requested <= DEFAULT_LOOKBACK_DAYS:
        return WEEKEND_ROLLBACK_DAYS, True
    return requested, False


def _label(start: date, end: date, days: int, weekend: bool) -> str:
    if weekend:
        return f"weekend ({start.isoformat()} to {end.isoformat()})"
    if days <= 1:
        return f"yesterday ({end.isoformat()})"
    return f"last {days} days ({start.isoformat()} to {end.isoformat()})"


def resolve_window(snapshot_date: str, lookback_days: int) -> dict:
    snap = date.fromisoformat(snapshot_date)
    days, weekend = _effective_lookback(snap, lookback_days)
    start = snap - timedelta(days=days)
    end = snap - timedelta(days=1)
    return {
        "snapshot_date": snap.isoformat(),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "lookback_days": days,
        "is_weekend_rollback": weekend,
        "label": _label(start, end, days, weekend),
    }


def parse_leading_date(timestamp: str) -> str:
    # Bucket by the calendar day in the timestamp's own offset. Jira Server returns
    # worklog `started` / changelog `created` in the requesting user's timezone —
    # the same basis its worklogDate/DURING JQL uses — so the leading date agrees
    # with what the fetch selected without needing to know the server timezone.
    match = _ISO_DATE_RE.match(timestamp or "")
    return match.group(1) if match else ""


def in_window(timestamp: str, window: dict) -> bool:
    day = parse_leading_date(timestamp)
    if not day:
        return False
    return window["start_date"] <= day <= window["end_date"]
