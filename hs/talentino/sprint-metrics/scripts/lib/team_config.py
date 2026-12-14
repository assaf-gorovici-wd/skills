"""Team defaults for the sprint metrics report.

Every value the report needs beyond the sprint itself -- labels, targets,
statuses, issue types, board -- lives in ``config/teams.json`` so a team runs
the skill with no arguments. Resolution order is:

    config defaults  ->  the team's entry  ->  CLI overrides
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TEAMS_FILE = Path(__file__).resolve().parents[2] / "config" / "teams.json"

_LIST_KEYS = (
    "placeholder_labels",
    "goal_labels",
    "goal_label_all_tokens",
    "done_statuses",
    "tracked_statuses",
    "cycle_start_statuses",
    "active_status_keywords",
    "blocked_statuses",
    "bug_types",
    "story_types",
    "task_types",
)
_SCALAR_KEYS = (
    "display_name",
    "project_key",
    "jira_base_url",
    "board_id",
    "board_query",
    "sprint_name_prefix",
    "initial_status",
)
_TARGET_KEYS = (
    "breakdown_hours",
    "cycle_time_days",
    "velocity_pct",
    "sprint_goal_pct",
)
# Keys that describe the entry itself rather than a report parameter.
_META_KEYS = ("aliases",)


@dataclass(frozen=True)
class Targets:
    """Green/red thresholds for the four headline metrics."""

    breakdown_hours: float
    cycle_time_days: float
    velocity_pct: tuple[float, float]
    sprint_goal_pct: float

    @property
    def breakdown_label(self) -> str:
        return f"<{_num(self.breakdown_hours)}h"

    @property
    def cycle_time_label(self) -> str:
        return f"<{_num(self.cycle_time_days)}d"

    @property
    def velocity_label(self) -> str:
        low, high = self.velocity_pct
        return f"{_num(low)}-{_num(high)}%"

    @property
    def sprint_goal_label(self) -> str:
        return f"{_num(self.sprint_goal_pct)}%"


@dataclass(frozen=True)
class TeamConfig:
    """Fully resolved parameters for one report run."""

    key: str
    display_name: str
    project_key: str
    jira_base_url: str
    board_id: str | None
    board_query: str | None
    sprint_name_prefix: str | None
    placeholder_labels: tuple[str, ...]
    goal_labels: tuple[str, ...]
    goal_label_all_tokens: tuple[str, ...]
    done_statuses: tuple[str, ...]
    initial_status: str
    tracked_statuses: tuple[str, ...]
    cycle_start_statuses: tuple[str, ...]
    active_status_keywords: tuple[str, ...]
    blocked_statuses: tuple[str, ...]
    bug_types: tuple[str, ...]
    story_types: tuple[str, ...]
    task_types: tuple[str, ...]
    targets: Targets

    def is_placeholder(self, labels: Iterable[str]) -> bool:
        wanted = {label.lower() for label in self.placeholder_labels}
        return any((label or "").lower() in wanted for label in labels)

    def is_goal(self, labels: Iterable[str]) -> bool:
        """A goal label is either an exact match or one carrying all tokens.

        ``goal_label_all_tokens`` keeps the original behaviour, where any label
        containing both "sprint" and "goal" counts -- so ``sprint-goal``,
        ``sprint_goal`` and ``Sprint Goal`` all resolve without listing each.
        """
        exact = {label.lower() for label in self.goal_labels}
        tokens = [token.lower() for token in self.goal_label_all_tokens]
        for raw in labels:
            label = (raw or "").lower()
            if label in exact:
                return True
            if tokens and all(token in label for token in tokens):
                return True
        return False

    def is_done(self, status: str) -> bool:
        return status in self.done_statuses

    def is_blocked(self, status: str) -> bool:
        return status in self.blocked_statuses

    def is_initial(self, status: str) -> bool:
        return status == self.initial_status

    def is_active(self, status: str) -> bool:
        return any(keyword in status for keyword in self.active_status_keywords)

    def type_kind(self, issue_type: str) -> str:
        if issue_type in self.bug_types:
            return "bug"
        if issue_type in self.story_types:
            return "story"
        return "task"

    def browse_url(self, key: str) -> str:
        return f"{self.jira_base_url.rstrip('/')}/browse/{key}"

    def as_entry(self) -> dict[str, Any]:
        """The teams.json entry that reproduces this run."""
        entry: dict[str, Any] = {"display_name": self.display_name}
        for name in _SCALAR_KEYS:
            if name == "display_name":
                continue
            value = getattr(self, name)
            if value is not None:
                entry[name] = value
        for name in _LIST_KEYS:
            entry[name] = list(getattr(self, name))
        entry["targets"] = {
            "breakdown_hours": self.targets.breakdown_hours,
            "cycle_time_days": self.targets.cycle_time_days,
            "velocity_pct": list(self.targets.velocity_pct),
            "sprint_goal_pct": self.targets.sprint_goal_pct,
        }
        return entry


def _num(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def load_teams_file(path: Path | str | None = None) -> dict[str, Any]:
    resolved = Path(path) if path else TEAMS_FILE
    if not resolved.is_file():
        raise FileNotFoundError(f"teams config not found: {resolved}")
    try:
        doc = json.loads(resolved.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{resolved} is not valid JSON: {exc}") from exc
    if not isinstance(doc.get("defaults"), dict):
        raise ValueError(f"{resolved} is missing a 'defaults' object")
    if not isinstance(doc.get("teams"), dict):
        raise ValueError(f"{resolved} is missing a 'teams' object")
    return doc


def list_teams(doc: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [
        {
            "key": key,
            "display_name": entry.get("display_name") or key,
            "aliases": list(entry.get("aliases") or ()),
        }
        for key, entry in doc["teams"].items()
    ]
    return sorted(rows, key=lambda row: row["key"])


def resolve_team_key(doc: dict[str, Any], requested: str) -> str | None:
    """Map a user-supplied team name onto a teams.json key.

    Returns ``None`` when nothing matches, so the caller can decide between a
    hard error and an ad-hoc run built purely from CLI overrides.
    """
    wanted = (requested or "").strip().lower()
    if not wanted:
        return None
    for key, entry in doc["teams"].items():
        candidates = {key.lower(), str(entry.get("display_name") or "").lower()}
        candidates.update(str(alias).lower() for alias in entry.get("aliases") or ())
        candidates.discard("")
        if wanted in candidates:
            return key
    return None


def _as_tuple(value: Any, name: str) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ValueError(f"{name} must be a list of strings, got {value!r}")
    return tuple(str(item) for item in value)


def _build_targets(raw: Any) -> Targets:
    if not isinstance(raw, dict):
        raise ValueError(f"targets must be an object, got {raw!r}")
    missing = [key for key in _TARGET_KEYS if key not in raw]
    if missing:
        raise ValueError(f"targets is missing {', '.join(missing)}")
    velocity = raw["velocity_pct"]
    if isinstance(velocity, str) or not isinstance(velocity, Sequence):
        raise ValueError(f"targets.velocity_pct must be [min, max], got {velocity!r}")
    if len(velocity) != 2:
        raise ValueError(f"targets.velocity_pct must be [min, max], got {velocity!r}")
    return Targets(
        breakdown_hours=float(raw["breakdown_hours"]),
        cycle_time_days=float(raw["cycle_time_days"]),
        velocity_pct=(float(velocity[0]), float(velocity[1])),
        sprint_goal_pct=float(raw["sprint_goal_pct"]),
    )


def _merge_layer(merged: dict[str, Any], layer: dict[str, Any]) -> None:
    for name, value in layer.items():
        if value is None or name in _META_KEYS:
            continue
        if name == "targets":
            targets = dict(merged.get("targets") or {})
            targets.update({k: v for k, v in dict(value).items() if v is not None})
            merged["targets"] = targets
            continue
        merged[name] = value


def build_config(
    doc: dict[str, Any],
    team_key: str | None,
    overrides: dict[str, Any] | None = None,
    *,
    fallback_key: str = "custom",
) -> TeamConfig:
    merged: dict[str, Any] = {}
    _merge_layer(merged, doc["defaults"])
    if team_key:
        entry = doc["teams"].get(team_key)
        if entry is None:
            raise LookupError(f"unknown team key: {team_key}")
        _merge_layer(merged, entry)
    _merge_layer(merged, overrides or {})

    key = team_key or fallback_key
    display_name = merged.get("display_name") or key
    board_id = merged.get("board_id")
    return TeamConfig(
        key=key,
        display_name=str(display_name),
        project_key=str(merged.get("project_key") or "HSDEV"),
        jira_base_url=str(merged.get("jira_base_url") or "https://jira2.workday.com"),
        board_id=str(board_id) if board_id else None,
        board_query=merged.get("board_query") or None,
        sprint_name_prefix=merged.get("sprint_name_prefix") or None,
        placeholder_labels=_as_tuple(
            merged.get("placeholder_labels", ()), "placeholder_labels"
        ),
        goal_labels=_as_tuple(merged.get("goal_labels", ()), "goal_labels"),
        goal_label_all_tokens=_as_tuple(
            merged.get("goal_label_all_tokens", ()), "goal_label_all_tokens"
        ),
        done_statuses=_as_tuple(merged.get("done_statuses", ()), "done_statuses"),
        initial_status=str(merged.get("initial_status") or "Open"),
        tracked_statuses=_as_tuple(
            merged.get("tracked_statuses", ()), "tracked_statuses"
        ),
        cycle_start_statuses=_as_tuple(
            merged.get("cycle_start_statuses", ()), "cycle_start_statuses"
        ),
        active_status_keywords=_as_tuple(
            merged.get("active_status_keywords", ()), "active_status_keywords"
        ),
        blocked_statuses=_as_tuple(
            merged.get("blocked_statuses", ()), "blocked_statuses"
        ),
        bug_types=_as_tuple(merged.get("bug_types", ()), "bug_types"),
        story_types=_as_tuple(merged.get("story_types", ()), "story_types"),
        task_types=_as_tuple(merged.get("task_types", ()), "task_types"),
        targets=_build_targets(merged.get("targets")),
    )


def known_team_names(doc: dict[str, Any]) -> str:
    return ", ".join(row["key"] for row in list_teams(doc)) or "(none)"
