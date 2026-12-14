from lib.html_render import SORTABLE_COLUMNS
from lib.sort_keys import padded_jira_key, row_sort_attrs


def test_padded_jira_key_orders_naturally() -> None:
    assert padded_jira_key("HSDEV-9") < padded_jira_key("HSDEV-100")
    assert padded_jira_key("HSDEV-1") < padded_jira_key("")
    assert padded_jira_key("HSDEV-1") < padded_jira_key("not a key")


def test_row_sort_attrs_match_sortable_columns() -> None:
    ticket = {
        "key": "HSDEV-7",
        "status": {"category": "done", "name": "Done"},
        "assignee": {"display_name": "Alpha"},
        "epic": {"key": "HSDEV-2"},
        "parent_link": {"key": "POI-1"},
        "contained_in": [{"key": "HSDEV-9"}],
        "buckets": ["compliant"],
    }
    row = {"sprint_id": "5", "sprint_start_date": "2026-01-01", "ticket": ticket}
    expected = {f"data-sort-{col['key']}" for col in SORTABLE_COLUMNS}
    assert set(row_sort_attrs(row)) == expected
