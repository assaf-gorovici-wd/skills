import hashlib
import json
import re
from pathlib import Path

import pytest
from _inputs_builder import (
    compliant_epic,
    investment_target,
    make_epic,
    make_issue,
    make_sprint,
    make_team,
    write_inputs,
)
from conftest import RenderResult, RunOneSprintFactory, RunRenderFactory
from lib import compliance, html_render, stable_json
from lib._constants import BUCKETS
from lib.aggregator import OUTPUTS

_FORBIDDEN_JS = ("eval(", "Function(", "fetch(", "XMLHttpRequest", "document.write")
_REQUIRED_FILTER_KEYS = frozenset(
    {"groups", "default_group", "teams_by_group", "sprints_by_team", "team_groups"}
)


def _golden_inputs(tmp_path: Path) -> Path:
    epic, inv = compliant_epic(), investment_target()
    issues = [
        make_issue("A-1", epic_key="HSDEV-2"),
        make_issue("A-2", epic_key=None),
    ]
    sprint = make_sprint(
        "1", "S1", is_current=True, issues=issues, epics=[epic], targets=[inv]
    )
    team = make_team("1", group="Platform", team="Alpha", sprints=[sprint])
    inputs = tmp_path / "inputs"
    write_inputs(inputs, [team])
    return inputs


def _compute_and_render(inputs: Path, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    compliance.compute_violations(inputs, out_dir, repo_root=inputs.parent)
    html_render.render_html(out_dir / "violations.json", out_dir / "report.html")
    return out_dir


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="session")
def golden(tmp_path_factory: pytest.TempPathFactory) -> RenderResult:
    base = tmp_path_factory.mktemp("golden_run")
    out_dir = _compute_and_render(_golden_inputs(base), base / "out")
    return RenderResult(out_dir=out_dir)


def test_report_html_byte_identical(tmp_path: Path) -> None:
    inputs = _golden_inputs(tmp_path)
    a = _compute_and_render(inputs, tmp_path / "a")
    b = _compute_and_render(inputs, tmp_path / "b")
    for name in OUTPUTS:
        assert _sha256(a / name) == _sha256(b / name), name


def test_html_has_no_external_assets(golden: RenderResult) -> None:
    for needle in (b"<script src=", b"<link ", b"@import", b"datetime.now"):
        assert needle not in golden.html_bytes, needle
    assert b'<meta charset="utf-8"' in golden.html_bytes


def test_html_inline_scripts_have_no_dangerous_calls(golden: RenderResult) -> None:
    bodies = re.findall(
        r'<script(?![^>]*type="application/json")[^>]*>(.*?)</script>',
        golden.html,
        re.DOTALL,
    )
    for body in bodies:
        for needle in _FORBIDDEN_JS:
            assert needle not in body, (needle, body[:100])


def test_html_inline_json_data_has_required_keys(golden: RenderResult) -> None:
    m = re.search(
        r'id="filter-options-data"[^>]*>(.*?)</script>', golden.html, re.DOTALL
    )
    assert m is not None
    data = json.loads(m.group(1))
    assert _REQUIRED_FILTER_KEYS <= set(data)
    assert data["default_group"] == "Platform"


def test_default_group_is_all_for_multi_group_reports(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[], epics=[], targets=[])
    teams = [
        make_team("1", group="Platform", team="Alpha", sprints=[sprint]),
        make_team("2", group="Core", team="Beta", sprints=[sprint]),
    ]
    html = run_render(teams).html
    m = re.search(r'id="filter-options-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None
    data = json.loads(m.group(1))
    assert data["default_group"] == "__all__"


def test_default_group_is_single_group_when_only_one_real_group(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[], epics=[], targets=[])
    teams = [make_team("1", group="Platform", team="Alpha", sprints=[sprint])]
    html = run_render(teams).html
    m = re.search(r'id="filter-options-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None
    data = json.loads(m.group(1))
    assert data["default_group"] == "Platform"


def _filter_data(html: str) -> dict:
    m = re.search(r'id="filter-options-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None
    return json.loads(m.group(1))


def test_group_scope_locks_dropdowns_and_drops_all_groups_option(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[], epics=[], targets=[])
    teams = [
        make_team("1", group="Platform", team="Alpha", sprints=[sprint]),
        make_team("2", group="Platform", team="Beta", sprints=[sprint]),
    ]
    html = run_render(teams, scope={"mode": "group", "group_filter": "Platform"}).html
    data = _filter_data(html)
    assert data["groups"] == ["Platform"]
    assert data["lock_group"] is True
    assert data["lock_team"] is False
    assert "__all__" not in data["teams_by_group"]
    assert data["teams_by_group"]["Platform"][0]["value"] == "__all__"
    assert "All groups" not in html
    assert "<title>Validate sprint — Platform" in html


def test_team_scope_locks_team_dropdown_and_drops_all_teams_option(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[], epics=[], targets=[])
    teams = [make_team("1", group="Platform", team="Alpha", sprints=[sprint])]
    scope = {"mode": "team", "team_names": ["Alpha"]}
    html = run_render(teams, scope=scope).html
    data = _filter_data(html)
    assert data["lock_group"] is True
    assert data["lock_team"] is True
    assert all(opt["value"] != "__all__" for opt in data["teams_by_group"]["Platform"])
    assert "All Platform teams" not in html
    assert "<title>Validate sprint — Platform / Alpha" in html


def test_unscoped_keeps_all_groups_and_all_teams_options(
    run_render: RunRenderFactory,
) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[], epics=[], targets=[])
    teams = [
        make_team("1", group="Platform", team="Alpha", sprints=[sprint]),
        make_team("2", group="Core", team="Beta", sprints=[sprint]),
    ]
    html = run_render(teams).html
    data = _filter_data(html)
    assert "__all__" in data["groups"]
    assert "__all__" in data["teams_by_group"]
    assert data["lock_group"] is False
    assert data["lock_team"] is False
    assert "All groups" in html


def test_stable_dumps_escapes_html_unsafe_chars() -> None:
    out = stable_json.stable_dumps({"x": "</script><a>&\u2028\u2029"})
    for ch in ("<", ">", "&", "\u2028", "\u2029"):
        assert ch not in out, ch
    assert json.loads(out) == {"x": "</script><a>&\u2028\u2029"}


def test_bucket_chips_keys_match_buckets_constant() -> None:
    assert tuple(c["key"] for c in html_render.BUCKET_CHIPS) == BUCKETS


def test_bucket_chips_are_multi_select_with_and_within(golden: RenderResult) -> None:
    html = golden.html
    assert "activeBuckets = new Set()" in html
    assert "activeBuckets.add(b)" in html
    assert "activeBuckets.delete(b)" in html
    assert "activeBuckets.has(ch.dataset.bucket)" in html
    assert "activeBuckets.size === 0" in html


def test_bucket_and_hint_shown_when_any_two_chips_empty(
    golden: RenderResult,
) -> None:
    html = golden.html
    assert 'id="bucket-and-hint"' in html
    assert "bucketHint.hidden = !(visible === 0 && activeFilterCount() >= 2)" in html
    assert "function activeFilterCount()" in html
    assert "Compliant + No assignee" in html


def test_reset_and_clear_hidden_in_empty_state(golden: RenderResult) -> None:
    """In empty-state (no group chosen) the table/chips are CSS-hidden,
    so a non-default sprint or keyboard-activated chip must not surface
    a reset/clear affordance the user can't reconcile.
    """
    html = golden.html
    assert "function isEmptyState()" in html
    assert "empty || isAtDefault(sel)" in html
    assert "resetBtn.hidden = empty || (" in html


def test_kpi_counter_does_not_double_count_hygiene(
    golden: RenderResult,
) -> None:
    """KPI tally must only credit the 4 hierarchy buckets via the bucket list.

    With strict compliance, `data-bucket` now carries `no_assignee` /
    `no_estimate` tags too. If the tally used `c.hasOwnProperty(b)` the
    same row would be counted twice — once via the bucket loop and once
    via the row-filter loop — and KPI counts would double after any
    client-side scope change.
    """
    html = golden.html
    assert "buckets.forEach(function(b){ if (KNOWN_BUCKETS.has(b)) c[b]++; });" in html
    assert "if (c.hasOwnProperty(b)) c[b]++" not in html


def test_row_visibility_is_strict_and_of_all_filter_groups(
    golden: RenderResult,
) -> None:
    """Lock the AND composition in JS: scope AND bucket AND row-filters.

    If anyone changes `&&` to `||` or drops a filter from the chain, this
    fails. Cheaper than a headless-browser test and catches the only
    bug class that would break strict-AND.
    """
    html = golden.html
    assert "var show = inScope && bucketMatch(buckets) && rowFilterMatch(tr);" in html
    for fn in (
        "function rowInScope",
        "function bucketMatch",
        "function rowFilterMatch",
    ):
        body = html.split(fn, 1)[1].split("}\n", 1)[0]
        assert " || " not in body, f"{fn} must not use || for filter composition"


def test_multi_deficiency_row_carries_no_amber_stripe_class(
    run_one_sprint: RunOneSprintFactory,
) -> None:
    issues = [make_issue("A-1", epic_key="HSDEV-2")]
    epics = [make_epic("HSDEV-2", None, [])]
    sprint = run_one_sprint(issues, epics, []).first_sprint
    assert sprint["tickets"][0]["buckets"] == ["missing_parent", "missing_contained"]


def test_row_no_assignee_attribute_and_kpi_count(run_render: RunRenderFactory) -> None:
    issues = [
        make_issue("A-1", epic_key=None, assignee={"display_name": "X"}),
        make_issue("A-2", epic_key=None, assignee=None),
        make_issue(
            "A-3",
            epic_key=None,
            assignee={
                "display_name": "svc hs-defassignee",
                "name": "svc-hs-defassignee",
            },
        ),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert html.count('data-no-assignee="0"') == 1
    assert html.count('data-no-assignee="1"') == 2
    assert 'data-kpi="no_assignee">2<' in html


def test_no_estimate_row_attr_and_kpi_count(run_render: RunRenderFactory) -> None:
    issues = [
        make_issue("A-1", epic_key=None, original_estimate_hours=8),
        make_issue(
            "A-2", epic_key=None, original_estimate_hours=0, remaining_estimate_hours=4
        ),
        make_issue(
            "A-3", epic_key=None, original_estimate_hours=0, remaining_estimate_hours=0
        ),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert html.count('data-no-estimate="0"') == 2
    assert html.count('data-no-estimate="1"') == 1
    assert 'data-kpi="no_estimate">1<' in html


def test_capacity_section_threshold_and_done_exclusion(
    run_render: RunRenderFactory,
) -> None:
    alice = {"display_name": "Alice", "name": "alice"}
    done_status = {"name": "Done", "category": "done", "color": "green"}
    issues = [
        make_issue("A-1", epic_key=None, assignee=alice, remaining_estimate_hours=30),
        make_issue("A-2", epic_key=None, assignee=alice, original_estimate_hours=27),
        make_issue(
            "A-3",
            epic_key=None,
            assignee=alice,
            remaining_estimate_hours=100,
            status=done_status,
        ),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert "Alice" in html and "57h" in html
    assert "A-1" in html and "A-2" in html
    assert 'class="capacity-row"' in html


def test_capacity_section_hidden_when_no_overload(
    run_render: RunRenderFactory,
) -> None:
    issues = [
        make_issue(
            "A-1",
            epic_key=None,
            assignee={"display_name": "X"},
            remaining_estimate_hours=10,
        ),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert 'id="capacity-section"' in html
    assert 'class="capacity-row"' not in html


def test_capacity_section_excludes_synthetic_svc_assignee(
    run_render: RunRenderFactory,
) -> None:
    svc = {"display_name": "svc hs-defassignee", "name": "svc-hs-defassignee"}
    issues = [
        make_issue("A-1", epic_key=None, assignee=svc, remaining_estimate_hours=60),
        make_issue("A-2", epic_key=None, assignee=svc, original_estimate_hours=80),
    ]
    sprint = make_sprint("1", "S1", is_current=True, issues=issues)
    html = run_render([make_team("1", sprints=[sprint])]).html
    assert "svc hs-defassignee" in html
    assert 'class="capacity-row"' not in html


def test_filter_options_exposes_team_groups(run_render: RunRenderFactory) -> None:
    sprint = make_sprint("1", "S1", is_current=True, issues=[make_issue("A-1")])
    teams = [
        make_team("11", group="Platform", team="Alpha", sprints=[sprint]),
        make_team("22", group="Core", team="Beta", sprints=[sprint]),
    ]
    html = run_render(teams).html
    m = re.search(r'id="filter-options-data"[^>]*>(.*?)</script>', html, re.DOTALL)
    assert m is not None
    payload = json.loads(m.group(1))
    assert payload["team_groups"] == {"11": "Platform", "22": "Core"}


def test_empty_state_card_present_and_hidden_by_default(golden: RenderResult) -> None:
    html = golden.html
    assert 'id="empty-state"' in html
    assert re.search(r'id="empty-state"[^>]*\bhidden\b', html)
    assert "Choose a group to begin" in html


def test_anchor_clicks_intercepted_to_preserve_filter_hash(
    golden: RenderResult,
) -> None:
    html = golden.html
    assert 'a[href^="#"]' in html
    assert "preventDefault" in html
    assert 'href="#capacity-heading"' in html
    assert 'href="#main-content"' in html


def test_html_has_aria_live_filter_status(golden: RenderResult) -> None:
    m = re.search(r'id="filter-status"[^>]*>', golden.html)
    assert m is not None
    tag = m.group(0)
    assert 'aria-live="polite"' in tag
    assert 'aria-atomic="true"' in tag


def test_html_has_proper_heading_hierarchy(golden: RenderResult) -> None:
    levels = [int(lv) for lv in re.findall(r"<h([1-6])\b", golden.html)]
    assert levels.count(1) == 1, f"expected exactly one <h1>, got {levels.count(1)}"
    assert levels[0] == 1, f"first heading must be <h1>, got h{levels[0]}"
    for prev, cur in zip(levels, levels[1:]):
        assert cur <= prev + 1, f"heading level skip: h{prev} -> h{cur}"


def test_kpi_chips_have_descriptive_tooltips(golden: RenderResult) -> None:
    chips = re.findall(
        r"<button[^>]*\bclass=\"[^\"]*kpi-filter[^\"]*\"[^>]*>", golden.html
    )
    assert len(chips) >= 5
    for chip in chips:
        m = re.search(r'\btitle="([^"]+)"', chip)
        assert m is not None and m.group(1).strip(), chip


def test_sortable_columns_have_initial_aria_sort_none(golden: RenderResult) -> None:
    ths = re.findall(r"<th[^>]*\bdata-sort-key=\"[^\"]+\"[^>]*>", golden.html)
    assert len(ths) >= 3
    for th in ths:
        assert 'aria-sort="none"' in th, th


def test_html_has_mobile_breakpoint_css(golden: RenderResult) -> None:
    assert "@media (max-width: 600px)" in golden.html
