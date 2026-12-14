#!/usr/bin/env python3
"""
Run the Workday Unit Testing checklist against a client's Workday tenant.

Usage:
  run_ut_tests.py <account> <environment> [--cell-id ID] [--xlsx PATH] [--out-dir DIR] [--sheet NAME]

Always exports an .xlsx checklist report, in addition to printing results in
the terminal. Pass --xlsx to write into an existing checklist file in place;
otherwise a new one is auto-exported from the bundled blank template to
--out-dir (default ~/Downloads) as '{account}_{environment}_{YYYY-MM-DD}.xlsx'.

Read-only by design: only calls Workday operations that retrieve data. Never
runs Send_Grade, status/step changes, or any other write/mutating operation --
those checklist rows always come back as SKIPPED and must be validated
manually against a client-designated test candidate.

Requires Python 3.13+, stdlib only. Must be on VPN / internal network to
reach account-settings and the client's Workday tenant.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import os
import pwd
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workday_ut_client as wd  # noqa: E402

try:
    import xlsx_writer
except ImportError:
    xlsx_writer = None

HSACCOUNTSETTINGS_CANDIDATES = [
    os.path.expanduser("~/hiredscore/git/HSAccountSettings"),
    os.path.expanduser("~/git/HSAccountSettings"),
]

# Blank "Workday Technical Prerequisites Checklist" bundled with the skill so
# a run always has something to write results into, even when the user has
# no existing checklist file on hand.
BLANK_TEMPLATE = (
    Path(__file__).resolve().parent.parent / "assets" / "templateforUTtestingSkill.xlsx"
)

# Rows that require a write operation against production data, a live UI
# session, or a browser-based SSO flow. Never executed by this script.
SKIPPED_MANUAL_CHECKS = [
    (
        "HS-US-01",
        "Send Grade",
        "Write operation against live candidate data -- requires a client-designated test candidate and change window; not run by this script.",
    ),
    (
        "HS-US-02",
        "Send Link",
        "Write operation against live candidate data -- not run by this script.",
    ),
    (
        "HS-US-03",
        "Change Step/Status",
        "Write operation against live candidate data -- not run by this script.",
    ),
    (
        "HS-US-04",
        "UI Configuration",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-05",
        "UI Configuration",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-29",
        "Studio Project Notifications",
        "Requires a live event trigger and notification inspection -- not testable via API.",
    ),
    (
        "HS-US-30",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-31",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-32",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-33",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-34",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-35",
        "UI permissions",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-36",
        "Reference IDs",
        "Requires a live UI/browser session -- not testable via API.",
    ),
    (
        "HS-US-37",
        "Validate Staging SSO",
        "Requires a live browser-based SSO login flow -- not testable via API.",
    ),
    (
        "HS-US-36",
        "Validate Production SSO",
        "Requires a live browser-based SSO login flow -- not testable via API.",
    ),
]


def default_tested_by() -> str:
    """Best-effort real name for the checklist's "Tested by" cell."""
    try:
        gecos = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
        if gecos:
            return gecos
    except (KeyError, IndexError):
        pass
    return getpass.getuser()


def default_output_path(account: str, environment: str, out_dir: str) -> Path:
    """A unique, non-clobbering destination for an auto-exported checklist."""
    date_str = datetime.date.today().isoformat()
    return (
        Path(os.path.expanduser(out_dir)) / f"{account}_{environment}_{date_str}.xlsx"
    )


def find_cell_id(account: str, environment: str) -> str:
    for base in HSACCOUNTSETTINGS_CANDIDATES:
        path = Path(base) / "account_settings" / environment / account / "config.yml"
        if path.exists():
            text = path.read_text()
            m = re.search(r"^cell_id:\s*['\"]?(\w+)['\"]?", text, re.M)
            if m:
                return m.group(1)
    raise SystemExit(
        f"ERROR: Could not find cell_id for '{account}' in {environment}. "
        f"Checked: {[str(Path(b) / 'account_settings' / environment / account / 'config.yml') for b in HSACCOUNTSETTINGS_CANDIDATES]}\n"
        "Pass --cell-id explicitly."
    )


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("account")
    p.add_argument("environment")
    p.add_argument(
        "--cell-id", default=None, help="Override cell_id lookup from HSAccountSettings"
    )
    p.add_argument(
        "--xlsx",
        default=None,
        help="Path to an existing checklist .xlsx to write results into. "
        "If omitted, a new checklist is auto-exported from the bundled blank "
        "template to --out-dir as '{account}_{environment}_{YYYY-MM-DD}.xlsx'.",
    )
    p.add_argument(
        "--out-dir",
        default="~/Downloads",
        help="Directory for the auto-exported checklist when --xlsx is not given (default: ~/Downloads)",
    )
    p.add_argument(
        "--sheet",
        default=None,
        help="Override the target sheet name (default: the workbook's only sheet, "
        "or mapped from environment for the legacy multi-sheet template)",
    )
    p.add_argument(
        "--tested-by",
        default=None,
        help="Name to record in the checklist's 'Tested by' cell (default: OS full name / username)",
    )
    return p.parse_args()


class Runner:
    def __init__(self, base_url, tenant, reports, service_name, ops_version, token):
        self.base_url = base_url
        self.tenant = tenant
        self.reports = reports
        self.service_name = service_name
        self.ops_version = ops_version
        self.default_version = ops_version.get("_default", "v33.0")
        self.token = token
        self.results: list[dict] = []

    def _record(self, test_id, match, result, note, param=None):
        self.results.append(
            {
                "id": test_id,
                "match": match,
                "result": result,
                "note": note,
                "param": param,
            }
        )
        print(f"[{result:4}] {test_id:10} {match}  -- {note[:160]}")

    def soap(self, test_id, match, operation, service, request_xml, version=None):
        v = version or self.ops_version.get(operation, self.default_version)
        ok, detail, raw = wd.soap_call(
            self.base_url, self.tenant, service, v, self.token, request_xml
        )
        self._record(test_id, match, "PASS" if ok else "FAIL", detail)
        return raw if ok else None

    def raas(self, test_id, match, report_key, params, param=None):
        r = self.reports.get(report_key)
        if not r or not r.get("report_name"):
            self._record(
                test_id,
                match,
                "FAIL",
                f"'{report_key}' not configured in reports_api_config (ATS/HCM/CRM)",
                param=param,
            )
            return None
        ok, detail, entries = wd.raas_get(
            self.base_url,
            self.service_name,
            self.tenant,
            r.get("report_user", ""),
            r["report_name"],
            self.token,
            params,
        )
        self._record(test_id, match, "PASS" if ok else "FAIL", detail, param=param)
        return entries if ok else None

    def raas_soap(self, test_id, match, report_key, report_ns, params_xml, param=None):
        r = self.reports.get(report_key)
        if not r or not r.get("report_name"):
            self._record(
                test_id,
                match,
                "FAIL",
                f"'{report_key}' not configured in reports_api_config (ATS/HCM/CRM)",
                param=param,
            )
            return None
        ok, detail, raw = wd.raas_soap_report(
            self.base_url,
            self.service_name,
            self.tenant,
            r.get("report_user", ""),
            r["report_name"],
            self.token,
            report_ns,
            params_xml,
        )
        self._record(test_id, match, "PASS" if ok else "FAIL", detail, param=param)
        return raw if ok else None

    def subfield(
        self, test_id, match, get_candidates_xml, tag, candidate_id, confirmed_on=None
    ):
        if not candidate_id:
            # No sample candidate at all (application_updates returned no
            # data) -- there's nothing to distinguish "field missing" from
            # "no data to check", so this is N/A like the other
            # candidate-dependent checks (HS-US-08, HS-US-16), not a FAIL
            # reported against a literal "None" candidate id.
            self._record(test_id, match, "N/A", "No sample candidate ID available")
        elif get_candidates_xml and (
            f"<ns1:{tag}" in get_candidates_xml or f":{tag}" in get_candidates_xml
        ):
            self._record(
                test_id, match, "PASS", f"'{tag}' element present for {candidate_id}"
            )
        elif confirmed_on:
            self._record(
                test_id,
                match,
                "PASS",
                f"Not present for {candidate_id}, but confirmed present/accessible for {confirmed_on} "
                "in the same tenant -- field is accessible, absence is per-record data, not a config/permission issue.",
            )
        else:
            self._record(
                test_id,
                match,
                "FAIL",
                f"'{tag}' element not found for {candidate_id} and no second sample record was available to "
                "distinguish data-absence from an access issue. Re-run with a candidate known to have this field.",
            )

    def skip(self, test_id, match, reason):
        self._record(test_id, match, "N/A", reason)


def run(account: str, environment: str, cell_id: str) -> Runner:
    print(
        f"Fetching ATS/HCM/CRM config for '{account}' (cell {cell_id}, {environment})..."
    )
    ats = wd.get_config(account, environment, cell_id, "ats")
    try:
        hcm = wd.get_config(account, environment, cell_id, "hcm")
    except wd.WorkdayApiError:
        hcm = {}
    try:
        crm = wd.get_config(account, environment, cell_id, "crm")
    except wd.WorkdayApiError:
        crm = {}

    reports, service_name = wd.merge_reports_config(hcm, ats, crm)
    if not ats.get("base_url") or not ats.get("tenant"):
        raise wd.WorkdayApiError(
            f"ATS config for '{account}' ({environment}, cell {cell_id}) has no "
            "'base_url'/'tenant' -- the Workday integration_config for this "
            "account/environment looks incomplete (common right after account "
            "provisioning but before the integration connection details are set). "
            "Check with whoever owns account-settings for this account before re-running."
        )
    base_url, tenant = ats["base_url"], ats["tenant"]
    ops_version = dict(ats.get("operations_with_specific_api_version_workday", {}))
    ops_version["_default"] = ats.get("version", "v33.0")

    print("Authenticating via OAuth2...")
    token = wd.get_oauth_token(ats)
    print(f"Token acquired. Tenant: {tenant}\n")

    print("Fetching sample candidate/req/worker data for parameterized tests...")
    sample = wd.fetch_sample_data(base_url, service_name, tenant, reports, token)
    candidate_id, req_id, application_ref, worker_wid = (
        sample["candidate_id"],
        sample["req_id"],
        sample["application_ref"],
        sample["worker_wid"],
    )
    print(
        f"  candidate_id={candidate_id} req_id={req_id} application_ref={application_ref} worker_wid={worker_wid}\n"
    )

    r = Runner(base_url, tenant, reports, service_name, ops_version, token)

    print("== WebService API (ATS domain) ==")
    r.soap(
        "HS-US-04",
        "Get_Integration_Systems",
        "Get_Integration_Systems",
        "Integrations",
        "<ns1:Get_Integration_Systems_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Integration_Systems_Request>",
    )
    r.soap(
        "HS-US-05",
        "Get_Organizations",
        "Get_Organizations",
        "Human_Resources",
        "<ns1:Get_Organizations_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Organizations_Request>",
    )
    r.soap(
        "HS-US-06",
        "Get_Job_Profiles",
        "Get_Job_Profiles",
        "Human_Resources",
        "<ns1:Get_Job_Profiles_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Job_Profiles_Request>",
    )
    r.soap(
        "HS-US-07",
        "Get_Locations",
        "Get_Locations",
        "Human_Resources",
        "<ns1:Get_Locations_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Locations_Request>",
    )

    if candidate_id:
        r.soap(
            "HS-US-08",
            "Get_Candidate_Attachments",
            "Get_Candidate_Attachments",
            "Recruiting",
            f"<ns1:Get_Candidate_Attachments_Request><ns1:Request_Criteria><ns1:Candidate_Reference>"
            f'<ns1:ID ns1:type="Candidate_ID">{candidate_id}</ns1:ID></ns1:Candidate_Reference></ns1:Request_Criteria>'
            f"<ns1:Response_Group><ns1:Include_Reference>true</ns1:Include_Reference></ns1:Response_Group>"
            f"</ns1:Get_Candidate_Attachments_Request>",
        )
    else:
        r.skip(
            "HS-US-08",
            "Get_Candidate_Attachments",
            "No sample candidate ID available (application_updates returned no data)",
        )

    r.soap(
        "HS-US-09",
        "Get_Positions",
        "Get_Positions",
        "Recruiting",
        "<ns1:Get_Positions_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Positions_Request>",
    )
    r.soap(
        "HS-US-10",
        "Get_Job_Postings",
        "Get_Job_Postings",
        "Recruiting",
        "<ns1:Get_Job_Postings_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Job_Postings_Request>",
    )

    if application_ref:
        r.soap(
            "HS-US-11",
            "Get_Job_Application_Additional_Data",
            "Get_Job_Application_Additional_Data",
            "Recruiting",
            f"<ns1:Get_Job_Application_Additional_Data_Request><ns1:Request_References><ns1:Job_Application_Reference>"
            f'<ns1:ID ns1:type="Job_Application_ID">{application_ref}</ns1:ID></ns1:Job_Application_Reference></ns1:Request_References>'
            f"<ns1:Response_Group><ns1:Include_Reference>true</ns1:Include_Reference></ns1:Response_Group>"
            f"</ns1:Get_Job_Application_Additional_Data_Request>",
        )
    else:
        r.skip(
            "HS-US-11",
            "Get_Job_Application_Additional_Data",
            "No sample application reference available",
        )

    today = datetime.date.today()
    now_utc = datetime.datetime.now(datetime.UTC)
    from_d = (today - datetime.timedelta(days=90)).isoformat() + "T00:00:00.000-00:00"
    to_d = now_utc.strftime("%Y-%m-%dT%H:%M:%S.000-00:00")

    r.soap(
        "HS-US-12",
        "Get_Job_Requisitions",
        "Get_Job_Requisitions",
        "Recruiting",
        f"<ns1:Get_Job_Requisitions_Request><ns1:Request_Criteria><ns1:Transaction_Log_Criteria_Data>"
        f"<ns1:Transaction_Date_Range_Data><ns1:Updated_From>{from_d}</ns1:Updated_From>"
        f"<ns1:Updated_Through>{to_d}</ns1:Updated_Through></ns1:Transaction_Date_Range_Data>"
        f"</ns1:Transaction_Log_Criteria_Data></ns1:Request_Criteria>"
        f"<ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Job_Requisitions_Request>",
    )
    r.soap(
        "HS-US-13",
        "Get_Evergreen_Requisitions",
        "Get_Evergreen_Requisitions",
        "Recruiting",
        "<ns1:Get_Evergreen_Requisitions_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Evergreen_Requisitions_Request>",
    )
    r.soap(
        "HS-US-14",
        "Get_Recruiting_Agencies",
        "Get_Recruiting_Agencies",
        "Recruiting",
        "<ns1:Get_Recruiting_Agencies_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_Recruiting_Agencies_Request>",
    )
    r.soap(
        "HS-US-15",
        "Get_References",
        "Get_References",
        "Integrations",
        "<ns1:Get_References_Request><ns1:Response_Filter><ns1:Count>1</ns1:Count></ns1:Response_Filter></ns1:Get_References_Request>",
    )

    candidates_xml = None
    application_wid = None
    if candidate_id:
        candidates_xml = r.soap(
            "HS-US-16",
            "Get_Candidates",
            "Get_Candidates",
            "Recruiting",
            f"<ns1:Get_Candidates_Request><ns1:Request_References><ns1:Candidate_Reference>"
            f'<ns1:ID ns1:type="Candidate_ID">{candidate_id}</ns1:ID></ns1:Candidate_Reference></ns1:Request_References>'
            f"<ns1:Response_Group><ns1:Include_Reference>true</ns1:Include_Reference>"
            f"<ns1:Exclude_All_Attachments>false</ns1:Exclude_All_Attachments></ns1:Response_Group>"
            f"</ns1:Get_Candidates_Request>",
        )
        if candidates_xml and application_ref:
            application_wid = wd.extract_application_wid(
                candidates_xml, application_ref
            )
    else:
        r.skip("HS-US-16", "Get_Candidates", "No sample candidate ID available")

    subfields = [
        ("HS-US-17", "Resume_Data", "Resume_Data"),
        ("HS-US-18", "Resume_Attachment_Data", "Resume_Attachment_Data"),
        ("HS-US-19", "Questionnaire_Response_Data", "Questionnaire_Response_Data"),
        ("HS-US-20", "Personal_Information_Data", "Personal_Information_Data"),
        ("HS-US-20", "Ethnicity_Reference", "Ethnicity_Reference"),
        ("HS-US-20", "Gender_Reference", "Gender_Reference"),
        ("HS-US-20", "Veterans_Status_Reference", "Veterans_Status_Reference"),
        ("HS-US-20", "Disability_Status_Reference", "Disability_Status_Reference"),
    ]
    for tid, match, tag in subfields:
        r.subfield(tid, match, candidates_xml, tag, candidate_id)

    if candidate_id:
        r.soap(
            "HS-US-21",
            "Get_Assess_Candidate",
            "Get_Assess_Candidate",
            "Recruiting",
            f"<ns1:Get_Assess_Candidate_Request><ns1:Request_Criteria><ns1:Candidate_Criteria_Data>"
            f'<ns1:Candidate_Reference><ns1:ID ns1:type="Candidate_ID">{candidate_id}</ns1:ID></ns1:Candidate_Reference>'
            f"</ns1:Candidate_Criteria_Data></ns1:Request_Criteria></ns1:Get_Assess_Candidate_Request>",
        )
    else:
        r.skip("HS-US-21", "Get_Assess_Candidate", "No sample candidate ID available")

    print("\n== WebService API (HCM domain) ==")
    hcm_from = (today - datetime.timedelta(days=30)).isoformat() + "T00:00:00.000-00:00"
    r.soap(
        "HS-US-60",
        "Get_Workers",
        "Get_Workers",
        "Human_Resources",
        f"<ns1:Get_Workers_Request><ns1:Request_Criteria><ns1:Transaction_Log_Criteria_Data>"
        f"<ns1:Transaction_Date_Range_Data><ns1:Updated_From>{hcm_from}</ns1:Updated_From>"
        f"<ns1:Updated_Through>{to_d}</ns1:Updated_Through></ns1:Transaction_Date_Range_Data>"
        f"</ns1:Transaction_Log_Criteria_Data></ns1:Request_Criteria>"
        f"<ns1:Response_Filter><ns1:Count>10</ns1:Count></ns1:Response_Filter>"
        f"<ns1:Response_Group><ns1:Include_Reference>true</ns1:Include_Reference></ns1:Response_Group>"
        f"</ns1:Get_Workers_Request>",
    )

    print("\n== RaaS custom reports ==")
    # Note: the standard checklist template numbers the RaaS section
    # HS-US-22..29 -- HS-US-21 (Get_Assess_Candidate) is a WebService API
    # check, handled above alongside the other candidate-dependent checks.
    if req_id:
        r.raas(
            "HS-US-22",
            "HiredScore Requisition Association",
            "req_association",
            {"referenceID": req_id},
            param=req_id,
        )
    else:
        r.skip(
            "HS-US-22",
            "HiredScore Requisition Association",
            "No sample requisition ID available",
        )

    if candidate_id:
        r.raas(
            "HS-US-23",
            "HiredScore Candidate History",
            "candidate_history",
            {"Candidate_ID": candidate_id},
            param=candidate_id,
        )
    else:
        r.skip(
            "HS-US-23",
            "HiredScore Candidate History",
            "No sample candidate ID available",
        )

    if application_wid:
        r.raas(
            "HS-US-24",
            "HiredScore Application Questions",
            "application_questions",
            {"workdayID": application_wid},
            param=candidate_id,
        )
    else:
        r.skip(
            "HS-US-24",
            "HiredScore Application Questions",
            "No application WID resolved from Get_Candidates response",
        )

    _from, _to = (today - datetime.timedelta(days=10)).isoformat(), today.isoformat()
    r.raas_soap(
        "HS-US-25",
        "HiredScore Business Steps",
        "application_status_events",
        "urn:com.workday.report/HiredScore_Business_Steps",
        f"<ns0:Start_Date>{_from}</ns0:Start_Date><ns0:End_Date>{_to}</ns0:End_Date>"
        f"<ns0:created_moment_greater_than>{_from}T00:00:00.000-00:00</ns0:created_moment_greater_than>"
        f"<ns0:created_moment_less_than>{_to}T23:59:59.000-00:00</ns0:created_moment_less_than>",
        param=_from,
    )

    if worker_wid:
        r.raas(
            "HS-US-26",
            "HiredScore Users",
            "worker_by_id",
            {"workdayID": worker_wid},
            param=worker_wid,
        )
    else:
        r.skip(
            "HS-US-26",
            "HiredScore Users",
            "No sample worker WID available from req_association",
        )

    if req_id:
        r.raas(
            "HS-US-27",
            "HiredScore Application Monitoring",
            "application_recovery_report",
            {"Job_Requisition": req_id},
            param=req_id,
        )
    else:
        r.skip(
            "HS-US-27",
            "HiredScore Application Monitoring",
            "No sample requisition ID available",
        )

    r.raas(
        "HS-US-28",
        "HiredScore Application Updates",
        "application_updates",
        {"Created_On_From": _from, "Created_On_To": _to},
        param=_from,
    )

    from_dt, to_dt = f"{_from}T00:00:00.000-00:00", f"{_to}T23:59:59.000-00:00"
    r.raas_soap(
        "HS-US-29",
        "HiredScore Requisition Updates",
        "requisition_updates",
        "urn:com.workday.report/HiredScore_Requisition_Updates",
        f"<ns0:Last_Functionally_Updated_From>{from_dt}</ns0:Last_Functionally_Updated_From>"
        f"<ns0:Last_Functionally_Updated_To>{to_dt}</ns0:Last_Functionally_Updated_To>",
        param=from_dt,
    )

    if worker_wid:
        r.raas_soap(
            "HS-US-39",
            "HiredScore Internal Candidate Details",
            "internal_candidate_details",
            "urn:com.workday.report/HiredScore_Internal_Candidate_Details",
            f'<ns0:Worker><ns0:ID ns0:type="WID">{worker_wid}</ns0:ID></ns0:Worker>',
        )
        r.raas(
            "HS-US-40",
            "HiredScore Internal Candidate Job History",
            "internal_candidate_job_history",
            {"workdayID": worker_wid},
        )
    else:
        r.skip(
            "HS-US-39",
            "HiredScore Internal Candidate Details",
            "No sample worker WID available from req_association",
        )
        r.skip(
            "HS-US-40",
            "HiredScore Internal Candidate Job History",
            "No sample worker WID available from req_association",
        )

    print("\n== WQL ==")
    ok, detail, data = wd.wql_query(
        base_url,
        tenant,
        token,
        "SELECT candidateID, prospectConsentStatus, workdayID FROM prospects1(dataSourceFilter = allProspects)",
    )
    r._record("HS-US-61", "prospect consent field", "PASS" if ok else "FAIL", detail)

    print("\n== Manual / not executed (write ops, UI, SSO) ==")
    for test_id, match, reason in SKIPPED_MANUAL_CHECKS:
        r.skip(test_id, match, reason)

    return r


# The standard checklist template has one row for HS-US-20 (Get_Candidates ->
# Job_Applied_To_Data.0.Personal_Information_Data), not a separate row per
# demographic subfield -- so the individual subfield checks below are
# reported separately on the console but folded into that single row's
# Result/Note when writing back to the xlsx.
_DEMOGRAPHIC_SUBFIELDS = {
    "Personal_Information_Data",
    "Ethnicity_Reference",
    "Gender_Reference",
    "Veterans_Status_Reference",
    "Disability_Status_Reference",
}


def build_xlsx_updates(results: list[dict]) -> list[dict]:
    """Turn console-level results into the (id, match, result, note, param) updates
    xlsx_writer expects.

    A PASS row's Note is blanked -- the Result column ("PASS") already says
    everything a PASS needs to say; the console output (with the full
    HTTP/SOAP detail) remains the place to look for that. FAIL keeps its
    failure detail, and N/A keeps its short skip reason -- both are exactly
    the information a reviewer needs to act on.

    The HS-US-20 demographic subfield checks are merged into a single update
    targeting the template's one Personal_Information_Data row. The merged
    Result is FAIL if any subfield failed (not just whichever field happens
    to be checked first) and N/A if every subfield is N/A (no sample
    candidate at all); the Note is a compact "field: result" list rather than
    each subfield's full explanatory sentence, and is blanked too when every
    subfield passed.
    """
    demographic = [
        r
        for r in results
        if r["id"] == "HS-US-20" and r["match"] in _DEMOGRAPHIC_SUBFIELDS
    ]
    other = [
        r
        for r in results
        if not (r["id"] == "HS-US-20" and r["match"] in _DEMOGRAPHIC_SUBFIELDS)
    ]

    updates = [
        {
            "id": r["id"],
            "match": r["match"],
            "result": r["result"],
            "note": r["note"] if r["result"] != "PASS" else "",
            "param": r.get("param"),
        }
        for r in other
    ]

    if demographic:
        fails = [r for r in demographic if r["result"] == "FAIL"]
        nas = [r for r in demographic if r["result"] == "N/A"]
        if len(nas) == len(demographic):
            # No sample candidate at all -- there's nothing to check, so the
            # whole row is N/A, not a PASS/FAIL verdict about a nonexistent record.
            overall_result = "N/A"
            note = "No sample candidate ID available"
        elif fails:
            # A subfield failure is real, even if Personal_Information_Data
            # itself is accessible -- reporting the row PASS whenever the
            # primary field passed would hide a genuine per-subfield gap
            # behind an all-clear result.
            overall_result = "FAIL"
            note = "; ".join(f"{r['match']}: {r['result']}" for r in demographic)
            note += (
                ". FAILs may be data-absence on the sampled candidate rather than "
                "an access issue -- re-run against a different candidate to confirm."
            )
        else:
            overall_result = "PASS"
            note = ""
        updates.append(
            {
                "id": "HS-US-20",
                "match": "Personal_Information_Data",
                "result": overall_result,
                "note": note,
            }
        )

    return updates


def main():
    args = parse_args()
    cell_id = args.cell_id or find_cell_id(args.account, args.environment)

    try:
        runner = run(args.account, args.environment, cell_id)
    except wd.WorkdayApiError as e:
        print(f"\nERROR: {e}", file=sys.stderr)
        sys.exit(1)

    n_pass = sum(1 for r in runner.results if r["result"] == "PASS")
    n_fail = sum(1 for r in runner.results if r["result"] == "FAIL")
    n_na = sum(1 for r in runner.results if r["result"] == "N/A")
    print(
        f"\n\nTotal: {len(runner.results)} rows. PASS={n_pass} FAIL={n_fail} N/A={n_na}"
    )

    if xlsx_writer is None:
        print(
            "ERROR: xlsx_writer module not found next to this script.",
            file=sys.stderr,
        )
        sys.exit(1)

    xlsx_path = args.xlsx
    if not xlsx_path:
        if not BLANK_TEMPLATE.exists():
            print(
                f"ERROR: bundled blank template not found at {BLANK_TEMPLATE}.",
                file=sys.stderr,
            )
            sys.exit(1)
        xlsx_path = default_output_path(args.account, args.environment, args.out_dir)
        xlsx_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BLANK_TEMPLATE, xlsx_path)
        print(f"\nNo --xlsx given -- exporting a new checklist to {xlsx_path}")

    date_str = datetime.date.today().isoformat()
    tested_by = args.tested_by or default_tested_by()
    updates = build_xlsx_updates(runner.results)
    try:
        header_summary = xlsx_writer.patch_header(
            str(xlsx_path),
            args.environment,
            args.account,
            date_str,
            tested_by,
            sheet_name=args.sheet,
        )
        print(header_summary)
        summary = xlsx_writer.patch_checklist(
            str(xlsx_path), args.environment, updates, date_str, sheet_name=args.sheet
        )
        print(summary)
    except xlsx_writer.ChecklistError as e:
        print(f"ERROR writing to checklist: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
