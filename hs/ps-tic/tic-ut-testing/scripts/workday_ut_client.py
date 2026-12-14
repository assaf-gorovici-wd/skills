"""
Shared Workday client helpers for tic-ut-testing.

Read-only by design: this module never calls a Workday operation that writes
or mutates data (no Send_Grade, no status/step changes, etc). It only wraps
GET/POST calls that retrieve data, matching the patterns already used by
hs-get-workday-test-data and documented in the http-requests-collections repo
(bruno_collections/Workday API).
"""

from __future__ import annotations

import base64
import datetime
import json
import re
import urllib.error
import urllib.parse
import urllib.request

BASE_DOMAIN = "omcomcom.com"
REQUEST_TIMEOUT_SEC = 90

CANDIDATE_FIELDS = [
    "Candidate_ID",
    "candidate_id",
    "Applicant_ID",
    "Candidate_Reference",
]
REQ_FIELDS = [
    "Job_Requisition_ID",
    "referenceID",
    "Job_Requisition_Reference",
    "Job_Requisition",
    "Requisition_ID",
]
APPLICATION_REF_FIELDS = ["referenceID"]

REQ_ASSOCIATION_WID_FIELDS = [
    ("Hiring_Manager_Group", "Hiring_Manager_ID"),
    ("Primary_Recruiter_Group", "Primary_Recruiter_ID"),
    ("Recruiter_group", "Recruiter_ID"),
]

DATE_WINDOWS = [(60, "last 60 days"), (180, "last 6 months"), (365, "last 1 year")]


class WorkdayApiError(RuntimeError):
    pass


def http(url, headers=None, method="GET", body=None, timeout=REQUEST_TIMEOUT_SEC):
    """Low-level HTTP helper. Returns (status, text). status is None on network error or timeout."""
    req = urllib.request.Request(url, headers=headers or {}, method=method, data=body)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        return None, str(e.reason)
    except TimeoutError:
        # urllib only wraps a socket timeout as URLError when it happens while
        # sending the request (http.client's do_open() catches OSError around
        # h.request() but not around h.getresponse()) -- a timeout while
        # *reading* the response, e.g. a very large RaaS report taking longer
        # than `timeout` to come back, propagates as a raw TimeoutError and
        # would otherwise crash the whole checklist run instead of failing
        # just this one check.
        return None, f"Timed out waiting for a response after {timeout}s"


def get_base_host(environment: str, cell_id: str) -> str:
    if environment == "production_de":
        return f"https://account-settings-production.de.{BASE_DOMAIN}"
    if not cell_id or cell_id == "0000":
        return f"https://account-settings-{environment}.{BASE_DOMAIN}"
    return f"https://account-settings-{cell_id}.{environment}.{BASE_DOMAIN}"


def get_config(
    account: str, environment: str, cell_id: str, integration_type: str
) -> dict:
    """Fetch a resolved integration config (secrets included) from account-settings."""
    host = get_base_host(environment, cell_id)
    params = urllib.parse.urlencode(
        {
            "environment": environment,
            "integration_type": integration_type,
            "integration_name": "workday",
        }
    )
    url = f"{host}/account-settings/integration/{account}?{params}"
    status, text = http(url, timeout=30)
    if status != 200:
        raise WorkdayApiError(
            f"Failed to fetch {integration_type} config for '{account}' "
            f"(cell {cell_id}, {environment}): HTTP {status} {text[:300]}"
        )
    return json.loads(text)


def merge_reports_config(*configs: dict) -> tuple[dict, str]:
    """
    Merge reports_api_config across ATS/HCM/CRM configs.

    A naive shallow merge (later dict overriding earlier) can shadow a
    working report definition (with report_name) with an incomplete stub of
    the same key from another domain -- e.g. ATS's internal_candidate_details
    entry only carries id_type/countries_type while HCM's carries the real
    report_user/report_name. Prefer whichever source actually has a
    populated report_name for a given key.
    """
    merged: dict = {}
    service_name = "customreport2"
    for cfg in configs:
        reports = cfg.get("reports_api_config", {}) or {}
        if reports.get("service_name"):
            service_name = reports["service_name"]
        for key, value in reports.items():
            if key == "service_name":
                continue
            existing = merged.get(key)
            existing_has_name = isinstance(existing, dict) and existing.get(
                "report_name"
            )
            new_has_name = isinstance(value, dict) and value.get("report_name")
            if key not in merged or (new_has_name and not existing_has_name):
                merged[key] = value
    return merged, service_name


def get_oauth_token(ats_config: dict) -> str:
    client_id = ats_config.get("client_id")
    client_secret = ats_config.get("client_secret")
    refresh_token = ats_config.get("refresh_token")
    if not all((client_id, client_secret, refresh_token)):
        raise WorkdayApiError(
            "OAuth2 credentials missing from ATS config (client_id/client_secret/refresh_token). "
            "Check that Secrets Manager has been provisioned for this account/environment."
        )
    token_url = ats_config.get("token_url") or (
        ats_config["base_url"].replace("/ccx/service", "/ccx")
        + f"/oauth2/{ats_config['tenant']}/token"
    )
    creds = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode("utf-8")
    body = f"grant_type=refresh_token&refresh_token={urllib.parse.quote(refresh_token, safe='')}".encode()
    headers = {
        "Authorization": f"Basic {creds}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    status, text = http(
        token_url, headers=headers, method="POST", body=body, timeout=30
    )
    if status != 200:
        raise WorkdayApiError(
            f"OAuth2 token request failed: HTTP {status} {text[:300]}"
        )
    data = json.loads(text)
    token = data.get("access_token")
    if not token:
        raise WorkdayApiError(
            f"OAuth2 response missing access_token. Keys: {list(data.keys())}"
        )
    return token


SOAP_ENVELOPE = """<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns1="urn:com.workday/bsvc">
<SOAP-ENV:Body>{body}</SOAP-ENV:Body>
</SOAP-ENV:Envelope>"""


def soap_call(
    base_url: str, tenant: str, service: str, version: str, token: str, request_xml: str
):
    """POST a minimal SOAP envelope to a Workday Web Service operation. Returns (ok, detail, raw_text)."""
    url = f"{base_url}/{tenant}/{service}/{version}"
    envelope = SOAP_ENVELOPE.format(body=request_xml)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "text/xml; charset=utf-8",
    }
    status, text = http(
        url, headers=headers, method="POST", body=envelope.encode("utf-8")
    )
    if status is None:
        return False, f"Network error: {text}", text
    if status != 200 or "Fault" in text:
        fault = re.search(r"<faultstring>(.*?)</faultstring>", text, re.S)
        reason = fault.group(1).strip() if fault else text[:300]
        return False, f"HTTP {status} ({service} {version}): {reason}", text
    return True, f"HTTP 200, {service} {version}, response {len(text)} bytes", text


def raas_get(
    base_url: str,
    service_name: str,
    tenant: str,
    report_user: str,
    report_name: str,
    token: str,
    params: dict,
):
    """GET a customreport2 RaaS report (format=json). Returns (ok, detail, entries)."""
    q = urllib.parse.urlencode({**params, "format": "json"})
    url = f"{base_url}/{service_name}/{tenant}/{report_user}/{report_name}?{q}"
    status, text = http(url, headers={"Authorization": f"Bearer {token}"})
    if status != 200:
        return False, f"HTTP {status}: {text[:250]}", []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return False, f"Non-JSON response: {text[:250]}", []
    entries = data.get("Report_Entry", [])
    return True, f"HTTP 200, {len(entries)} Report_Entry row(s)", entries


def raas_soap_report(
    base_url: str,
    service_name: str,
    tenant: str,
    report_user: str,
    report_name: str,
    token: str,
    report_ns: str,
    params_xml: str,
):
    """POST an Execute_Report SOAP request to a customreport2 RaaS report that requires POST params."""
    url = f"{base_url}/{service_name}/{tenant}/{report_user}/{report_name}"
    envelope = f"""<?xml version="1.0" encoding="UTF-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns0="http://schemas.xmlsoap.org/soap/envelope/">
<SOAP-ENV:Header/>
<ns0:Body>
<ns0:Execute_Report xmlns:ns0="{report_ns}">
<ns0:Report_Parameters>{params_xml}</ns0:Report_Parameters>
</ns0:Execute_Report>
</ns0:Body>
</SOAP-ENV:Envelope>"""
    status, text = http(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "text/xml; charset=utf-8",
        },
        method="POST",
        body=envelope.encode("utf-8"),
    )
    if status != 200 or "Fault" in text:
        fault = re.search(r"<faultstring>(.*?)</faultstring>", text, re.S)
        reason = fault.group(1).strip() if fault else text[:300]
        return False, f"HTTP {status}: {reason}", text
    return True, f"HTTP 200, response {len(text)} bytes", text


def wql_query(base_url: str, tenant: str, token: str, query: str, limit: int = 1):
    url = f"{base_url.replace('/ccx/service', '')}/ccx/api/wql/v1/{tenant}/data?limit={limit}&offset=0"
    status, text = http(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
        body=json.dumps({"query": query}).encode(),
    )
    if status != 200:
        return False, f"HTTP {status}: {text[:300]}", None
    data = json.loads(text)
    return True, f"HTTP 200, total={data.get('total')}", data


def extract_id(record: dict, field_names: list[str]) -> str | None:
    for name in field_names:
        val = record.get(name)
        if not val:
            continue
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            inner = val.get("ID") or val.get("id")
            if isinstance(inner, list) and inner:
                text = inner[0].get("#text") or inner[0].get("$")
                if text:
                    return text.strip()
            descriptor = val.get("@wd:Descriptor") or val.get("descriptor")
            if descriptor:
                return descriptor.strip().split(" ")[0]
    return None


def is_workday_wid(value: str) -> bool:
    return len(value) == 32 and all(c in "0123456789abcdef" for c in value.lower())


def extract_workday_wids_from_req_association(entry: dict) -> list[str]:
    found: list[str] = []
    for group_name, wid_field in REQ_ASSOCIATION_WID_FIELDS:
        groups = entry.get(group_name) or []
        if isinstance(groups, dict):
            groups = [groups]
        if not isinstance(groups, list):
            continue
        for item in groups:
            if not isinstance(item, dict):
                continue
            val = item.get(wid_field)
            if val:
                wid = str(val).strip()
                if is_workday_wid(wid) and wid not in found:
                    found.append(wid)
    return found


def fetch_sample_data(
    base_url: str, service_name: str, tenant: str, reports: dict, token: str
):
    """
    Find one sample candidate/req/application/worker for parameterizing tests.

    Widens the application_updates date window like hs-get-workday-test-data
    does, then calls req_association on the sample req to get a worker WID.
    Returns a dict with candidate_id, req_id, application_ref, worker_wid
    (any of which may be None if unavailable).
    """
    result = {
        "candidate_id": None,
        "req_id": None,
        "application_ref": None,
        "worker_wid": None,
    }
    app_updates = reports.get("application_updates")
    if not app_updates or not app_updates.get("report_name"):
        return result

    today = datetime.date.today()
    entries: list[dict] = []
    for days_back, _label in DATE_WINDOWS:
        from_date = (today - datetime.timedelta(days=days_back)).isoformat()
        ok, _detail, entries = raas_get(
            base_url,
            service_name,
            tenant,
            app_updates.get("report_user", ""),
            app_updates["report_name"],
            token,
            {"Created_On_From": from_date, "Created_On_To": today.isoformat()},
        )
        if not ok:
            break
        if entries:
            break

    for rec in entries:
        cid = extract_id(rec, CANDIDATE_FIELDS)
        rid = extract_id(rec, REQ_FIELDS)
        ref = extract_id(rec, APPLICATION_REF_FIELDS)
        if cid and not result["candidate_id"]:
            result["candidate_id"] = cid
        if rid and not result["req_id"]:
            result["req_id"] = rid
        if ref and not result["application_ref"]:
            result["application_ref"] = ref
        if result["candidate_id"] and result["req_id"] and result["application_ref"]:
            break

    req_assoc = reports.get("req_association")
    if req_assoc and req_assoc.get("report_name") and result["req_id"]:
        ok, _detail, rentries = raas_get(
            base_url,
            service_name,
            tenant,
            req_assoc.get("report_user", ""),
            req_assoc["report_name"],
            token,
            {"referenceID": result["req_id"]},
        )
        if ok:
            for entry in rentries:
                wids = extract_workday_wids_from_req_association(entry)
                if wids:
                    result["worker_wid"] = wids[0]
                    break

    return result


def extract_application_wid(
    get_candidates_response_xml: str, application_ref: str
) -> str | None:
    """Pull the 32-hex WID for a given Job_Application_ID out of a Get_Candidates SOAP response."""
    pattern = re.compile(
        r'<[\w:]*Job_Application_Reference>\s*<[\w:]*ID [\w:]*type="WID">([0-9a-f]{32})</[\w:]*ID>\s*'
        r'<[\w:]*ID [\w:]*type="Job_Application_ID">'
        + re.escape(application_ref)
        + r"</",
        re.S,
    )
    m = pattern.search(get_candidates_response_xml)
    return m.group(1) if m else None
