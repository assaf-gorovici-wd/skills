"""Sprint metric computation.

Four headline metrics, each with a green/red verdict against a configurable
target:

* breakdown meter -- average original estimate per committed ticket
* cycle time      -- median days from the first cycle-start status to done
* velocity        -- completed estimate as a percentage of committed estimate
* sprint goal     -- share of goal-labelled issues that are done

Issues carrying a placeholder label are excluded from cycle and lead time, since
placeholders are opened at sprint start and closed at the end, which would swamp
the medians.

Passing ``as_of`` rebuilds every issue as it stood at that instant -- status,
resolution, original estimate, logged time and labels -- by replaying the Jira
changelog backwards. A closed sprint is reported as of its close date, so work
that landed afterwards is not credited to it and the previous-sprint comparison
stays honest.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, NamedTuple

from lib.team_config import TeamConfig

_SECONDS_PER_DAY = 86400
_SECONDS_PER_HOUR = 3600


class Change(NamedTuple):
    """One field change from a Jira changelog history entry."""

    timestamp: datetime
    field: str
    from_raw: str | None
    from_string: str | None
    to_string: str | None


def parse_jira_datetime(value: str | None) -> datetime | None:
    """Parse Jira's ``2026-07-01T10:00:00.000+0300`` down to second precision."""
    if not value:
        return None
    try:
        return datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _median(values: list[float]) -> float:
    """Upper median, matching the original report's ``sorted[len // 2]``."""
    if not values:
        return 0.0
    return sorted(values)[len(values) // 2]


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def parse_changes(changelog: dict[str, Any] | None) -> list[Change]:
    changes: list[Change] = []
    for history in (changelog or {}).get("histories") or ():
        stamp = parse_jira_datetime(history.get("created"))
        if not stamp:
            continue
        for item in history.get("items") or ():
            changes.append(
                Change(
                    timestamp=stamp,
                    field=item.get("field") or "",
                    from_raw=item.get("from"),
                    from_string=item.get("fromString"),
                    to_string=item.get("toString"),
                )
            )
    changes.sort(key=lambda change: change.timestamp)
    return changes


def changelog_is_truncated(changelog: dict[str, Any] | None) -> bool:
    """Jira caps an expanded changelog, which would break an as-of rebuild."""
    if not changelog:
        return False
    total = changelog.get("total")
    if total is None:
        return False
    return int(total) > len(changelog.get("histories") or ())


def _first_change_after(
    changes: list[Change], field: str, as_of: datetime
) -> Change | None:
    for change in changes:
        if change.field == field and change.timestamp > as_of:
            return change
    return None


def _status_as_of(changes: list[Change], as_of: datetime | None, current: str) -> str:
    """The status before the first status change that happened after ``as_of``."""
    if as_of is None:
        return current
    change = _first_change_after(changes, "status", as_of)
    if change is None:
        return current
    return change.from_string or current


def _seconds_as_of(
    changes: list[Change], field: str, as_of: datetime | None, current: float
) -> float:
    if as_of is None:
        return current
    change = _first_change_after(changes, field, as_of)
    if change is None:
        return current
    raw = change.from_raw if change.from_raw is not None else change.from_string
    try:
        return float(raw or 0)
    except (TypeError, ValueError):
        return 0.0


def _labels_as_of(
    changes: list[Change], as_of: datetime | None, current: list[str]
) -> list[str]:
    if as_of is None:
        return current
    change = _first_change_after(changes, "labels", as_of)
    if change is None:
        return current
    return (change.from_string or "").split()


def _resolution_as_of(
    status_changes: list[Change],
    current_resolved: str | None,
    cfg: TeamConfig,
    as_of: datetime | None,
) -> str | None:
    """When the issue last entered a done status at or before ``as_of``."""
    if as_of is None:
        return current_resolved
    done_since: datetime | None = None
    seen = False
    for change in status_changes:
        if change.timestamp > as_of:
            break
        seen = True
        done_since = change.timestamp if cfg.is_done(change.to_string or "") else None
    if done_since:
        return done_since.isoformat()
    if not seen:
        # No history to replay: trust the field if it predates the cutoff.
        resolved = parse_jira_datetime(current_resolved)
        if resolved and resolved <= as_of:
            return current_resolved
    return None


def _status_times(
    status_changes: list[Change],
    created_date: str | None,
    resolved_date: str | None,
    cfg: TeamConfig,
    as_of: datetime | None,
) -> dict[str, Any]:
    status_times = {status: 0.0 for status in cfg.tracked_statuses}
    cycle_start: datetime | None = None

    creation_time = parse_jira_datetime(created_date)
    if not creation_time:
        return {"times": status_times, "cycle_start": None}

    current_status = cfg.initial_status
    last_timestamp = creation_time

    for change in status_changes:
        if as_of and change.timestamp > as_of:
            break
        duration_days = (
            change.timestamp - last_timestamp
        ).total_seconds() / _SECONDS_PER_DAY
        if current_status in status_times:
            status_times[current_status] += duration_days
        current_status = change.to_string or current_status
        last_timestamp = change.timestamp
        if current_status in cfg.cycle_start_statuses and cycle_start is None:
            cycle_start = change.timestamp

    end_time = parse_jira_datetime(resolved_date) or as_of or datetime.now()
    if current_status in status_times:
        duration_days = (end_time - last_timestamp).total_seconds() / _SECONDS_PER_DAY
        status_times[current_status] += max(0.0, duration_days)

    return {"times": status_times, "cycle_start": cycle_start}


def calculate_status_times(
    changelog: dict[str, Any] | None,
    created_date: str | None,
    resolved_date: str | None,
    cfg: TeamConfig,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    """Days spent in each tracked status, plus when the cycle clock started."""
    changes = [c for c in parse_changes(changelog) if c.field == "status"]
    return _status_times(changes, created_date, resolved_date, cfg, as_of)


def _assignee_name(fields: dict[str, Any]) -> str:
    assignee = fields.get("assignee")
    if not assignee:
        return "Unassigned"
    return assignee.get("displayName") or assignee.get("name") or "Unassigned"


def parse_issue(
    raw: dict[str, Any], cfg: TeamConfig, as_of: datetime | None = None
) -> dict[str, Any]:
    fields = raw.get("fields") or {}
    changes = parse_changes(raw.get("changelog"))
    status_changes = [change for change in changes if change.field == "status"]

    status = _status_as_of(
        changes, as_of, (fields.get("status") or {}).get("name") or ""
    )
    created_date = fields.get("created")
    resolved_date = _resolution_as_of(
        status_changes, fields.get("resolutiondate"), cfg, as_of
    )
    status_data = _status_times(status_changes, created_date, resolved_date, cfg, as_of)

    cycle_time_days: float | None = None
    lead_time_days: float | None = None
    created = parse_jira_datetime(created_date)
    resolved = parse_jira_datetime(resolved_date)
    if created and resolved:
        lead_time_days = (resolved - created).total_seconds() / _SECONDS_PER_DAY
        if status_data["cycle_start"]:
            cycle_time_days = (
                resolved - status_data["cycle_start"]
            ).total_seconds() / _SECONDS_PER_DAY

    labels = _labels_as_of(changes, as_of, list(fields.get("labels") or ()))
    estimate_seconds = _seconds_as_of(
        changes, "timeoriginalestimate", as_of, fields.get("timeoriginalestimate") or 0
    )
    spent_seconds = _seconds_as_of(
        changes, "timespent", as_of, fields.get("timespent") or 0
    )
    return {
        "key": raw.get("key", ""),
        "summary": fields.get("summary") or "",
        "status": status,
        "type": (fields.get("issuetype") or {}).get("name") or "Task",
        "original_estimate": estimate_seconds / _SECONDS_PER_HOUR,
        "created": created_date,
        "resolved": resolved_date,
        "labels": labels,
        "status_times": status_data["times"],
        "cycle_time": cycle_time_days,
        "lead_time": lead_time_days,
        "assignee": _assignee_name(fields),
        "time_spent": spent_seconds / _SECONDS_PER_HOUR,
        "is_placeholder": cfg.is_placeholder(labels),
        "is_goal": cfg.is_goal(labels),
        "is_done": cfg.is_done(status),
    }


def _cycle_times_for_types(
    issues: list[dict[str, Any]], types: tuple[str, ...]
) -> list[float]:
    return [
        issue["cycle_time"]
        for issue in issues
        if issue["cycle_time"] is not None
        and issue["type"] in types
        and not issue["is_placeholder"]
    ]


def _by_type_block(issues: list[dict[str, Any]], types: tuple[str, ...]) -> dict:
    values = _cycle_times_for_types(issues, types)
    return {
        "median": round(_median(values), 1),
        "average": round(_mean(values), 1),
        "count": len(values),
    }


def _existed_at(raw: dict[str, Any], as_of: datetime | None) -> bool:
    if as_of is None:
        return True
    created = parse_jira_datetime((raw.get("fields") or {}).get("created"))
    return created is None or created <= as_of


def calculate_metrics(
    raw_issues: list[dict[str, Any]],
    sprint_name: str,
    cfg: TeamConfig,
    as_of: datetime | None = None,
) -> dict[str, Any] | None:
    """The full metrics payload the HTML report renders, or None for an empty sprint."""
    in_scope = [raw for raw in raw_issues if _existed_at(raw, as_of)]
    if not in_scope:
        return None

    issues = [parse_issue(raw, cfg, as_of) for raw in in_scope]
    targets = cfg.targets

    total_estimate = sum(issue["original_estimate"] for issue in issues)
    avg_estimate = total_estimate / len(issues) if issues else 0.0
    breakdown_status = "green" if avg_estimate < targets.breakdown_hours else "red"

    cycle_times = [
        issue["cycle_time"]
        for issue in issues
        if issue["cycle_time"] is not None and not issue["is_placeholder"]
    ]
    lead_times = [
        issue["lead_time"]
        for issue in issues
        if issue["lead_time"] is not None and not issue["is_placeholder"]
    ]
    median_cycle_time = _median(cycle_times)
    median_lead_time = _median(lead_times)
    cycle_status = "green" if median_cycle_time < targets.cycle_time_days else "red"

    completed = [issue for issue in issues if issue["is_done"]]
    completed_estimate = sum(issue["original_estimate"] for issue in completed)
    velocity = (
        (completed_estimate / total_estimate * 100) if total_estimate > 0 else 0.0
    )
    velocity_low, velocity_high = targets.velocity_pct
    velocity_status = "green" if velocity_low <= velocity <= velocity_high else "red"

    goal_issues = [issue for issue in issues if issue["is_goal"]]
    goal_completed = [issue for issue in goal_issues if issue["is_done"]]
    goal_completion = (
        (len(goal_completed) / len(goal_issues) * 100) if goal_issues else 0.0
    )
    goal_status = "green" if goal_completion >= targets.sprint_goal_pct else "red"

    return {
        "sprint_name": sprint_name,
        "team": cfg.display_name,
        "report_date": datetime.now().isoformat(),
        "as_of": as_of.isoformat() if as_of else None,
        "total_issues": len(issues),
        "incomplete_history": sorted(
            raw.get("key", "")
            for raw in in_scope
            if as_of and changelog_is_truncated(raw.get("changelog"))
        ),
        "metrics": {
            "breakdown_meter": {
                "value": round(avg_estimate, 1),
                "target": targets.breakdown_hours,
                "status": breakdown_status,
                "committed": len(issues),
            },
            "cycle_time": {
                "value": round(median_cycle_time, 1),
                "target": targets.cycle_time_days,
                "status": cycle_status,
                "qualifying": len(cycle_times),
                "by_type": {
                    "bugs": _by_type_block(issues, cfg.bug_types),
                    "tasks": _by_type_block(issues, cfg.task_types),
                },
            },
            "lead_time": {
                "value": round(median_lead_time, 1),
                "qualifying": len(lead_times),
            },
            "velocity": {
                "value": round(velocity, 1),
                "target": [velocity_low, velocity_high],
                "status": velocity_status,
                "committed": round(total_estimate, 1),
                "completed": round(completed_estimate, 1),
                "not_completed": round(total_estimate - completed_estimate, 1),
            },
            "sprint_goal": {
                "value": round(goal_completion, 0),
                "target": targets.sprint_goal_pct,
                "status": goal_status,
                "done": len(goal_completed),
                "total": len(goal_issues),
            },
        },
        "issues": issues,
    }
