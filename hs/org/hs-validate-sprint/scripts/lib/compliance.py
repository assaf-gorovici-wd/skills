import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from lib._constants import (
    DEFAULT_EPIC_LINK_FIELD,
    DEFAULT_INVESTMENT_TYPE,
    DEFAULT_MAX_TEAMS,
    DEFAULT_NEW_FEATURE_TYPE,
    DEFAULT_PARENT_LINK_FIELD,
    DEFAULT_PREVIOUS_SPRINTS,
    DEFAULT_PROJECT_KEY,
    DNU_MARKER,
    JIRA_BASE_URL,
    MODE_ALL_TEAMS,
)
from lib.aggregator import (
    aggregate_team,
    build_run_json,
    build_violations,
    classify_trend_direction,
    compute_trend,
    empty_bucket_counts,
)
from lib.atomic_write import atomic_write
from lib.audit import write_audit
from lib.exit_codes import ExitCode
from lib.jira_fetcher import dedupe_variant_boards
from lib.sort_keys import is_unassigned
from lib.stable_json import stable_dumps

_SUBTASK_WALK_MAX_DEPTH = 5
_UNKNOWN_TYPE = "<unknown>"

_DEFAULT_SCOPE: dict = {
    "mode": MODE_ALL_TEAMS,
    "group_filter": None,
    "team_names": [],
    "board_ids": [],
    "max_teams": DEFAULT_MAX_TEAMS,
}
_DEFAULT_THRESHOLDS: dict = {
    "investment_type": DEFAULT_INVESTMENT_TYPE,
    "new_feature_type": DEFAULT_NEW_FEATURE_TYPE,
    "parent_link_field": DEFAULT_PARENT_LINK_FIELD,
    "epic_link_field": DEFAULT_EPIC_LINK_FIELD,
    "project_key": DEFAULT_PROJECT_KEY,
    "jira_base_url": JIRA_BASE_URL,
    "previous_sprints": DEFAULT_PREVIOUS_SPRINTS,
}


@dataclass(frozen=True)
class RunContext:
    inputs_dir: Path
    out_dir: Path
    scope: dict
    thresholds: dict
    repo_root: Path | None = None


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_team_dir(team_dir: Path) -> dict:
    meta = _read_json(team_dir / "meta.json")
    sprints_dir = team_dir / "sprints"
    sprint_records = sorted(sprints_dir.iterdir()) if sprints_dir.is_dir() else []
    sprints = [_read_sprint_dir(p) for p in sprint_records if p.is_dir()]
    return {**meta, "sprints": sprints}


def _read_sprint_dir(sprint_dir: Path) -> dict:
    sprint_meta = _read_json(sprint_dir / "sprint_meta.json")
    issues = _read_optional(sprint_dir / "issues.json", [])
    epics = _read_optional(sprint_dir / "epics.json", [])
    targets = _read_optional(sprint_dir / "parent_link_targets.json", [])
    return {
        **sprint_meta,
        "issues": issues,
        "epics": epics,
        "parent_link_targets": targets,
    }


def _read_optional(path: Path, fallback: object) -> object:
    if not path.is_file():
        return fallback
    return _read_json(path)


def _load_inputs(inputs_dir: Path) -> list[dict]:
    boards_path = inputs_dir / "boards.json"
    if not boards_path.is_file():
        raise FileNotFoundError(
            f"boards.json missing at {boards_path}. The Jira fetch step did "
            "not complete; re-run validate_sprint.py (omit --runs-dir to "
            "start in a fresh directory) and check upstream errors."
        )
    boards = dedupe_variant_boards(_read_json(boards_path))
    return [
        {"board": board, **_read_team_dir(team_dir)}
        for board in boards
        if (team_dir := inputs_dir / "per_team" / board["id"]).is_dir()
    ]


def _index_by_key(items: list[dict]) -> dict[str, dict]:
    return {it["key"]: it for it in items if it.get("key")}


def _resolve_epic_for_ticket(
    ticket: dict, issues_index: dict, epics_index: dict
) -> dict | None:
    if ticket.get("issue_type") == "Epic":
        return epics_index.get(ticket["key"])
    epic_key = ticket.get("epic_key") or ""
    if epic_key:
        return epics_index.get(epic_key)
    return _walk_to_epic(ticket, issues_index, epics_index)


def _walk_to_epic(ticket: dict, issues_index: dict, epics_index: dict) -> dict | None:
    visited: set[str] = set()
    cursor = ticket
    for _ in range(_SUBTASK_WALK_MAX_DEPTH):
        parent_key = cursor.get("parent_key") or ""
        if not parent_key or parent_key in visited:
            return None
        visited.add(parent_key)
        parent = issues_index.get(parent_key)
        if parent is None:
            return None
        if parent.get("epic_key"):
            return epics_index.get(parent["epic_key"])
        cursor = parent
    return None


_ORPHAN_VIOLATION = "Ticket has no Epic Link."
_HYGIENE_VIOLATION_LABELS = {
    "no_assignee": "Ticket has no real assignee.",
    "no_estimate": "Ticket has no Original or Remaining estimate.",
}


def _hygiene_violations(hygiene: tuple[bool, bool]) -> list[str]:
    return [_HYGIENE_VIOLATION_LABELS[t] for t in _hygiene_tags(hygiene)]


def _orphan_verdict(hygiene: tuple[bool, bool]) -> dict:
    return {
        "buckets": ["orphan", *_hygiene_tags(hygiene)],
        "violations": sorted([_ORPHAN_VIOLATION, *_hygiene_violations(hygiene)]),
        "epic": None,
        "parent_link": None,
        "contained_in": [],
    }


def _evaluate_epic(
    epic: dict | None,
    thresholds: dict,
    targets_index: dict,
    hygiene: tuple[bool, bool],
) -> dict:
    if epic is None:
        return _orphan_verdict(hygiene)
    parent_ok, parent_target = _check_parent_link(epic, thresholds, targets_index)
    contained_ok, contained_targets = _check_contained_in(epic, thresholds)
    dnu = parent_ok and _is_dnu_initiative(parent_target)
    has_assignee, has_estimate = hygiene
    epic_violations = _violations_for(
        parent_ok, contained_ok, dnu, epic, parent_target, thresholds
    )
    return {
        "buckets": _buckets_for(
            parent_ok, contained_ok, dnu, has_assignee, has_estimate
        ),
        "violations": sorted(epic_violations + _hygiene_violations(hygiene)),
        "epic": _epic_summary(epic),
        "parent_link": parent_target,
        "contained_in": contained_targets,
    }


def _check_parent_link(
    epic: dict, thresholds: dict, targets_index: dict
) -> tuple[bool, dict | None]:
    key = epic.get("parent_link") or ""
    if not key:
        return False, None
    target = targets_index.get(key)
    if target is None:
        target = {
            "key": key,
            "url": epic.get("parent_link_url") or "",
            "issue_type": _UNKNOWN_TYPE,
        }
    return target["issue_type"] == thresholds["investment_type"], target


def _is_dnu_initiative(parent_target: dict | None) -> bool:
    if parent_target is None:
        return False
    return DNU_MARKER in (parent_target.get("summary") or "")


def _check_contained_in(epic: dict, thresholds: dict) -> tuple[bool, list[dict]]:
    targets = epic.get("contains_inward_targets") or []
    wanted = thresholds["new_feature_type"]
    return any(t.get("issue_type") == wanted for t in targets), targets


def _buckets_for(
    parent_ok: bool,
    contained_ok: bool,
    dnu: bool,
    has_assignee: bool,
    has_estimate: bool,
) -> list[str]:
    bs: list[str] = []
    if not parent_ok:
        bs.append("missing_parent")
    if not contained_ok:
        bs.append("missing_contained")
    if dnu:
        bs.append("dnu_initiative")
    bs.extend(_hygiene_tags((has_assignee, has_estimate)))
    if not bs:
        return ["compliant"]
    return bs


def _hygiene_tags(hygiene: tuple[bool, bool]) -> list[str]:
    has_assignee, has_estimate = hygiene
    tags: list[str] = []
    if not has_assignee:
        tags.append("no_assignee")
    if not has_estimate:
        tags.append("no_estimate")
    return tags


def _ticket_hygiene(ticket: dict) -> tuple[bool, bool]:
    has_assignee = not is_unassigned(ticket.get("assignee"))
    orig = float(ticket.get("original_estimate_hours") or 0)
    rem = float(ticket.get("remaining_estimate_hours") or 0)
    return has_assignee, orig > 0 or rem > 0


def _parent_violation(
    epic: dict, parent_target: dict | None, investment_type: str
) -> str:
    if parent_target is None:
        return f"Epic {epic['key']} has no Parent Link."
    target_type = parent_target.get("issue_type") or _UNKNOWN_TYPE
    return (
        f"Parent Link target {parent_target['key']} is type "
        f"'{target_type}' (expected '{investment_type}')."
    )


def _contained_violation(epic: dict, new_feature_type: str) -> str:
    return f"Epic {epic['key']} has no inward Contains link to a {new_feature_type}."


def _dnu_violation(parent_target: dict) -> str:
    return (
        f"Parent Link target {parent_target['key']} is a {DNU_MARKER} initiative "
        "(Do Not Use) — nothing should be reported against it."
    )


def _violations_for(
    parent_ok: bool,
    contained_ok: bool,
    dnu: bool,
    epic: dict,
    parent_target: dict | None,
    thresholds: dict,
) -> list[str]:
    out: list[str] = []
    if not parent_ok:
        out.append(
            _parent_violation(epic, parent_target, thresholds["investment_type"])
        )
    if not contained_ok:
        out.append(_contained_violation(epic, thresholds["new_feature_type"]))
    if dnu and parent_target is not None:
        out.append(_dnu_violation(parent_target))
    return sorted(out)


def _epic_summary(epic: dict) -> dict:
    return {
        "key": epic["key"],
        "url": epic.get("url") or "",
        "summary": epic.get("summary") or "",
        "issue_type": epic.get("issue_type") or "Epic",
        "status": epic.get("status") or {},
    }


def _classify_ticket(
    ticket: dict,
    issues_index: dict,
    epics_index: dict,
    targets_index: dict,
    thresholds: dict,
) -> dict:
    epic = _resolve_epic_for_ticket(ticket, issues_index, epics_index)
    verdict = _evaluate_epic(epic, thresholds, targets_index, _ticket_hygiene(ticket))
    return _build_ticket_record(ticket, verdict)


def _build_ticket_record(ticket: dict, verdict: dict) -> dict:
    return {
        "key": ticket["key"],
        "url": ticket.get("url") or "",
        "summary": ticket.get("summary") or "",
        "status": ticket.get("status") or {},
        "issuetype": ticket.get("issue_type") or "",
        "assignee": ticket.get("assignee"),
        "epic": verdict["epic"],
        "parent_link": verdict["parent_link"],
        "contained_in": verdict["contained_in"],
        "buckets": list(verdict["buckets"]),
        "violations": verdict["violations"],
        "original_estimate_hours": float(ticket.get("original_estimate_hours") or 0.0),
        "remaining_estimate_hours": float(
            ticket.get("remaining_estimate_hours") or 0.0
        ),
    }


def _summarize_buckets(tickets: list[dict]) -> dict:
    summary = empty_bucket_counts()
    summary["total"] = len(tickets)
    for t in tickets:
        for b in t.get("buckets") or []:
            if b in summary:
                summary[b] += 1
    return summary


def _classify_sprint_tickets(sprint: dict, thresholds: dict) -> list[dict]:
    issues_index = _index_by_key(sprint["issues"])
    epics_index = _index_by_key(sprint["epics"])
    targets_index = _index_by_key(sprint["parent_link_targets"])
    return sorted(
        (
            _classify_ticket(t, issues_index, epics_index, targets_index, thresholds)
            for t in sprint["issues"]
        ),
        key=lambda r: r["key"],
    )


def _classify_sprint(sprint: dict, thresholds: dict) -> dict:
    if sprint.get("sprint_status") == "error":
        return _sprint_record(sprint, empty_bucket_counts(), [])
    tickets = _classify_sprint_tickets(sprint, thresholds)
    return _sprint_record(sprint, _summarize_buckets(tickets), tickets)


def _sprint_record(sprint: dict, summary: dict, tickets: list[dict]) -> dict:
    return {
        "sprint_id": sprint["sprint_id"],
        "sprint_name": sprint["sprint_name"],
        "sprint_state": sprint.get("sprint_state") or "",
        "sprint_url": sprint.get("sprint_url") or "",
        "start_date": sprint.get("start_date") or "",
        "end_date": sprint.get("end_date") or "",
        "is_current": bool(sprint.get("is_current")),
        "sprint_status": sprint.get("sprint_status") or "ok",
        "error_message": sprint.get("error_message"),
        "summary": summary,
        "tickets": tickets,
    }


def _classify_team(team: dict, thresholds: dict) -> dict:
    classified = sorted(
        (_classify_sprint(s, thresholds) for s in team.get("sprints", [])),
        key=lambda s: (not s["is_current"], -int(s["sprint_id"] or 0)),
    )
    trend = compute_trend(classified)
    direction = classify_trend_direction(trend)
    return aggregate_team(team, classified, trend, direction)


def _write_violations(out_dir: Path, violations: dict, run: dict) -> None:
    atomic_write(out_dir / "violations.json", stable_dumps(violations) + "\n")
    atomic_write(out_dir / "run.json", stable_dumps(run) + "\n")


def _tools_root(ctx: RunContext) -> Path:
    return (ctx.repo_root or ctx.inputs_dir.parent.parent.parent) / "scripts"


def _write_outputs(ctx: RunContext, classified: list[dict]) -> None:
    ctx.out_dir.mkdir(parents=True, exist_ok=True)
    violations = build_violations(classified)
    run = build_run_json(classified, ctx.scope, ctx.thresholds)
    _write_violations(ctx.out_dir, violations, run)
    write_audit(
        ctx.inputs_dir, ctx.out_dir, ctx.scope, ctx.thresholds, _tools_root(ctx)
    )


def _classify_and_write(ctx: RunContext) -> None:
    teams = _load_inputs(ctx.inputs_dir)
    classified = [_classify_team(t, ctx.thresholds) for t in teams]
    _write_outputs(ctx, classified)


def compute_violations(
    inputs_dir: Path,
    out_dir: Path,
    *,
    scope: dict | None = None,
    thresholds: dict | None = None,
    repo_root: Path | None = None,
) -> None:
    ctx = RunContext(
        inputs_dir,
        out_dir,
        scope or dict(_DEFAULT_SCOPE),
        thresholds or dict(_DEFAULT_THRESHOLDS),
        repo_root,
    )
    _classify_and_write(ctx)


def _parse_cli(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute violations from fetched inputs"
    )
    parser.add_argument("inputs_dir", type=Path)
    parser.add_argument("out_dir", type=Path)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_cli(argv)
    try:
        compute_violations(args.inputs_dir, args.out_dir)
    except FileNotFoundError as exc:
        print(f"compliance: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    except json.JSONDecodeError as exc:
        print(f"compliance: cannot parse inputs JSON: {exc}", file=sys.stderr)
        return ExitCode.VALIDATION_ERROR
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
