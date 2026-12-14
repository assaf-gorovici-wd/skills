"""Unit tests for hs-get-workday-test-data get_test_data.py."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "get_test_data.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("get_test_data", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["get_test_data"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gtd():
    return _load_module()


def test_extract_id_plain_string(gtd):
    assert gtd.extract_id({"Worker_ID": "W10001"}, ["Worker_ID"]) == "W10001"


def test_extract_id_nested_reference(gtd):
    record = {
        "Hiring_Manager": {
            "ID": [{"#text": "MGR-42", "type": "Employee_ID"}],
        }
    }
    assert gtd.extract_id(record, ["Hiring_Manager"]) == "MGR-42"


def test_is_workday_wid(gtd):
    assert gtd.is_workday_wid("6eb68bd4a7ef01a3bad596e7b901b622")
    assert not gtd.is_workday_wid("002002")
    assert not gtd.is_workday_wid("003614")


def test_extract_workday_wids_from_req_association(gtd):
    hm_wid = "6eb68bd4a7ef01a3bad596e7b901b622"
    rec_wid = "d35da4eac13d10011af38a5838100000"
    entry = {
        "Hiring_Manager_Group": [
            {
                "Hiring_Manager_Employee_ID": "000772",
                "Hiring_Manager_ID": hm_wid,
            }
        ],
        "Primary_Recruiter_Group": [
            {
                "Primary_Recruiter_Employee_ID": "003614",
                "Primary_Recruiter_ID": rec_wid,
            }
        ],
        "Recruiter_group": [
            {
                "Recruiter_Employee_ID": "003614",
                "Recruiter_ID": rec_wid,
            }
        ],
    }
    assert gtd.extract_workday_wids_from_req_association(entry) == [hm_wid, rec_wid]


def test_collect_candidate_and_req_ids(gtd):
    entries = [
        {"Candidate_ID": "C1", "Job_Requisition_ID": "JR-1"},
        {"Candidate_ID": "C2", "Job_Requisition_ID": "JR-2"},
        {"Candidate_ID": "C3", "Job_Requisition_ID": "JR-3"},
    ]
    candidates, reqs = gtd.collect_candidate_and_req_ids(entries, 3, 3)
    assert candidates == ["C1", "C2", "C3"]
    assert reqs == ["JR-1", "JR-2", "JR-3"]


def test_collect_candidate_and_req_ids_respects_limits(gtd):
    entries = [
        {"Candidate_ID": f"C{i}", "Job_Requisition_ID": f"JR-{i}"} for i in range(10)
    ]
    candidates, reqs = gtd.collect_candidate_and_req_ids(entries, 2, 2)
    assert len(candidates) == 2
    assert len(reqs) == 2


def test_parse_args_defaults(gtd, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["get_test_data.py", "acme", "0005"])
    assert gtd.parse_args() == ("acme", "0005", 3, 3, 3)


def test_parse_args_custom_counts(gtd, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["get_test_data.py", "acme", "0005", "5", "2", "10"],
    )
    assert gtd.parse_args() == ("acme", "0005", 5, 2, 10)


def test_parse_args_zero_employees(gtd, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["get_test_data.py", "acme", "0005", "3", "3", "0"],
    )
    assert gtd.parse_args() == ("acme", "0005", 3, 3, 0)


def test_parse_args_negative_employees_exits(gtd, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["get_test_data.py", "acme", "0005", "3", "3", "-1"],
    )
    with pytest.raises(SystemExit) as exc:
        gtd.parse_args()
    assert exc.value.code == 1


def test_parse_args_invalid_count_exits(gtd, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["get_test_data.py", "acme", "0005", "x"])
    with pytest.raises(SystemExit) as exc:
        gtd.parse_args()
    assert exc.value.code == 1


def test_collect_employees_empty_req_ids_not_stopped_early(gtd):
    employees, stopped_early = gtd.collect_employees_from_reqs({}, "token", [], 3)
    assert employees == []
    assert stopped_early is False
