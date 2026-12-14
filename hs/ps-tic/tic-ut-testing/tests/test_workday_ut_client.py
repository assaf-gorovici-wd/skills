"""Unit tests for tic-ut-testing workday_ut_client.py."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "workday_ut_client.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("workday_ut_client", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["workday_ut_client"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def wd():
    return _load_module()


def test_http_returns_gracefully_on_read_timeout(wd):
    """A timeout while *reading* the response (e.g. a very large RaaS report
    taking longer than the configured timeout) propagates from urllib as a
    raw TimeoutError, not urllib.error.URLError -- http() must catch it and
    report a failure like any other network error, not crash the whole run.
    """
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        status, text = wd.http("https://example.com/report")
    assert status is None
    assert "Timed out" in text


def test_is_workday_wid(wd):
    assert wd.is_workday_wid("6eb68bd4a7ef01a3bad596e7b901b622")
    assert not wd.is_workday_wid("002002")


def test_extract_id_plain_string(wd):
    assert wd.extract_id({"Candidate_ID": "C100001"}, wd.CANDIDATE_FIELDS) == "C100001"


def test_extract_workday_wids_from_req_association(wd):
    hm_wid = "6eb68bd4a7ef01a3bad596e7b901b622"
    entry = {"Hiring_Manager_Group": [{"Hiring_Manager_ID": hm_wid}]}
    assert wd.extract_workday_wids_from_req_association(entry) == [hm_wid]


def test_merge_reports_config_prefers_populated_report_name(wd):
    hcm_config = {
        "reports_api_config": {
            "service_name": "customreport2",
            "internal_candidate_details": {
                "report_user": "ISU_HiredScore",
                "report_name": "HiredScore_Internal_Candidate_Details",
            },
        }
    }
    ats_config = {
        "reports_api_config": {
            "service_name": "customreport2",
            # Same key, but only carries id_type/countries_type -- no report_name.
            "internal_candidate_details": {
                "id_type": "Worker",
                "countries_type": "Primary_Work_Address_-_Country",
            },
            "req_association": {
                "report_user": "ISU_HiredScore",
                "report_name": "HiredScore_Requisition_Association",
            },
        }
    }
    merged, service_name = wd.merge_reports_config(hcm_config, ats_config)
    assert service_name == "customreport2"
    assert (
        merged["internal_candidate_details"]["report_name"]
        == "HiredScore_Internal_Candidate_Details"
    )
    assert (
        merged["req_association"]["report_name"] == "HiredScore_Requisition_Association"
    )


def test_merge_reports_config_ats_stub_does_not_shadow_hcm(wd):
    """Regression test: a naive {**hcm, **ats} shallow merge shadows a working
    HCM report definition with an incomplete ATS stub sharing the same key."""
    hcm_config = {
        "reports_api_config": {
            "internal_candidate_job_history": {
                "report_user": "ISU_HiredScore",
                "report_name": "HiredScore_Internal_Candidate_Job_History",
            }
        }
    }
    ats_config = {
        "reports_api_config": {
            "internal_candidate_job_history": {
                "countries_type": "Primary_Work_Address_-_Country",
                "id_type": "workdayID",
            }
        }
    }
    merged, _ = wd.merge_reports_config(hcm_config, ats_config)
    assert (
        merged["internal_candidate_job_history"].get("report_name")
        == "HiredScore_Internal_Candidate_Job_History"
    )


def test_extract_application_wid(wd):
    xml = (
        '<wd:Job_Application_Reference><wd:ID wd:type="WID">c380c70e49219001576bf7ad1c120000</wd:ID>'
        '<wd:ID wd:type="Job_Application_ID">JOB_APPLICATION-3-15979</wd:ID></wd:Job_Application_Reference>'
    )
    assert (
        wd.extract_application_wid(xml, "JOB_APPLICATION-3-15979")
        == "c380c70e49219001576bf7ad1c120000"
    )


def test_extract_application_wid_not_found(wd):
    assert (
        wd.extract_application_wid("<no match here/>", "JOB_APPLICATION-3-99999")
        is None
    )


def test_get_base_host_standard_cell(wd):
    assert (
        wd.get_base_host("production", "0001")
        == "https://account-settings-0001.production.omcomcom.com"
    )


def test_get_base_host_legacy_cell_0000(wd):
    assert (
        wd.get_base_host("preprod", "0000")
        == "https://account-settings-preprod.omcomcom.com"
    )


def test_get_base_host_production_de(wd):
    assert (
        wd.get_base_host("production_de", "0002")
        == "https://account-settings-production.de.omcomcom.com"
    )
