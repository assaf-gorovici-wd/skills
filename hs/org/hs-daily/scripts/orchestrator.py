import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from lib import compose, jira_compute, jira_fetcher, windows
from lib._constants import (
    DEFAULT_LOOKBACK_DAYS,
    DEFAULT_SLACK_TOP_N,
    JIRA_BASE_URL,
    SCHEMA_VERSION,
)
from lib.io import atomic_write, load_json, stable_dumps

_OK = 0


@dataclass(frozen=True)
class RunArgs:
    runs_dir: Path
    user: str | None = None
    email: str | None = None
    team: str = ""
    snapshot_date: str = "today"
    lookback: int = DEFAULT_LOOKBACK_DAYS
    slack_top_n: int = DEFAULT_SLACK_TOP_N
    base_url: str = JIRA_BASE_URL
    slack_workspace: str = ""
    print_brief: bool = True


def _prepare_dirs(runs_dir: Path) -> tuple[Path, Path]:
    inputs, out = runs_dir / "inputs", runs_dir / "out"
    inputs.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    return inputs, out


def _slack_user_id(inputs: Path) -> str:
    payload = load_json(inputs / "slack_identity.json", {})
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("user_id") or payload.get("id") or "")


def _fetch_jira(args: RunArgs, window: dict, inputs: Path) -> None:
    token = jira_fetcher.resolve_token()
    cfg = jira_fetcher.FetchConfig(base_url=args.base_url)
    with jira_fetcher.make_session(token) as sess:
        subject_raw, worked, today = jira_fetcher.fetch_all(
            sess, cfg, token, args.user or args.email, window
        )
    subject = jira_compute.normalize_subject(
        subject_raw, slack_user_id=_slack_user_id(inputs), team=args.team
    )
    atomic_write(inputs / "identity.json", stable_dumps(subject) + "\n")
    atomic_write(inputs / "worked_issues.json", stable_dumps(worked) + "\n")
    atomic_write(inputs / "today_issues.json", stable_dumps(today) + "\n")


def _write_run_meta(out_dir: Path, started: datetime, snapshot_date: str) -> None:
    payload = {
        "started_at_utc": started.isoformat().replace("+00:00", "Z"),
        "duration_ms": int((datetime.now(UTC) - started).total_seconds() * 1000),
        "snapshot_date": snapshot_date,
        "schema_version": SCHEMA_VERSION,
        "tool": "hs-daily",
        "run_uuid": str(uuid4()),
    }
    atomic_write(out_dir / "run_meta.json", stable_dumps(payload) + "\n")


def _emit_banner(out_dir: Path, brief: dict) -> None:
    totals = brief["totals"]
    subject = brief["subject"]
    who = subject.get("display_name") or subject.get("name")
    parts = [
        f"{totals['yesterday_count']} done",
        f"{totals['today_count']} planned",
        f"{totals['blockers_count']} blockers",
        f"{totals['slack_count']} slack",
        f"{totals['logged_hours']:g}h logged",
    ]
    print(
        f"\n### Daily — {who} · {brief['window']['snapshot_date']}\n"
        f"{' · '.join(parts)}\nStand-up: {out_dir / 'standup.md'}",
        file=sys.stderr,
    )


def _finalize(out_dir: Path, brief: dict, *, print_brief: bool) -> int:
    if print_brief:
        sys.stdout.write((out_dir / "standup.md").read_text(encoding="utf-8"))
    _emit_banner(out_dir, brief)
    return _OK


def run(args: RunArgs) -> int:
    inputs, out = _prepare_dirs(args.runs_dir)
    started = datetime.now(UTC)
    snapshot_date = windows.resolve_snapshot_date(args.snapshot_date, started.date())
    window = windows.resolve_window(snapshot_date, args.lookback)
    _fetch_jira(args, window, inputs)
    brief = compose.compute_brief(
        inputs,
        out,
        window=window,
        slack_top_n=args.slack_top_n,
        slack_workspace=args.slack_workspace,
    )
    _write_run_meta(out, started, snapshot_date)
    return _finalize(out, brief, print_brief=args.print_brief)
