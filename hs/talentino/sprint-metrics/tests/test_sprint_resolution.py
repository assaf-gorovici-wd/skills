"""Board-API sprint resolution, including the previous-sprint comparison."""

from __future__ import annotations

import pytest
from lib.jira_fetcher import (
    filter_sprints_by_prefix,
    pick_current_sprint,
    pick_previous_sprint,
    resolve_current_and_previous,
)


def _sprint(sprint_id, name, state, start, end):
    return {
        "id": sprint_id,
        "name": name,
        "state": state,
        "start_date": start,
        "end_date": end,
    }


# Real Talentino dates: each sprint ends after its successor has started.
SPRINTS = [
    _sprint("144776", "Core-Talentino/26/Jun/2", "closed", "2026-06-22", "2026-07-06"),
    _sprint("144778", "Core-Talentino/26/Jul/1", "closed", "2026-07-06", "2026-07-20"),
    _sprint("146760", "Core-Talentino/26/Jul/2", "closed", "2026-07-20", "2026-08-03"),
    _sprint("147572", "Core-Talentino/26/Aug/1", "active", "2026-08-03", "2026-08-17"),
]


def test_current_sprint_is_the_active_one():
    assert pick_current_sprint(SPRINTS)["name"] == "Core-Talentino/26/Aug/1"


def test_current_falls_back_to_the_latest_closed_sprint():
    closed = [s for s in SPRINTS if s["state"] == "closed"]
    assert pick_current_sprint(closed)["name"] == "Core-Talentino/26/Jul/2"


def test_no_sprints_resolves_to_none():
    assert pick_current_sprint([]) is None
    assert pick_previous_sprint(SPRINTS, None) is None


def test_previous_sprint_ignores_overlapping_boundaries():
    current = SPRINTS[2]  # Jul/2 starts before Jul/1 has ended
    assert pick_previous_sprint(SPRINTS, current)["name"] == "Core-Talentino/26/Jul/1"


def test_oldest_sprint_has_no_previous():
    assert pick_previous_sprint(SPRINTS, SPRINTS[0]) is None


def test_resolve_by_sprint_id():
    current, previous = resolve_current_and_previous(SPRINTS, sprint_id="146760")
    assert current["name"] == "Core-Talentino/26/Jul/2"
    assert previous["name"] == "Core-Talentino/26/Jul/1"


def test_resolve_by_exact_and_partial_name():
    current, _ = resolve_current_and_previous(
        SPRINTS, sprint_name="Core-Talentino/26/Jul/1"
    )
    assert current["id"] == "144778"
    current, _ = resolve_current_and_previous(SPRINTS, sprint_name="26/Aug/1")
    assert current["id"] == "147572"


def test_resolve_defaults_to_active_and_its_predecessor():
    current, previous = resolve_current_and_previous(SPRINTS)
    assert current["name"] == "Core-Talentino/26/Aug/1"
    assert previous["name"] == "Core-Talentino/26/Jul/2"


@pytest.mark.parametrize(
    ("wanted", "message"),
    [
        ("Core-Talentino/26", "matches several sprints"),
        ("Nope/1", "is not on this board"),
    ],
)
def test_ambiguous_or_missing_sprint_names_raise(wanted, message):
    with pytest.raises(LookupError, match=message):
        resolve_current_and_previous(SPRINTS, sprint_name=wanted)


def test_unknown_sprint_id_raises():
    with pytest.raises(LookupError, match="is not on this board"):
        resolve_current_and_previous(SPRINTS, sprint_id="999")


def test_prefix_filter_keeps_only_the_team_sprints():
    mixed = [*SPRINTS, _sprint("9", "Other-Team/26/Aug/1", "active", "", "2026-08-17")]
    kept = filter_sprints_by_prefix(mixed, "Core-Talentino/")
    assert all(s["name"].startswith("Core-Talentino/") for s in kept)
    assert len(kept) == len(SPRINTS)


def test_prefix_that_matches_nothing_falls_back_to_every_sprint():
    assert filter_sprints_by_prefix(SPRINTS, "Nope/") == SPRINTS
    assert filter_sprints_by_prefix(SPRINTS, None) == SPRINTS
