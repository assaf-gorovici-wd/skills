import pytest
from _inputs_builder import (
    compliant_epic,
    investment_target,
    jira_url,
    make_contained,
    make_epic,
    make_issue,
    make_sprint,
    make_target,
    make_team,
)
from conftest import RunComplianceFactory, RunOneSprintFactory
from lib import compliance
from lib._constants import BUCKETS, DEFAULT_INVESTMENT_TYPE, DEFAULT_NEW_FEATURE_TYPE
from lib.aggregator import OUTPUTS, classify_trend_direction

_INV = make_target("POI-685", DEFAULT_INVESTMENT_TYPE)
_NF = make_contained("HSDEV-37062", DEFAULT_NEW_FEATURE_TYPE)
_BUG = make_target("POI-999", "Bug")
_DNU_INV = make_target("POI-1", DEFAULT_INVESTMENT_TYPE, summary="DNU - Old initiative")
_DNU_LOWER = make_target("POI-2", DEFAULT_INVESTMENT_TYPE, summary="dnu placeholder")


@pytest.mark.parametrize(
    ("issues", "epics", "targets", "expected"),
    [
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-685", [_NF])],
            [_INV],
            ["compliant"],
            id="compliant",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key=None)], [], [], ["orphan"], id="orphan"
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-999", [_NF])],
            [_BUG],
            ["missing_parent"],
            id="missing_parent",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-685", [])],
            [_INV],
            ["missing_contained"],
            id="missing_contained",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", None, [])],
            [],
            ["missing_parent", "missing_contained"],
            id="double_deficiency",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-1", [_NF])],
            [_DNU_INV],
            ["dnu_initiative"],
            id="dnu_initiative",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-2", [_NF])],
            [_DNU_LOWER],
            ["compliant"],
            id="dnu_is_case_sensitive",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-1", [])],
            [_DNU_INV],
            ["missing_contained", "dnu_initiative"],
            id="dnu_plus_missing_contained",
        ),
        pytest.param(
            [make_issue("HSDEV-1", epic_key="HSDEV-2")],
            [make_epic("HSDEV-2", "POI-3", [_NF])],
            [make_target("POI-3", "Bug", summary="DNU placeholder")],
            ["missing_parent"],
            id="dnu_on_non_investment_is_missing_parent_only",
        ),
    ],
)
def test_ticket_buckets(
    run_one_sprint: RunOneSprintFactory,
    issues: list[dict],
    epics: list[dict],
    targets: list[dict],
    expected: list[str],
) -> None:
    assert run_one_sprint(issues, epics, targets).first_ticket["buckets"] == expected


def test_double_deficiency_counts_in_both_filters(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("A-1", epic_key="HSDEV-2")]
    epics = [make_epic("HSDEV-2", None, [])]
    summary = run_one_sprint(issues, epics, []).first_sprint["summary"]
    assert summary["total"] == 1
    assert summary["missing_parent"] == 1
    assert summary["missing_contained"] == 1


def test_buckets_taxonomy_no_longer_includes_both() -> None:
    assert "both" not in BUCKETS


_SVC_ASSIGNEE = {"name": "svc-hs-defassignee", "display_name": "svc hs-defassignee"}


@pytest.mark.parametrize(
    ("assignee", "estimate_hours", "expected"),
    [
        pytest.param("alice", 8, ["compliant"], id="epic_ok_assigned_estimated"),
        pytest.param(None, 8, ["no_assignee"], id="epic_ok_unassigned"),
        pytest.param(_SVC_ASSIGNEE, 8, ["no_assignee"], id="epic_ok_svc_assignee"),
        pytest.param("alice", 0, ["no_estimate"], id="epic_ok_no_estimate"),
        pytest.param(None, 0, ["no_assignee", "no_estimate"], id="epic_ok_hygiene_gap"),
    ],
)
def test_strict_compliant_requires_hygiene(
    run_one_sprint: RunOneSprintFactory,
    assignee: object,
    estimate_hours: float,
    expected: list[str],
) -> None:
    assignee_value = (
        None
        if assignee is None
        else assignee
        if isinstance(assignee, dict)
        else {"name": assignee, "display_name": assignee.title()}
    )
    issues = [
        make_issue(
            "HSDEV-1",
            epic_key="HSDEV-2",
            assignee=assignee_value,
            original_estimate_hours=estimate_hours,
        )
    ]
    epics = [make_epic("HSDEV-2", "POI-685", [_NF])]
    assert run_one_sprint(issues, epics, [_INV]).first_ticket["buckets"] == expected


def test_orphan_with_hygiene_gap_accumulates_tags(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [
        make_issue("HSDEV-1", epic_key=None, assignee=None, original_estimate_hours=0)
    ]
    buckets = run_one_sprint(issues, [], []).first_ticket["buckets"]
    assert buckets == ["orphan", "no_assignee", "no_estimate"]


def test_epic_broken_plus_hygiene_gap_carries_all_tags(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [
        make_issue(
            "HSDEV-1", epic_key="HSDEV-2", assignee=None, original_estimate_hours=0
        )
    ]
    epics = [make_epic("HSDEV-2", None, [])]
    buckets = run_one_sprint(issues, epics, []).first_ticket["buckets"]
    assert buckets == [
        "missing_parent",
        "missing_contained",
        "no_assignee",
        "no_estimate",
    ]


def test_strict_compliant_has_empty_violations(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("HSDEV-1", epic_key="HSDEV-2")]
    epics = [make_epic("HSDEV-2", "POI-685", [_NF])]
    assert run_one_sprint(issues, epics, [_INV]).first_ticket["violations"] == []


def test_dnu_initiative_emits_violation_and_blocks_compliance(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("HSDEV-1", epic_key="HSDEV-2")]
    epics = [make_epic("HSDEV-2", "POI-1", [_NF])]
    result = run_one_sprint(issues, epics, [_DNU_INV])
    ticket = result.first_ticket
    assert ticket["buckets"] == ["dnu_initiative"]
    assert any("DNU initiative" in v for v in ticket["violations"])
    summary = result.first_sprint["summary"]
    assert summary["compliant"] == 0
    assert summary["dnu_initiative"] == 1


def test_orphan_ticket_emits_orphan_violation(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("HSDEV-1", epic_key=None)]
    violations = run_one_sprint(issues, [], []).first_ticket["violations"]
    assert "Ticket has no Epic Link." in violations


def test_hygiene_gap_emits_specific_violation_messages(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [
        make_issue(
            "HSDEV-1",
            epic_key="HSDEV-2",
            assignee=None,
            original_estimate_hours=0,
        )
    ]
    epics = [make_epic("HSDEV-2", "POI-685", [_NF])]
    violations = run_one_sprint(issues, epics, [_INV]).first_ticket["violations"]
    assert "Ticket has no real assignee." in violations
    assert "Ticket has no Original or Remaining estimate." in violations


def test_violations_combine_epic_and_hygiene_deficiencies(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("HSDEV-1", epic_key="HSDEV-2", assignee=None)]
    epics = [make_epic("HSDEV-2", None, [])]
    violations = run_one_sprint(issues, epics, []).first_ticket["violations"]
    assert any("Parent Link" in v for v in violations)
    assert any("Contains link" in v for v in violations)
    assert "Ticket has no real assignee." in violations


def test_strict_compliant_count_reflects_hygiene(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [
        make_issue("HSDEV-1", epic_key="HSDEV-2"),
        make_issue("HSDEV-2", epic_key="HSDEV-2", assignee=None),
        make_issue("HSDEV-3", epic_key="HSDEV-2", original_estimate_hours=0),
    ]
    epics = [make_epic("HSDEV-2", "POI-685", [_NF])]
    summary = run_one_sprint(issues, epics, [_INV]).first_sprint["summary"]
    assert summary["compliant"] == 1
    assert summary["no_assignee"] == 1
    assert summary["no_estimate"] == 1


def test_epic_in_sprint_without_epics_index_entry_is_orphan(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    epic_as_issue = make_issue("HSDEV-2", issue_type="Epic")
    assert run_one_sprint([epic_as_issue], [], []).first_ticket["buckets"] == ["orphan"]


def test_unknown_parent_target_yields_missing_parent(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("HSDEV-1", epic_key="HSDEV-2")]
    epics = [make_epic("HSDEV-2", "POI-403", [_NF])]
    result = run_one_sprint(issues, epics, [])
    assert result.first_ticket["buckets"] == ["missing_parent"]
    parent_link = result.first_ticket["parent_link"]
    assert parent_link is not None
    assert parent_link["key"] == "POI-403"
    assert parent_link["issue_type"] == "<unknown>"


def test_run_json_shape_is_frozen(run_compliance: RunComplianceFactory) -> None:
    sprint = make_sprint(
        "1",
        "S1",
        is_current=True,
        issues=[make_issue("A-1", epic_key="HSDEV-2")],
        epics=[compliant_epic()],
        targets=[investment_target()],
    )
    run = run_compliance([make_team("1", sprints=[sprint])]).run_json
    expected_keys = {
        "schema_version",
        "scope",
        "thresholds",
        "counts",
        "trend_summary",
        "default_view",
        "outputs",
    }
    assert set(run) == expected_keys
    assert run["schema_version"] == 1
    assert run["default_view"]["group"] == "__all__"
    assert run["outputs"] == list(OUTPUTS)
    current = run["counts"]["current_sprint"]
    assert set(current) >= {
        "total",
        "compliant",
        "orphan",
        "missing_parent",
        "missing_contained",
        "no_assignee",
        "no_estimate",
    }


def test_subtask_walks_to_parent_epic(run_one_sprint: RunOneSprintFactory) -> None:
    result = run_one_sprint(
        [
            make_issue("HSDEV-PARENT", epic_key="HSDEV-2"),
            make_issue("HSDEV-SUB", parent_key="HSDEV-PARENT"),
        ],
        [make_epic("HSDEV-2", "POI-685", [_NF])],
        [_INV],
    )
    sub = next(t for t in result.first_sprint["tickets"] if t["key"] == "HSDEV-SUB")
    assert sub["buckets"] == ["compliant"]


@pytest.mark.parametrize(
    ("trend", "expected"),
    [
        ([], "unknown"),
        ([{"compliance_pct": 80, "is_current": True}], "unknown"),
        (
            [
                {"compliance_pct": 60, "is_current": False},
                {"compliance_pct": 80, "is_current": True},
            ],
            "improving",
        ),
        (
            [
                {"compliance_pct": 90, "is_current": False},
                {"compliance_pct": 70, "is_current": True},
            ],
            "regressing",
        ),
        (
            [
                {"compliance_pct": 80, "is_current": False},
                {"compliance_pct": 77, "is_current": True},
            ],
            "flat",
        ),
    ],
)
def test_classify_trend_direction(trend: list[dict], expected: str) -> None:
    assert classify_trend_direction(trend) == expected


def test_multi_team_status_counts_sum_to_total(
    run_compliance: RunComplianceFactory,
) -> None:
    ok_sprint = make_sprint(
        "1", "S1", is_current=True, issues=[make_issue("A-1", epic_key=None)]
    )
    err_sprint = make_sprint("2", "S2", is_current=True, sprint_status="error")
    teams = [
        make_team("t1", group="G1", team="Alpha", sprints=[ok_sprint]),
        make_team(
            "t2", group="G1", team="Beta", team_status="error", sprints=[err_sprint]
        ),
        make_team("t3", group="G2", team="Gamma", team_status="no_sprints", sprints=[]),
    ]
    counts = run_compliance(teams).run_json["counts"]
    assert counts["teams_total"] == 3
    assert (
        counts["teams_ok"] + counts["teams_error"] + counts["teams_no_sprints"]
        == counts["teams_total"]
    )


@pytest.mark.parametrize(
    ("investment_type", "new_feature_type"),
    [
        pytest.param(DEFAULT_INVESTMENT_TYPE, DEFAULT_NEW_FEATURE_TYPE, id="defaults"),
        pytest.param("Funded Project", "Capability", id="custom"),
    ],
)
def test_violation_messages_use_configured_threshold_types(
    investment_type: str, new_feature_type: str
) -> None:
    msgs = compliance._violations_for(
        parent_ok=False,
        contained_ok=False,
        dnu=False,
        epic={"key": "HSDEV-2"},
        parent_target={"key": "POI-685", "issue_type": "Bug"},
        thresholds={
            "investment_type": investment_type,
            "new_feature_type": new_feature_type,
        },
    )
    joined = " | ".join(msgs)
    assert investment_type in joined
    assert new_feature_type in joined


def test_ticket_epic_and_parent_link_carry_jira_urls(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    ticket = run_one_sprint(
        [make_issue("A-1", epic_key="HSDEV-2")],
        [make_epic("HSDEV-2", "POI-685", [_NF])],
        [_INV],
    ).first_ticket
    assert ticket["url"] == jira_url("A-1")
    assert ticket["epic"]["url"] == jira_url("HSDEV-2")
    assert ticket["parent_link"]["url"] == jira_url("POI-685")
