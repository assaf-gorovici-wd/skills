"""Team defaults, alias resolution and CLI override merging.

These use the synthetic ``acme`` team from conftest, not any real committed
team -- the merge algorithm should behave identically no matter whose labels
and targets are in play. ``TestRealTeamsFile`` is the only place that reads
the actual ``config/teams.json``, and it only checks that the file still
parses; it does not assert on any team's specific business values.
"""

from __future__ import annotations

import json

import pytest
from lib.team_config import (
    build_config,
    known_team_names,
    list_teams,
    load_teams_file,
    resolve_team_key,
)


def test_sample_entry_carries_the_committed_defaults(sample_cfg):
    assert sample_cfg.key == "acme"
    assert sample_cfg.display_name == "Acme Squad"
    assert sample_cfg.project_key == "DEMO"
    assert sample_cfg.jira_base_url == "https://jira2.workday.com"
    assert sample_cfg.board_query == "AcmeBoard"
    assert sample_cfg.sprint_name_prefix == "Acme/"
    assert sample_cfg.placeholder_labels == ("placeholder",)
    assert sample_cfg.goal_label_all_tokens == ("sprint", "goal")
    assert sample_cfg.done_statuses == ("Done", "Closed", "Resolved")
    assert sample_cfg.tracked_statuses == ("Open", "In Progress", "In Review", "QA")
    assert sample_cfg.cycle_start_statuses == ("In Progress",)
    assert sample_cfg.bug_types == ("Bug",)
    assert sample_cfg.task_types == ("Task", "Story")


def test_sample_targets_carry_the_committed_defaults(sample_cfg):
    targets = sample_cfg.targets
    assert targets.breakdown_hours == 20
    assert targets.cycle_time_days == 4
    assert targets.velocity_pct == (80, 100)
    assert targets.sprint_goal_pct == 90
    assert targets.breakdown_label == "<20h"
    assert targets.cycle_time_label == "<4d"
    assert targets.velocity_label == "80-100%"
    assert targets.sprint_goal_label == "90%"


@pytest.mark.parametrize(
    "requested",
    ["acme", "Acme", "acme-squad", "Acme Squad", "acme squad"],
)
def test_team_resolves_from_key_display_name_or_alias(sample_teams_doc, requested):
    assert resolve_team_key(sample_teams_doc, requested) == "acme"


@pytest.mark.parametrize("requested", ["", "  ", "no-such-team"])
def test_unknown_team_resolves_to_none(sample_teams_doc, requested):
    assert resolve_team_key(sample_teams_doc, requested) is None


def test_list_teams_and_known_names(sample_teams_doc):
    rows = list_teams(sample_teams_doc)
    assert {row["key"] for row in rows} == {"acme"}
    assert "acme" in known_team_names(sample_teams_doc)


def test_overrides_win_over_the_team_entry(sample_teams_doc):
    cfg = build_config(
        sample_teams_doc,
        "acme",
        {"display_name": "Other Team", "board_id": 12345, "goal_labels": ["goal"]},
    )
    assert cfg.display_name == "Other Team"
    assert cfg.board_id == "12345"
    assert cfg.goal_labels == ("goal",)
    # untouched keys still come from the entry
    assert cfg.sprint_name_prefix == "Acme/"


def test_target_overrides_merge_key_by_key(sample_teams_doc):
    cfg = build_config(sample_teams_doc, "acme", {"targets": {"cycle_time_days": 5}})
    assert cfg.targets.cycle_time_days == 5
    assert cfg.targets.breakdown_hours == 20


def test_none_overrides_are_ignored(sample_teams_doc):
    cfg = build_config(
        sample_teams_doc, "acme", {"display_name": None, "board_id": None}
    )
    assert cfg.display_name == "Acme Squad"
    assert cfg.board_query == "AcmeBoard"


def test_ad_hoc_team_needs_no_entry(sample_teams_doc):
    cfg = build_config(
        sample_teams_doc,
        None,
        {"display_name": "HS - Platform - Stream", "board_id": "143459"},
        fallback_key="stream",
    )
    assert cfg.key == "stream"
    assert cfg.display_name == "HS - Platform - Stream"
    assert cfg.board_id == "143459"
    # defaults still apply
    assert cfg.done_statuses == ("Done", "Closed", "Resolved")


def test_unknown_team_key_raises(sample_teams_doc):
    with pytest.raises(LookupError, match="unknown team key"):
        build_config(sample_teams_doc, "nope")


def test_as_entry_round_trips_through_build_config(sample_teams_doc, sample_cfg):
    entry = sample_cfg.as_entry()
    doc = {"defaults": sample_teams_doc["defaults"], "teams": {"copy": entry}}
    rebuilt = build_config(doc, "copy")
    assert rebuilt.as_entry() == entry


def test_helper_predicates(sample_cfg):
    assert sample_cfg.is_done("Done") is True
    assert sample_cfg.is_done("In Progress") is False
    assert sample_cfg.is_blocked("Blocked") is True
    assert sample_cfg.is_initial("Open") is True
    assert sample_cfg.is_active("In Review") is True
    assert sample_cfg.is_active("Open") is False
    assert sample_cfg.is_placeholder(["PlaceHolder"]) is True
    assert sample_cfg.is_goal(["Sprint Goal"]) is True
    assert sample_cfg.is_goal(["tech-debt"]) is False
    assert sample_cfg.type_kind("Bug") == "bug"
    assert sample_cfg.type_kind("Story") == "story"
    assert sample_cfg.type_kind("Sub-task") == "task"
    assert sample_cfg.browse_url("HSDEV-1").endswith("/browse/HSDEV-1")


def test_missing_teams_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_teams_file(tmp_path / "nope.json")


def test_malformed_teams_file_raises(tmp_path):
    path = tmp_path / "teams.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_teams_file(path)

    path.write_text(json.dumps({"teams": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="'defaults'"):
        load_teams_file(path)

    path.write_text(json.dumps({"defaults": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="'teams'"):
        load_teams_file(path)


def test_bad_override_shapes_are_rejected(sample_teams_doc):
    with pytest.raises(ValueError, match="done_statuses must be a list"):
        build_config(sample_teams_doc, "acme", {"done_statuses": "Done"})
    with pytest.raises(ValueError, match="velocity_pct"):
        build_config(sample_teams_doc, "acme", {"targets": {"velocity_pct": [90]}})


class TestRealTeamsFile:
    """The only place that touches the actual committed config/teams.json.

    These check that the shipped file still parses and that every team in it
    builds a valid config -- not what any team's specific numbers are. Do not
    add assertions on a real team's labels, targets or statuses here; put
    behavioral coverage on the synthetic ``acme`` team above instead.
    """

    def test_it_parses_and_has_at_least_one_team(self, real_teams_doc):
        assert isinstance(real_teams_doc["defaults"], dict)
        assert real_teams_doc["teams"]

    def test_every_committed_team_builds_a_valid_config(self, real_teams_doc):
        for key in real_teams_doc["teams"]:
            cfg = build_config(real_teams_doc, key)
            assert cfg.key == key
            assert cfg.display_name
