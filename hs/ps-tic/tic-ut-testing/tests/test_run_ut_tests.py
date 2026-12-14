"""Unit tests for tic-ut-testing run_ut_tests.py (pure-function parts only)."""

from __future__ import annotations

import datetime
import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_ut_tests.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("run_ut_tests", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_ut_tests"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rut():
    return _load_module()


def test_blank_template_bundled_with_skill(rut):
    assert rut.BLANK_TEMPLATE.exists()
    assert rut.BLANK_TEMPLATE.name == "templateforUTtestingSkill.xlsx"


def test_default_output_path_is_unique_per_account_environment_date(rut, tmp_path):
    today = datetime.date.today().isoformat()

    fortra_path = rut.default_output_path("fortra", "production", str(tmp_path))
    anglicare_path = rut.default_output_path("anglicare", "production", str(tmp_path))

    assert fortra_path.name == f"fortra_production_{today}.xlsx"
    assert anglicare_path.name == f"anglicare_production_{today}.xlsx"
    assert fortra_path != anglicare_path


def test_default_output_path_expands_user_dir(rut):
    path = rut.default_output_path("fortra", "preprod", "~/Downloads")
    assert "~" not in str(path)


def test_build_xlsx_updates_merges_demographic_subfields(rut):
    results = [
        {
            "id": "HS-US-19",
            "match": "Questionnaire_Response_Data",
            "result": "PASS",
            "note": "ok",
        },
        {
            "id": "HS-US-20",
            "match": "Personal_Information_Data",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Ethnicity_Reference",
            "result": "FAIL",
            "note": "missing",
        },
        {
            "id": "HS-US-20",
            "match": "Gender_Reference",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Veterans_Status_Reference",
            "result": "FAIL",
            "note": "missing",
        },
        {
            "id": "HS-US-20",
            "match": "Disability_Status_Reference",
            "result": "FAIL",
            "note": "missing",
        },
    ]

    updates = rut.build_xlsx_updates(results)

    non_demographic = [u for u in updates if u["id"] != "HS-US-20"]
    demographic = [u for u in updates if u["id"] == "HS-US-20"]

    assert len(non_demographic) == 1
    assert non_demographic[0]["match"] == "Questionnaire_Response_Data"

    assert len(demographic) == 1
    assert demographic[0]["match"] == "Personal_Information_Data"
    # Overall result must reflect the worst subfield outcome, not just
    # whichever field happens to be treated as "primary" -- three subfields
    # failed here even though Personal_Information_Data itself passed.
    assert demographic[0]["result"] == "FAIL"
    note = demographic[0]["note"]
    assert "Personal_Information_Data: PASS" in note
    assert "Ethnicity_Reference: FAIL" in note
    assert "Gender_Reference: PASS" in note
    assert "Veterans_Status_Reference: FAIL" in note
    assert "Disability_Status_Reference: FAIL" in note
    # The note must be a compact list, not each subfield's full explanatory
    # sentence concatenated together.
    assert "missing" not in note
    assert len(note) < 300


def test_build_xlsx_updates_all_demographic_subfields_pass(rut):
    results = [
        {
            "id": "HS-US-20",
            "match": "Personal_Information_Data",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Ethnicity_Reference",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Gender_Reference",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Veterans_Status_Reference",
            "result": "PASS",
            "note": "present",
        },
        {
            "id": "HS-US-20",
            "match": "Disability_Status_Reference",
            "result": "PASS",
            "note": "present",
        },
    ]

    updates = rut.build_xlsx_updates(results)

    assert len(updates) == 1
    assert updates[0]["result"] == "PASS"
    assert "re-run against a different candidate" not in updates[0]["note"]


def test_build_xlsx_updates_all_demographic_subfields_na(rut):
    """When there's no sample candidate at all, every subfield check comes
    back N/A -- the merged row must be N/A too, not PASS (there were no
    fails to trigger the FAIL branch, but nothing was actually verified).
    """
    results = [
        {
            "id": "HS-US-20",
            "match": match,
            "result": "N/A",
            "note": "No sample candidate ID available",
        }
        for match in (
            "Personal_Information_Data",
            "Ethnicity_Reference",
            "Gender_Reference",
            "Veterans_Status_Reference",
            "Disability_Status_Reference",
        )
    ]

    updates = rut.build_xlsx_updates(results)

    assert len(updates) == 1
    assert updates[0]["result"] == "N/A"


def test_build_xlsx_updates_blanks_note_on_pass_keeps_it_on_fail(rut):
    """A PASS row's Note is cleared -- the Result column already says PASS,
    and the verbose HTTP/SOAP detail belongs on the console, not the
    checklist. A FAIL row keeps its failure detail so a reviewer can act on it.
    """
    results = [
        {
            "id": "HS-US-04",
            "match": "Get_Integration_Systems",
            "result": "PASS",
            "note": "HTTP 200, Integrations v33.0, response 953 bytes",
        },
        {
            "id": "HS-US-05",
            "match": "Get_Organizations",
            "result": "FAIL",
            "note": "HTTP 500: internal error",
        },
    ]

    updates = rut.build_xlsx_updates(results)

    passed = next(u for u in updates if u["id"] == "HS-US-04")
    failed = next(u for u in updates if u["id"] == "HS-US-05")
    assert passed["note"] == ""
    assert failed["note"] == "HTTP 500: internal error"


def test_build_xlsx_updates_passes_through_param(rut):
    results = [
        {
            "id": "HS-US-22",
            "match": "HiredScore Requisition Association",
            "result": "PASS",
            "note": "HTTP 200, 1 Report_Entry row(s)",
            "param": "R25-0004",
        }
    ]

    updates = rut.build_xlsx_updates(results)

    assert updates[0]["param"] == "R25-0004"


def test_subfield_records_na_not_fail_when_no_candidate_id(rut):
    """Without a sample candidate, a subfield check has nothing to verify --
    it must report N/A like the other candidate-dependent checks (HS-US-08,
    HS-US-16), not FAIL with a confusing "not found for None" note.
    """
    runner = rut.Runner(
        base_url="https://example.com",
        tenant="acme",
        reports={},
        service_name="ccx",
        ops_version={},
        token="token",
    )
    runner.subfield("HS-US-17", "Resume_Data", None, "Resume_Data", None)

    assert len(runner.results) == 1
    assert runner.results[0]["result"] == "N/A"
    assert "None" not in runner.results[0]["note"]
