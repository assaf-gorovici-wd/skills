import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from lib._constants import (
    ASSETS_DIR,
    BUCKETS,
    CAPACITY_HOURS_THRESHOLD,
    DEFAULT_INVESTMENT_TYPE,
    DEFAULT_NEW_FEATURE_TYPE,
    DEFAULT_PREVIOUS_SPRINTS,
    DNU_MARKER,
    MODE_BOARD_ID,
    MODE_GROUP,
    SCHEMA_VERSION,
    TEAM_MODES,
)
from lib.aggregator import DEFAULT_GROUP, compliance_pct, empty_bucket_counts
from lib.atomic_write import atomic_write
from lib.exit_codes import ExitCode
from lib.sort_keys import (
    assignee_display_name,
    is_unassigned,
    row_sort_attrs,
    status_pill_class,
)
from lib.stable_json import stable_dumps

_FRIENDLY_ERRORS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("403", "forbidden"), "You don't have permission to view this team's sprints."),
    (("401", "unauthorized"), "Jira authentication failed. Verify the Bearer PAT."),
    (("404", "not found"), "This team's board no longer exists in Jira."),
    (("timeout",), "Jira didn't respond within 30 seconds."),
    (("connectionerror", "connection refused"), "Couldn't reach Jira (network error)."),
    (("dns",), "Couldn't reach Jira (DNS error)."),
)


def _load_violations(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version: {payload.get('schema_version')}")
    return payload


def _empty_run() -> dict:
    return {"thresholds": {}, "scope": {}, "counts": {}, "default_view": {"group": ""}}


def _load_run(path: Path) -> dict:
    if not path.is_file():
        return _empty_run()
    return json.loads(path.read_text(encoding="utf-8"))


def _format_error(msg: str | None) -> str:
    if not msg:
        return ""
    lower = msg.lower()
    for needles, friendly in _FRIENDLY_ERRORS:
        if any(n in lower for n in needles):
            return friendly
    return f"Couldn't fetch this team's sprints. Raw error: {msg}"


def _parent_pill_class(parent_link: dict) -> str:
    if parent_link.get("issue_type") != DEFAULT_INVESTMENT_TYPE:
        return "bad"
    return "bad" if _is_dnu_target(parent_link) else "ok"


def _is_dnu_target(parent_link: dict) -> bool:
    return parent_link.get("issue_type") == DEFAULT_INVESTMENT_TYPE and DNU_MARKER in (
        parent_link.get("summary") or ""
    )


def _contained_pill_class(issue_type: str) -> str:
    return "ok" if issue_type == DEFAULT_NEW_FEATURE_TYPE else "neutral"


def _sorted_groups(teams: list[dict]) -> list[str]:
    return sorted({t["group"] for t in teams if t.get("group")})


def _teams_by_group_options(
    teams: list[dict], *, lock_team: bool, lock_group: bool
) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if not lock_team and not lock_group:
        out["__all__"] = _all_teams_bucket(teams)
    by_group: dict[str, list[dict]] = {}
    for team in teams:
        by_group.setdefault(team["group"], []).append(team)
    for group, members in by_group.items():
        out[group] = _per_group_bucket(group, members, lock_team=lock_team)
    return out


def _all_teams_bucket(teams: list[dict]) -> list[dict]:
    head = [{"value": "__all__", "label": "All teams"}]
    return head + [_team_option(t, group_aware=True) for t in teams]


def _per_group_bucket(
    group: str, members: list[dict], *, lock_team: bool
) -> list[dict]:
    head = [] if lock_team else [{"value": "__all__", "label": f"All {group} teams"}]
    return head + [_team_option(t, group_aware=False) for t in members]


def _team_option(team: dict, *, group_aware: bool) -> dict:
    label = (
        f"{team['group']} / {team['team_name']}" if group_aware else team["team_name"]
    )
    return {"value": team["team_id"], "label": label}


_GLOBAL_SPRINT_DEFAULTS = (
    {"value": "__current__", "label": "Current sprint (all teams)"},
    {"value": "__all__", "label": "All sprints (combined)"},
)
_TEAM_SPRINT_DEFAULTS = ({"value": "__all__", "label": "All sprints (combined)"},)


def _sprints_by_team_options(teams: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {"__all__": list(_GLOBAL_SPRINT_DEFAULTS)}
    for team in teams:
        opts = list(_TEAM_SPRINT_DEFAULTS)
        opts.extend(_sprint_option(s) for s in team["sprints"])
        out[team["team_id"]] = opts
    return out


def _sprint_option(sprint: dict) -> dict:
    suffix = " (current)" if sprint.get("is_current") else ""
    return {"value": sprint["sprint_id"], "label": f"{sprint['sprint_name']}{suffix}"}


def _current_sprint_by_team(teams: list[dict]) -> dict[str, str]:
    return {
        team["team_id"]: sprint["sprint_id"]
        for team in teams
        for sprint in team["sprints"]
        if sprint.get("is_current")
    }


_TEAM_LOCKING_MODES = frozenset({*TEAM_MODES, MODE_BOARD_ID})
_DEFAULT_SCOPE_LABEL = "HSDEV"

_ASSIGNEE_ALL_OPTION = {"value": "__all__", "label": "All assignees"}


def _assignee_key(assignee: dict | None) -> str:
    if not assignee or is_unassigned(assignee):
        return ""
    return assignee.get("name") or ""


def _team_assignee_options(team: dict) -> list[dict]:
    seen: dict[str, str] = {}
    for sprint in team.get("sprints", []):
        for ticket in sprint.get("tickets", []):
            assignee = ticket.get("assignee")
            key = _assignee_key(assignee)
            if not key:
                continue
            label = assignee_display_name(assignee) or key
            seen.setdefault(key, label)
    return [
        {"value": key, "label": seen[key]}
        for key in sorted(seen, key=lambda k: (seen[k].lower(), k.lower()))
    ]


def _assignees_by_team(teams: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    union: dict[str, str] = {}
    for team in teams:
        opts = _team_assignee_options(team)
        out[team["team_id"]] = [_ASSIGNEE_ALL_OPTION, *opts]
        for opt in opts:
            union.setdefault(opt["value"], opt["label"])
    union_opts = [
        {"value": key, "label": union[key]}
        for key in sorted(union, key=lambda k: (union[k].lower(), k.lower()))
    ]
    out["__all__"] = [_ASSIGNEE_ALL_OPTION, *union_opts]
    return out


def _build_filter_options(teams: list[dict], scope: dict) -> dict:
    groups = _sorted_groups(teams)
    lock_group = len(groups) <= 1
    lock_team = (scope.get("mode") or "") in _TEAM_LOCKING_MODES
    return {
        "groups": groups if lock_group else ["__all__", *groups],
        "default_group": groups[0] if lock_group and groups else DEFAULT_GROUP,
        "lock_group": lock_group,
        "lock_team": lock_team,
        "teams_by_group": _teams_by_group_options(
            teams, lock_team=lock_team, lock_group=lock_group
        ),
        "sprints_by_team": _sprints_by_team_options(teams),
        "current_sprint_by_team": _current_sprint_by_team(teams),
        "team_groups": {t["team_id"]: t["group"] for t in teams},
        "assignees_by_team": _assignees_by_team(teams),
    }


def _build_ticket_rows(teams: list[dict]) -> list[dict]:
    return [
        _row_record(team, sprint, ticket)
        for team in teams
        for sprint in team["sprints"]
        for ticket in sprint.get("tickets", [])
    ]


def _row_record(team: dict, sprint: dict, ticket: dict) -> dict:
    no_estimate = _ticket_has_no_estimate(ticket)
    buckets = list(ticket.get("buckets") or ["orphan"])
    row = {
        "team_id": team["team_id"],
        "group": team["group"],
        "sprint_id": sprint["sprint_id"],
        "sprint_name": sprint["sprint_name"],
        "sprint_url": sprint.get("sprint_url") or "",
        "sprint_start_date": sprint.get("start_date") or "",
        "sprint_is_current": bool(sprint.get("is_current")),
        "buckets": buckets,
        "primary": buckets[0],
        "assignee_name": assignee_display_name(ticket.get("assignee")),
        "no_estimate": no_estimate,
        "effective_hours": _ticket_effective_hours(ticket),
        "ticket": ticket,
    }
    row["attrs"] = _row_attrs(row, ticket, no_estimate)
    return row


def _row_attrs(row: dict, ticket: dict, no_estimate: bool) -> dict[str, str]:
    return {
        "data-team-id": row["team_id"],
        "data-group": row["group"],
        "data-sprint-id": row["sprint_id"],
        "data-sprint-current": _bool_attr(row["sprint_is_current"]),
        "data-bucket": ",".join(row["buckets"]),
        "data-no-assignee": _bool_attr(is_unassigned(ticket.get("assignee"))),
        "data-no-estimate": _bool_attr(no_estimate),
        "data-assignee-key": _assignee_key(ticket.get("assignee")),
        **row_sort_attrs(row),
    }


def _bool_attr(value: object) -> str:
    return "1" if value else "0"


def _has_current_sprint(team: dict) -> bool:
    return any(s.get("is_current") for s in team.get("sprints", []))


def _decorate_active_teams(teams: list[dict]) -> list[dict]:
    return [
        {**team, "error_message_friendly": _format_error(team.get("error_message"))}
        for team in teams
        if _has_current_sprint(team)
    ]


SORTABLE_COLUMNS: tuple[dict[str, str], ...] = (
    {"key": "sprint", "label": "Sprint"},
    {"key": "ticket", "label": "Ticket"},
    {"key": "status", "label": "Status"},
    {"key": "assignee", "label": "Assignee"},
    {"key": "epic", "label": "Epic"},
    {"key": "parent", "label": "Investment (Parent)"},
    {"key": "contained", "label": "New Feature (Contained in)"},
    {"key": "buckets", "label": "Bucket"},
)


BUCKET_CHIPS: tuple[dict[str, str], ...] = (
    {
        "key": "compliant",
        "label": "Compliant",
        "severity": "ok",
        "tooltip": "Strictly compliant — Epic has ALL required links (Parent Link of type Investment that is not a DNU initiative AND inward Contains link to a New Feature) AND the ticket has a real assignee AND has an estimate (Original or Remaining).",
    },
    {
        "key": "orphan",
        "label": "Issue missing Epic",
        "severity": "warn",
        "tooltip": "Ticket has no Epic Link (and no parent chain leading to one). Compliance can't be evaluated.",
    },
    {
        "key": "missing_parent",
        "label": "Epic missing Investment",
        "severity": "bad",
        "tooltip": "Epic has no Parent Link of type Investment. Tickets failing both epic checks carry BOTH 'Epic missing Investment' and 'Epic missing New Feature' pills.",
    },
    {
        "key": "missing_contained",
        "label": "Epic missing New Feature",
        "severity": "bad",
        "tooltip": "Epic has no inward 'Contains' link to a New Feature. Tickets failing both epic checks carry BOTH 'Epic missing New Feature' and 'Epic missing Investment' pills.",
    },
    {
        "key": "dnu_initiative",
        "label": "DNU initiative",
        "severity": "bad",
        "tooltip": "Epic's Parent Link points to a DNU ('Do Not Use') initiative — the wrong initiative; nothing should be reported against it. Re-link the Epic to the correct Investment.",
    },
)

_HYGIENE_PILLS: dict[str, dict[str, str]] = {
    "no_assignee": {"label": "No assignee", "severity": "neutral"},
    "no_estimate": {"label": "No estimate", "severity": "neutral"},
}

BUCKET_LABEL: dict[str, str] = {c["key"]: c["label"] for c in BUCKET_CHIPS} | {
    k: v["label"] for k, v in _HYGIENE_PILLS.items()
}
BUCKET_SEVERITY: dict[str, str] = {c["key"]: c["severity"] for c in BUCKET_CHIPS} | {
    k: v["severity"] for k, v in _HYGIENE_PILLS.items()
}

_TEMPLATE_GLOBALS: dict[str, object] = {
    "parent_pill_class": _parent_pill_class,
    "is_dnu_target": _is_dnu_target,
    "DNU_MARKER": DNU_MARKER,
    "contained_pill_class": _contained_pill_class,
    "sprint_compliance_pct": compliance_pct,
    "status_pill_class": status_pill_class,
    "BUCKETS": BUCKETS,
    "BUCKET_CHIPS": BUCKET_CHIPS,
    "BUCKET_LABEL": BUCKET_LABEL,
    "BUCKET_SEVERITY": BUCKET_SEVERITY,
    "SORTABLE_COLUMNS": SORTABLE_COLUMNS,
    "INVESTMENT_TYPE": DEFAULT_INVESTMENT_TYPE,
    "NEW_FEATURE_TYPE": DEFAULT_NEW_FEATURE_TYPE,
}


def _setup_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(ASSETS_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
        newline_sequence="\n",
        keep_trailing_newline=True,
    )
    env.globals.update(_TEMPLATE_GLOBALS)
    return env


def _resolve_counts(run: dict) -> dict:
    return run.get("counts") or {"current_sprint": empty_bucket_counts()}


def _team_in_scope(team: dict, default_group: str) -> bool:
    return default_group == "__all__" or team.get("group") == default_group


def _scope_current_tickets(teams: list[dict], default_group: str) -> list[dict]:
    return [
        t
        for team in teams
        if _team_in_scope(team, default_group)
        for sprint in team.get("sprints", [])
        if sprint.get("is_current")
        for t in sprint.get("tickets", [])
    ]


def _initial_bucket_counts(teams: list[dict], default_group: str) -> dict:
    tickets = _scope_current_tickets(teams, default_group)
    counts = Counter(b for t in tickets for b in (t.get("buckets") or []))
    return (
        empty_bucket_counts()
        | {b: counts[b] for b in BUCKETS}
        | {
            "total": len(tickets),
            "no_assignee": sum(1 for t in tickets if is_unassigned(t.get("assignee"))),
            "no_estimate": sum(1 for t in tickets if _ticket_has_no_estimate(t)),
        }
    )


def _ticket_has_no_estimate(ticket: dict) -> bool:
    orig = float(ticket.get("original_estimate_hours") or 0)
    rem = float(ticket.get("remaining_estimate_hours") or 0)
    return orig <= 0 and rem <= 0


def _ticket_effective_hours(ticket: dict) -> float:
    rem = float(ticket.get("remaining_estimate_hours") or 0)
    if rem > 0:
        return rem
    return float(ticket.get("original_estimate_hours") or 0)


def _capacity_overload(teams: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for team in teams:
        for sprint in team.get("sprints", []):
            rows.extend(_capacity_rows_for_sprint(team, sprint))
    rows.sort(
        key=lambda r: (
            r["sprint_id"],
            -r["total_hours"],
            r["assignee_name"].lower(),
        )
    )
    return rows


def _group_eligible_hours(
    tickets: list[dict],
) -> dict[str, tuple[str, list[tuple[dict, float]]]]:
    grouped: dict[str, tuple[str, list[tuple[dict, float]]]] = {}
    for ticket in tickets:
        if (ticket.get("status") or {}).get("category") == "done":
            continue
        assignee = ticket.get("assignee")
        if is_unassigned(assignee):
            continue
        name = assignee_display_name(assignee)
        key = _assignee_key(assignee)
        hours = _ticket_effective_hours(ticket)
        if name and hours > 0:
            grouped.setdefault(name, (key, []))[1].append((ticket, hours))
    return grouped


def _capacity_rows_for_sprint(team: dict, sprint: dict) -> list[dict]:
    grouped = _group_eligible_hours(sprint.get("tickets", []))
    return [
        _capacity_row(team, sprint, name, key, items)
        for name, (key, items) in grouped.items()
        if sum(h for _, h in items) > CAPACITY_HOURS_THRESHOLD
    ]


def _capacity_ticket(ticket: dict, hours: float) -> dict:
    return {
        "key": ticket["key"],
        "url": ticket.get("url") or "",
        "summary": ticket.get("summary") or "",
        "hours": round(hours, 2),
    }


def _capacity_row(
    team: dict,
    sprint: dict,
    name: str,
    assignee_key: str,
    items: list[tuple[dict, float]],
) -> dict:
    items_sorted = sorted(items, key=lambda p: (-p[1], p[0]["key"]))
    return {
        "team_id": team["team_id"],
        "team_name": team["team_name"],
        "group": team["group"],
        "sprint_id": sprint["sprint_id"],
        "sprint_name": sprint["sprint_name"],
        "sprint_is_current": bool(sprint.get("is_current")),
        "assignee_name": name,
        "assignee_key": assignee_key,
        "total_hours": round(sum(h for _, h in items), 2),
        "tickets": [_capacity_ticket(t, h) for t, h in items_sorted],
    }


def _context_extras(run: dict, options: dict, teams: list[dict]) -> dict:
    counts = _resolve_counts(run)
    thresholds = run.get("thresholds") or {}
    return {
        "previous_sprints": thresholds.get(
            "previous_sprints", DEFAULT_PREVIOUS_SPRINTS
        ),
        "filter_options_json": stable_dumps(options),
        "counts": counts,
        "compliance_pct": compliance_pct(counts.get("current_sprint", {})),
        "initial_counts": _initial_bucket_counts(teams, options["default_group"]),
        "capacity_threshold": CAPACITY_HOURS_THRESHOLD,
        "capacity_rows": _capacity_overload(teams),
    }


def _build_context(violations: dict, run: dict) -> dict:
    teams = _decorate_active_teams(violations["teams"])
    scope = run.get("scope") or {}
    options = _build_filter_options(teams, scope)
    previous_sprints = (run.get("thresholds") or {}).get(
        "previous_sprints", DEFAULT_PREVIOUS_SPRINTS
    )
    label = _scope_label(scope, teams)
    return {
        "teams": teams,
        "groups": [g for g in options["groups"] if g != "__all__"],
        "default_group": options["default_group"],
        "lock_group": options["lock_group"],
        "lock_team": options["lock_team"],
        "scope_label": label,
        "report_title": _report_title(label, teams, options, previous_sprints),
        "ticket_rows": _build_ticket_rows(teams),
        **_context_extras(run, options, teams),
    }


def _scope_label(scope: dict, teams: list[dict]) -> str:
    mode = scope.get("mode") or ""
    if mode in TEAM_MODES:
        return _team_scope_label(scope.get("team_names") or [], teams)
    if mode == MODE_GROUP:
        return scope.get("group_filter") or _DEFAULT_SCOPE_LABEL
    if mode == MODE_BOARD_ID:
        ids = scope.get("board_ids") or []
        return f"board {ids[0]}" if ids else _DEFAULT_SCOPE_LABEL
    return _DEFAULT_SCOPE_LABEL


def _team_scope_label(names: list[str], teams: list[dict]) -> str:
    if not names:
        return _DEFAULT_SCOPE_LABEL
    group = teams[0]["group"] if teams else ""
    joined = " + ".join(names)
    return f"{group} / {joined}" if group else joined


def _report_title(
    label: str, teams: list[dict], options: dict, previous_sprints: int
) -> str:
    n_teams = len(teams)
    teams_phrase = f"{n_teams} team{'' if n_teams == 1 else 's'}"
    real_groups = [g for g in options["groups"] if g != "__all__"]
    groups_phrase = f"{len(real_groups)} groups · " if not options["lock_group"] else ""
    return (
        f"Validate sprint — {label} "
        f"({groups_phrase}{teams_phrase} · current + {previous_sprints} previous)"
    )


def render_html(
    violations_path: Path, output_path: Path, run_path: Path | None = None
) -> None:
    violations = _load_violations(violations_path)
    run = _load_run(run_path or violations_path.with_name("run.json"))
    env = _setup_env()
    template = env.get_template("report.html.j2")
    html = template.render(**_build_context(violations, run))
    atomic_write(output_path, html)


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render validate-sprint HTML report")
    parser.add_argument("violations", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    try:
        render_html(args.violations, args.output, args.run)
    except FileNotFoundError as exc:
        print(f"html_render: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"html_render: invalid input: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
