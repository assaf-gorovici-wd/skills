from collections import Counter

from lib._constants import BUCKETS, SCHEMA_VERSION

_TREND_REGRESSION_DEAD_BAND_PP = 5
TEAM_STATUSES = ("ok", "error", "no_sprints")
DIRECTIONS = ("improving", "regressing", "flat", "unknown")
OUTPUTS = ("report.html", "violations.json", "run.json", "audit.json")


def empty_bucket_counts() -> dict:
    return dict.fromkeys(BUCKETS, 0) | {"total": 0, "no_assignee": 0, "no_estimate": 0}


def aggregate_team(
    team: dict, sprints: list[dict], trend: list[dict], direction: str
) -> dict:
    board = team["board"]
    return {
        "team_id": board["id"],
        "team_name": board["team"],
        "group": board["group"],
        "board_name": board["name"],
        "team_status": team.get("team_status") or "ok",
        "error_message": team.get("error_message"),
        "trend": trend,
        "trend_direction": direction,
        "sprints": sprints,
    }


def compute_trend(sprints: list[dict]) -> list[dict]:
    ok = sorted(
        (s for s in sprints if s.get("sprint_status") == "ok"),
        key=lambda s: (s.get("end_date") or "", int(s["sprint_id"] or 0)),
    )
    return [_trend_entry(s) for s in ok]


def compliance_pct(summary: dict) -> int:
    total = summary.get("total") or 0
    compliant = summary.get("compliant") or 0
    return round(100 * compliant / max(total, 1))


def _trend_entry(sprint: dict) -> dict:
    summary = sprint["summary"]
    total = summary.get("total") or 0
    compliant = summary.get("compliant") or 0
    return {
        "sprint_id": sprint["sprint_id"],
        "sprint_name": sprint["sprint_name"],
        "compliance_pct": compliance_pct(summary),
        "violations": total - compliant,
        "is_current": bool(sprint["is_current"]),
    }


def classify_trend_direction(trend: list[dict]) -> str:
    if len(trend) <= 1 or not trend[-1]["is_current"]:
        return "unknown"
    current = trend[-1]["compliance_pct"]
    prev = trend[:-1]
    prev_avg = sum(e["compliance_pct"] for e in prev) / len(prev)
    if current >= prev_avg:
        return "improving"
    if current < prev_avg - _TREND_REGRESSION_DEAD_BAND_PP:
        return "regressing"
    return "flat"


def aggregate_global_summary(teams: list[dict]) -> dict:
    statuses = Counter(t["team_status"] for t in teams)
    directions = Counter(t["trend_direction"] for t in teams)
    return (
        {"team_count": len(teams)}
        | {f"teams_{s}": statuses[s] for s in TEAM_STATUSES}
        | {f"teams_{d}": directions[d] for d in DIRECTIONS}
        | _current_sprint_totals(teams)
    )


_SUMMARY_KEYS: tuple[str, ...] = ("total", *BUCKETS, "no_assignee", "no_estimate")


def _current_sprint_totals(teams: list[dict]) -> dict:
    summaries = [s["summary"] for t in teams for s in t["sprints"] if s["is_current"]]
    return {
        f"current_sprint_{k}": sum(s.get(k, 0) for s in summaries)
        for k in _SUMMARY_KEYS
    }


DEFAULT_GROUP = "__all__"
_DEFAULT_VIEW = {"group": DEFAULT_GROUP, "team": "__all__", "sprint": "__all__"}


def _count_sprints_by_status(teams: list[dict]) -> tuple[int, int]:
    flat = [s for t in teams for s in t["sprints"]]
    errored = sum(1 for s in flat if s["sprint_status"] == "error")
    return len(flat) - errored, errored


def build_run_json(teams: list[dict], scope: dict, thresholds: dict) -> dict:
    validated, errored = _count_sprints_by_status(teams)
    summary = aggregate_global_summary(teams)
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": scope,
        "thresholds": thresholds,
        "counts": _build_counts(summary, validated, errored),
        "trend_summary": {d: summary[f"teams_{d}"] for d in DIRECTIONS},
        "default_view": dict(_DEFAULT_VIEW),
        "outputs": list(OUTPUTS),
    }


def _build_counts(summary: dict, sprints_validated: int, sprints_errored: int) -> dict:
    return {
        "teams_total": summary["team_count"],
        "teams_ok": summary["teams_ok"],
        "teams_error": summary["teams_error"],
        "teams_no_sprints": summary["teams_no_sprints"],
        "sprints_validated": sprints_validated,
        "sprints_errored": sprints_errored,
        "current_sprint": {k: summary[f"current_sprint_{k}"] for k in _SUMMARY_KEYS},
    }


def build_violations(teams: list[dict]) -> dict:
    teams_sorted = sorted(teams, key=lambda t: (t["group"], t["team_name"]))
    return {
        "schema_version": SCHEMA_VERSION,
        "global_summary": aggregate_global_summary(teams_sorted),
        "teams": teams_sorted,
    }
