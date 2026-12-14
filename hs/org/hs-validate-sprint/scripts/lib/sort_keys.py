import re

from lib._constants import (
    BUCKETS,
    JIRA_KEY_NUMBER,
    JIRA_KEY_PROJECT,
    SYNTHETIC_ASSIGNEE_USERNAMES,
)

_KEY_RE = re.compile(rf"^({JIRA_KEY_PROJECT})-({JIRA_KEY_NUMBER})$")
_EMPTY_SENTINEL = "~~~~"

_PILL_CLASSES = (
    "cat-done",
    "cat-progress",
    "cat-review",
    "cat-todo",
    "cat-blocked",
    "cat-other",
)
_STATUS_RANKS = {cls: i for i, cls in enumerate(_PILL_CLASSES)}
_BUCKET_RANKS: dict[str, int] = {b: i for i, b in enumerate(BUCKETS)}
_BUCKET_RANKS["no_assignee"] = len(BUCKETS)
_BUCKET_RANKS["no_estimate"] = len(BUCKETS) + 1
_ORPHAN_RANK = _BUCKET_RANKS["orphan"]
_DOUBLE_DEFICIENCY_RANK = len(_BUCKET_RANKS)

_CATEGORY_PILLS = {
    "done": "cat-done",
    "indeterminate": "cat-progress",
    "in progress": "cat-progress",
    "new": "cat-todo",
    "to do": "cat-todo",
}


def status_pill_class(category: str | None, name: str | None = None) -> str:
    name_lower = (name or "").strip().lower()
    if "block" in name_lower:
        return "cat-blocked"
    if "review" in name_lower:
        return "cat-review"
    return _CATEGORY_PILLS.get((category or "").strip().lower(), "cat-other")


def status_sort_rank(category: str | None, name: str | None = None) -> int:
    return _STATUS_RANKS[status_pill_class(category, name)]


def padded_jira_key(key: str | None, width: int = 10) -> str:
    match = _KEY_RE.match((key or "").strip())
    if not match:
        return _EMPTY_SENTINEL
    return f"{match.group(1)}-{int(match.group(2)):0{width}d}"


def primary_bucket(buckets: list[str] | None) -> str:
    return buckets[0] if buckets else "orphan"


def bucket_sort_rank(buckets: list[str] | None) -> int:
    if buckets and len(buckets) > 1:
        return _DOUBLE_DEFICIENCY_RANK
    return _BUCKET_RANKS.get(primary_bucket(buckets), _ORPHAN_RANK)


def assignee_display_name(assignee: dict | None) -> str:
    if not assignee:
        return ""
    return assignee.get("display_name") or assignee.get("name") or ""


def is_unassigned(assignee: dict | None) -> bool:
    if not assignee:
        return True
    return (assignee.get("name") or "") in SYNTHETIC_ASSIGNEE_USERNAMES


def _first_contained_key(contained_in: list[dict] | None) -> str:
    return min((c["key"] for c in contained_in or [] if c.get("key")), default="")


def _ticket_keys(ticket: dict) -> dict[str, str]:
    epic = ticket.get("epic") or {}
    parent = ticket.get("parent_link") or {}
    return {
        "data-sort-ticket": padded_jira_key(ticket.get("key")),
        "data-sort-epic": padded_jira_key(epic.get("key")),
        "data-sort-parent": padded_jira_key(parent.get("key")),
        "data-sort-contained": padded_jira_key(
            _first_contained_key(ticket.get("contained_in"))
        ),
        "data-sort-buckets": str(bucket_sort_rank(ticket.get("buckets"))),
    }


def row_sort_attrs(row: dict) -> dict[str, str]:
    ticket = row.get("ticket") or {}
    status = ticket.get("status") or {}
    return {
        "data-sort-sprint": _sprint_sort_key(row),
        "data-sort-status": str(
            status_sort_rank(status.get("category"), status.get("name"))
        ),
        "data-sort-assignee": _assignee_sort_key(ticket.get("assignee")),
        **_ticket_keys(ticket),
    }


def _sprint_sort_key(row: dict) -> str:
    return (row.get("sprint_start_date") or "") + "|" + (row.get("sprint_id") or "")


def _assignee_sort_key(assignee: dict | None) -> str:
    name = assignee_display_name(assignee).strip().lower()
    return name or _EMPTY_SENTINEL
