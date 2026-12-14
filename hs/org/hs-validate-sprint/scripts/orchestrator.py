import json
import os
import sys
import webbrowser
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from lib import aggregator, compliance, html_render, jira_fetcher
from lib._constants import (
    DEFAULT_EPIC_LINK_FIELD,
    DEFAULT_INVESTMENT_TYPE,
    DEFAULT_MAX_TEAMS,
    DEFAULT_NEW_FEATURE_TYPE,
    DEFAULT_PARENT_LINK_FIELD,
    DEFAULT_PREVIOUS_SPRINTS,
    DEFAULT_PROJECT_KEY,
    DET_ENV,
    JIRA_BASE_URL,
    SKILL_ROOT,
)
from lib.atomic_write import atomic_write
from lib.exit_codes import ExitCode
from lib.stable_json import stable_dumps

os.environ.update(DET_ENV)

_REST_CALLS_PER_TEAM_PER_SPRINT = 3
_REST_MS_PER_CALL = 250


@dataclass(frozen=True)
class Scope:
    mode: str
    group: str | None = None
    team_names: tuple[str, ...] = ()
    board_id: str | None = None
    sprint_id: str | None = None
    sprint_name: str | None = None
    previous_sprints: int = DEFAULT_PREVIOUS_SPRINTS
    max_teams: int = DEFAULT_MAX_TEAMS


@dataclass(frozen=True)
class _FetchCtx:
    sess: object
    cfg: jira_fetcher.FetchConfig
    token: str
    inputs: Path


@dataclass(frozen=True)
class RunArgs:
    scope: Scope
    runs_dir: Path
    base_url: str = JIRA_BASE_URL
    project_key: str = DEFAULT_PROJECT_KEY
    investment_type: str = DEFAULT_INVESTMENT_TYPE
    new_feature_type: str = DEFAULT_NEW_FEATURE_TYPE
    parent_link_field: str = DEFAULT_PARENT_LINK_FIELD
    epic_link_field: str = DEFAULT_EPIC_LINK_FIELD
    open_browser: bool = True
    resume: bool = False


def _print_eta(team_count: int, previous_sprints: int) -> None:
    sprints = previous_sprints + 1
    calls = 1 + team_count * (_REST_CALLS_PER_TEAM_PER_SPRINT * sprints + 1)
    seconds = max(1, int(calls * _REST_MS_PER_CALL / 1000))
    print(
        f"validate-sprint: estimated {calls} REST calls; ~{seconds}s wall time",
        file=sys.stderr,
    )


def _scope_dict(scope: Scope) -> dict:
    return {
        "mode": scope.mode,
        "group_filter": scope.group,
        "team_names": list(scope.team_names),
        "board_ids": [scope.board_id] if scope.board_id else [],
        "max_teams": scope.max_teams,
    }


def _thresholds_dict(args: RunArgs) -> dict:
    return {
        "investment_type": args.investment_type,
        "new_feature_type": args.new_feature_type,
        "parent_link_field": args.parent_link_field,
        "epic_link_field": args.epic_link_field,
        "project_key": args.project_key,
        "jira_base_url": args.base_url,
        "previous_sprints": args.scope.previous_sprints,
    }


def _prepare_dirs(runs_dir: Path) -> tuple[Path, Path]:
    inputs = runs_dir / "inputs"
    out = runs_dir / "out"
    inputs.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    return inputs, out


def _fetch_config(args: RunArgs) -> jira_fetcher.FetchConfig:
    return jira_fetcher.FetchConfig(
        base_url=args.base_url,
        project_key=args.project_key,
        epic_link_field=args.epic_link_field,
        parent_link_field=args.parent_link_field,
    )


def _resolve_boards(args: RunArgs, ctx: _FetchCtx) -> list[dict]:
    sc = args.scope
    raw = jira_fetcher.fetch_boards(ctx.sess, ctx.cfg, sc.board_id, ctx.token)
    return jira_fetcher.filter_boards_to_scope(
        raw, sc.mode, sc.group, sc.team_names, sc.board_id, sc.max_teams
    )


def _unique_keys(items: list[dict], field: str) -> list[str]:
    return sorted({v for i in items if (v := i.get(field))})


def _batch(ctx: _FetchCtx, fn, keys: list[str]) -> list[dict]:
    return fn(ctx.sess, ctx.cfg, keys, ctx.token) if keys else []


def _fetch_one_sprint(ctx: _FetchCtx, sprint_id: str) -> dict:
    issues = jira_fetcher.fetch_issues_for_sprint(
        ctx.sess, ctx.cfg, sprint_id, ctx.token
    )
    epics = _batch(
        ctx, jira_fetcher.fetch_epics_batch, _unique_keys(issues, "epic_key")
    )
    targets = _batch(
        ctx,
        jira_fetcher.fetch_parent_targets_batch,
        _unique_keys(epics, "parent_link"),
    )
    return {"issues": issues, "epics": epics, "parent_link_targets": targets}


def _write_sprint(
    sprint_dir: Path, sprint: dict, payload: dict, board_id: str, base_url: str
) -> None:
    sprint_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "sprint_meta.json": _sprint_meta(sprint, board_id, base_url),
        "issues.json": payload["issues"],
        "epics.json": payload["epics"],
        "parent_link_targets.json": payload["parent_link_targets"],
    }
    for name, data in files.items():
        atomic_write(sprint_dir / name, stable_dumps(data) + "\n")


def _sprint_meta(sprint: dict, board_id: str, base_url: str) -> dict:
    sprint_id = sprint["id"]
    return {
        "sprint_id": sprint_id,
        "sprint_name": sprint["name"],
        "sprint_state": sprint["state"],
        "sprint_url": jira_fetcher.sprint_url(base_url, board_id, sprint_id),
        "start_date": sprint.get("start_date") or "",
        "end_date": sprint.get("end_date") or "",
        "is_current": bool(sprint.get("_is_current")),
        "sprint_status": sprint.get("_status") or "ok",
        "error_message": sprint.get("_error"),
    }


def _resolve_team_sprints(
    ctx: _FetchCtx, board: dict, scope: Scope
) -> tuple[dict | None, list[dict]]:
    raw = jira_fetcher.fetch_sprints_for_board(
        ctx.sess, ctx.cfg, board["id"], ctx.token
    )
    return jira_fetcher.resolve_current_and_previous(
        raw, scope.previous_sprints, scope.sprint_id, scope.sprint_name
    )


def _fetch_team(ctx: _FetchCtx, board: dict, scope: Scope) -> None:
    try:
        current, previous = _resolve_team_sprints(ctx, board, scope)
    except jira_fetcher.FETCH_ERRORS as exc:
        jira_fetcher.log_failure(f"team {board['team']}", exc)
        return
    if current is None:
        _write_team_meta(ctx.inputs / "per_team" / board["id"], "no_sprints", None)
        return
    _fetch_and_write_team(ctx, board, [current, *previous])


def _fetch_and_write_team(ctx: _FetchCtx, board: dict, sprints: list[dict]) -> None:
    team_dir = ctx.inputs / "per_team" / board["id"]
    _write_team_meta(team_dir, "ok", None)
    atomic_write(team_dir / "sprints_index.json", stable_dumps(sprints) + "\n")
    for idx, sprint in enumerate(sprints):
        sprint["_is_current"] = idx == 0
        _fetch_and_write_sprint(ctx, sprint, board["id"], team_dir)


def _safe_fetch_sprint(ctx: _FetchCtx, sprint: dict) -> dict:
    try:
        return _fetch_one_sprint(ctx, sprint["id"])
    except jira_fetcher.FETCH_ERRORS as exc:
        jira_fetcher.log_failure(f"sprint {sprint['id']}", exc)
        sprint["_status"] = "error"
        sprint["_error"] = str(exc)
        return {"issues": [], "epics": [], "parent_link_targets": []}


def _fetch_and_write_sprint(
    ctx: _FetchCtx, sprint: dict, board_id: str, team_dir: Path
) -> None:
    sprint_dir = team_dir / "sprints" / sprint["id"]
    payload = _safe_fetch_sprint(ctx, sprint)
    _write_sprint(sprint_dir, sprint, payload, board_id, ctx.cfg.base_url)


def _write_team_meta(team_dir: Path, status: str, message: str | None) -> None:
    team_dir.mkdir(parents=True, exist_ok=True)
    meta = {"team_status": status, "error_message": message}
    atomic_write(team_dir / "meta.json", stable_dumps(meta) + "\n")


def _fetch_each_team(ctx: _FetchCtx, boards: list[dict], scope: Scope) -> None:
    for i, board in enumerate(boards, 1):
        print(
            f"validate-sprint: [{i}/{len(boards)}] {board['group']}/{board['team']}",
            file=sys.stderr,
        )
        _fetch_team(ctx, board, scope)


def _fetch_inputs(args: RunArgs, inputs: Path) -> None:
    cfg = _fetch_config(args)
    token = jira_fetcher.resolve_token()
    print(f"validate-sprint: connecting to {cfg.base_url}", file=sys.stderr)
    with jira_fetcher.make_session(token) as sess:
        ctx = _FetchCtx(sess=sess, cfg=cfg, token=token, inputs=inputs)
        boards = _resolve_boards(args, ctx)
        if not boards:
            raise LookupError("No scrum boards found in scope.")
        atomic_write(inputs / "boards.json", stable_dumps(boards) + "\n")
        _print_eta(len(boards), args.scope.previous_sprints)
        _fetch_each_team(ctx, boards, args.scope)


def _resume_hit(out: Path) -> bool:
    return all((out / name).is_file() for name in aggregator.OUTPUTS)


def _ensure_inputs_written(inputs: Path) -> None:
    if (inputs / "boards.json").is_file():
        return
    raise RuntimeError(
        f"Fetch finished but boards.json was not written at {inputs}/. "
        "This usually means the Jira fetch raised silently or the run was "
        "interrupted. Re-run validate_sprint.py from scratch."
    )


def _write_run_meta(out: Path, started: datetime) -> None:
    payload = {
        "started_at_utc": started.isoformat().replace("+00:00", "Z"),
        "duration_ms": int((datetime.now(UTC) - started).total_seconds() * 1000),
        "run_uuid": str(uuid4()),
    }
    atomic_write(out / "run_meta.json", stable_dumps(payload) + "\n")


def _open_browser_safely(report_path: Path) -> bool:
    try:
        return webbrowser.open(report_path.resolve().as_uri())
    except (webbrowser.Error, OSError, ValueError) as exc:
        print(f"validate-sprint: could not open browser ({exc})", file=sys.stderr)
        return False


def _emit_banner(out: Path, run: dict, opened: bool) -> None:
    counts = run["counts"]
    cur = counts["current_sprint"]
    teams_total = counts["teams_total"]
    parts = [
        f"{teams_total} team{'' if teams_total == 1 else 's'}",
        f"current + {run['thresholds']['previous_sprints']} previous",
        f"{cur['total']} tickets",
        f"{aggregator.compliance_pct(cur)}% compliant",
        f"{run['trend_summary'].get('regressing', 0)} regressing",
        "opened in browser" if opened else "report ready (browser open suppressed)",
    ]
    body = " · ".join(parts)
    print(
        f"\n### Validate sprint — ready\n{body}\nReport: {out / 'report.html'}",
        file=sys.stderr,
    )


def run(args: RunArgs) -> int:
    inputs, out = _prepare_dirs(args.runs_dir)
    if args.resume and _resume_hit(out):
        print("validate-sprint: --resume hit; outputs unchanged", file=sys.stderr)
        return ExitCode.OK
    started = datetime.now(UTC)
    _fetch_inputs(args, inputs)
    _ensure_inputs_written(inputs)
    run_payload = _compute_and_render(args, inputs, out)
    _write_run_meta(out, started)
    opened = args.open_browser and _open_browser_safely(out / "report.html")
    _emit_banner(out, run_payload, opened)
    return ExitCode.OK


def _compute_and_render(args: RunArgs, inputs: Path, out: Path) -> dict:
    compliance.compute_violations(
        inputs,
        out,
        scope=_scope_dict(args.scope),
        thresholds=_thresholds_dict(args),
        repo_root=SKILL_ROOT,
    )
    html_render.render_html(out / "violations.json", out / "report.html")
    return json.loads((out / "run.json").read_text(encoding="utf-8"))
