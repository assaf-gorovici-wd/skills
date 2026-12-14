"""Tests for the Assignee dropdown filter (frontmatter chain Group→Team→Sprint→Assignee).

Covers:
- _assignees_by_team builder: excludes svc-hs-defassignee, dedupes across sprints,
  builds a sorted "__all__" union bucket.
- Row data-assignee-key attribute correctly carries the assignee.name.
- HTML report exposes the assignee-filter <select> and the assignees_by_team
  payload in filter-options-data JSON.
- Capacity rows also expose data-assignee-key so the assignee filter slices them too.
- AssigneeMatch JS predicate is present and AND-composed into tallyRow.
"""

from __future__ import annotations

import json
import re

from _inputs_builder import make_issue, make_sprint, make_team
from conftest import RunRenderFactory
from lib import html_render


def _filter_data(html: str) -> dict:
    m = re.search(r'id="filter-options-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None
    return json.loads(m.group(1))


def test_assignees_by_team_excludes_synthetic_default_assignee() -> None:
    alice = {"name": "alice", "display_name": "Alice Example"}
    svc = {"name": "svc-hs-defassignee", "display_name": "svc hs-defassignee"}
    team = {
        "team_id": "1",
        "sprints": [
            {
                "tickets": [
                    {"assignee": alice},
                    {"assignee": svc},
                    {"assignee": None},
                ],
            }
        ],
    }
    out = html_render._assignees_by_team([team])
    values = [opt["value"] for opt in out["1"]]
    assert values == ["__all__", "alice"]
    assert "svc-hs-defassignee" not in values


def test_assignees_by_team_dedupes_across_sprints_within_a_team() -> None:
    alice = {"name": "alice", "display_name": "Alice Example"}
    team = {
        "team_id": "1",
        "sprints": [
            {"tickets": [{"assignee": alice}]},
            {"tickets": [{"assignee": alice}, {"assignee": alice}]},
        ],
    }
    out = html_render._assignees_by_team([team])
    assert [opt["value"] for opt in out["1"]] == ["__all__", "alice"]


def test_assignees_by_team_sorts_case_insensitively_by_display_name() -> None:
    a = {"name": "z.alice", "display_name": "alice"}
    b = {"name": "a.bob", "display_name": "Bob"}
    c = {"name": "m.carol", "display_name": "carol"}
    team = {
        "team_id": "1",
        "sprints": [{"tickets": [{"assignee": x} for x in (b, c, a)]}],
    }
    out = html_render._assignees_by_team([team])
    labels = [opt["label"] for opt in out["1"]]
    assert labels == ["All assignees", "alice", "Bob", "carol"]


def test_assignees_by_team_all_bucket_is_sorted_union_across_teams() -> None:
    a = {"name": "a.user", "display_name": "Anna"}
    b = {"name": "b.user", "display_name": "Beth"}
    c = {"name": "c.user", "display_name": "Cara"}
    teams = [
        {"team_id": "1", "sprints": [{"tickets": [{"assignee": a}, {"assignee": b}]}]},
        {"team_id": "2", "sprints": [{"tickets": [{"assignee": b}, {"assignee": c}]}]},
    ]
    out = html_render._assignees_by_team(teams)
    union_values = [opt["value"] for opt in out["__all__"]]
    assert union_values == ["__all__", "a.user", "b.user", "c.user"]
    assert [opt["value"] for opt in out["1"]] == ["__all__", "a.user", "b.user"]
    assert [opt["value"] for opt in out["2"]] == ["__all__", "b.user", "c.user"]


def test_ticket_row_carries_data_assignee_key(run_render: RunRenderFactory) -> None:
    alice = {"name": "alice", "display_name": "Alice"}
    bob = {"name": "bob", "display_name": "Bob"}
    issues = [
        make_issue("A-1", epic_key=None, assignee=alice),
        make_issue("A-2", epic_key=None, assignee=bob),
        make_issue("A-3", epic_key=None, assignee=None),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert 'data-assignee-key="alice"' in html
    assert 'data-assignee-key="bob"' in html
    assert html.count('data-assignee-key=""') >= 1


def test_filter_options_includes_assignees_by_team(
    run_render: RunRenderFactory,
) -> None:
    alice = {"name": "alice", "display_name": "Alice"}
    bob = {"name": "bob", "display_name": "Bob"}
    teams = [
        make_team(
            "11",
            group="Platform",
            team="Alpha",
            sprints=[
                make_sprint(
                    "1",
                    "S1",
                    is_current=True,
                    issues=[make_issue("A-1", assignee=alice)],
                )
            ],
        ),
        make_team(
            "22",
            group="Core",
            team="Beta",
            sprints=[
                make_sprint(
                    "2",
                    "S2",
                    is_current=True,
                    issues=[make_issue("B-1", assignee=bob)],
                )
            ],
        ),
    ]
    payload = _filter_data(run_render(teams).html)
    assert "assignees_by_team" in payload
    assert [o["value"] for o in payload["assignees_by_team"]["11"]] == [
        "__all__",
        "alice",
    ]
    assert [o["value"] for o in payload["assignees_by_team"]["22"]] == [
        "__all__",
        "bob",
    ]
    assert [o["value"] for o in payload["assignees_by_team"]["__all__"]] == [
        "__all__",
        "alice",
        "bob",
    ]


def test_html_has_assignee_filter_select_and_default_option(
    run_render: RunRenderFactory,
) -> None:
    alice = {"name": "alice", "display_name": "Alice"}
    sprint = make_sprint(
        "1", "S1", is_current=True, issues=[make_issue("A-1", assignee=alice)]
    )
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert 'id="assignee-filter"' in html
    assert '<option value="__all__">All assignees</option>' in html


def test_capacity_row_carries_data_assignee_key(run_render: RunRenderFactory) -> None:
    alice = {"name": "alice", "display_name": "Alice"}
    issues = [
        make_issue("A-1", epic_key=None, assignee=alice, remaining_estimate_hours=60),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert 'class="capacity-row"' in html
    assert 'data-assignee-key="alice"' in html


def test_assignee_match_js_is_and_composed_into_tallyrow(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[make_issue("A-1")])
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert "function assigneeMatch" in html
    assert "rowInScope(tr, g, t, s) && assigneeMatch(tr, a)" in html
    assert "applyCapacityScope(g, t, s, a)" in html


def test_assignee_dropdown_rebuilds_dynamically_from_visible_rows(
    run_render: RunRenderFactory,
) -> None:
    """Dropdown must repopulate from current Group/Team/Sprint scope on every
    applyFilters() so picking a sprint shrinks the picker to that sprint's
    assignees only (not the whole team's historical roster).
    """
    sprint = make_sprint("1", "S1", is_current=True, issues=[make_issue("A-1")])
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert "function buildAssigneeOptionsForScope" in html
    assert "function refreshAssigneeOptions" in html
    # called inside applyFilters before reading assigneeSel.value;
    # signature accepts an optional `desired` so readHash can hand the
    # URL-hash assignee value down through one applyFilters() pass
    assert "refreshAssigneeOptions(g, t, s," in html
    assert "applyFilters({ desiredAssignee: params.assignee })" in html


def test_assignee_dropdown_is_independent_of_chip_and_hygiene_filters(
    run_render: RunRenderFactory,
) -> None:
    """The picker must scope by Group/Team/Sprint only; toggling a bucket chip
    or hygiene toggle must not shrink the dropdown (you should still see
    everyone in scope so you can pivot to their compliant view).
    """
    sprint = make_sprint("1", "S1", is_current=True, issues=[make_issue("A-1")])
    html = run_render([make_team("1", sprints=[sprint])]).html
    body = html.split("function buildAssigneeOptionsForScope", 1)[1].split("}\n", 1)[0]
    assert "rowInScope" in body
    assert "bucketMatch" not in body
    assert "rowFilterMatch" not in body
    assert "activeBuckets" not in body


def test_assignee_labels_lookup_initialized_from_payload(
    run_render: RunRenderFactory,
) -> None:
    """ASSIGNEE_LABELS must be derived once from assignees_by_team so the
    rebuilt dropdown can resolve username -> display label without re-scanning
    rows on every refresh.
    """
    sprint = make_sprint("1", "S1", is_current=True, issues=[make_issue("A-1")])
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert "var ASSIGNEE_LABELS" in html
    assert "data.assignees_by_team" in html
