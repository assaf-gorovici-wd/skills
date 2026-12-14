#!/usr/bin/env python3
"""
Fetch candidates (with job applications), requisition IDs, and employee
Workday IDs from a Workday implementation tenant for testing purposes.

Usage: get_test_data.py <client_name> <cell_id> [n_candidates] [n_reqs] [n_employees]

Uses the HiredScore application_updates RAAS report for candidates/reqs and
req_association (HiredScore_Requisition_Association) for employee IDs.
Environment is always preprod.
"""

import base64
import datetime
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE_DOMAIN = "omcomcom.com"
ENVIRONMENT = "preprod"
DEFAULT_COUNT = 3
REQUEST_TIMEOUT_SEC = 120
MAX_REQ_ASSOCIATION_ATTEMPTS = 10

# Candidate field names to probe in the RAAS response (in priority order)
CANDIDATE_FIELDS = [
    "Candidate_ID",
    "candidate_id",
    "Applicant_ID",
    "Candidate_Reference",
]

# Requisition field names to probe in the RAAS response (in priority order)
REQ_FIELDS = [
    "Job_Requisition_ID",
    "referenceID",
    "Job_Requisition_Reference",
    "Job_Requisition",
    "Requisition_ID",
]

# req_association nested groups → Workday WID fields (not *_Employee_ID numbers)
REQ_ASSOCIATION_WID_FIELDS: list[tuple[str, str]] = [
    ("Hiring_Manager_Group", "Hiring_Manager_ID"),
    ("Primary_Recruiter_Group", "Primary_Recruiter_ID"),
    ("Recruiter_group", "Recruiter_ID"),
]

# Date windows to try when candidates or requisitions are short
DATE_WINDOWS = [
    (60, "last 60 days"),
    (180, "last 6 months"),
    (365, "last 1 year"),
]


def parse_args() -> tuple[str, str, int, int, int]:
    args = sys.argv[1:]
    if len(args) < 2:
        print(
            "Usage: get_test_data.py <client_name> <cell_id> "
            "[n_candidates] [n_reqs] [n_employees]",
            file=sys.stderr,
        )
        sys.exit(1)
    client_name = args[0]
    cell_id = args[1]
    try:
        n_candidates = int(args[2]) if len(args) > 2 else DEFAULT_COUNT
        n_reqs = int(args[3]) if len(args) > 3 else DEFAULT_COUNT
        n_employees = int(args[4]) if len(args) > 4 else DEFAULT_COUNT
    except ValueError:
        print(
            "ERROR: n_candidates, n_reqs, and n_employees must be integers.",
            file=sys.stderr,
        )
        sys.exit(1)
    if n_candidates < 1 or n_reqs < 1 or n_employees < 0:
        print(
            "ERROR: n_candidates and n_reqs must be at least 1; n_employees must be 0 or more.",
            file=sys.stderr,
        )
        sys.exit(1)
    return client_name, cell_id, n_candidates, n_reqs, n_employees


def fetch_json(
    url: str,
    headers: dict[str, str] | None = None,
    method: str = "GET",
    body: bytes | None = None,
    *,
    timeout_sec: int = REQUEST_TIMEOUT_SEC,
) -> dict:
    req = urllib.request.Request(url, headers=headers or {}, method=method, data=body)
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8")[:500]
        raise RuntimeError(f"HTTP {e.code} {e.reason}\nURL: {url}\n{detail}") from e
    except urllib.error.URLError as e:
        if "timed out" in str(e.reason).lower():
            raise RuntimeError(
                f"Request timed out after {timeout_sec}s — {url}\n"
                "The tenant may be slow or the date range too large. "
                "Try again later or use a smaller window."
            ) from e
        raise RuntimeError(f"Request failed — {url}: {e.reason}") from e


def get_config(client_name: str, cell_id: str) -> dict:
    host = f"https://account-settings-{cell_id}.{ENVIRONMENT}.{BASE_DOMAIN}"
    params = urllib.parse.urlencode(
        {
            "environment": ENVIRONMENT,
            "integration_type": "ats",
            "integration_name": "workday",
        }
    )
    url = f"{host}/account-settings/integration/{client_name}?{params}"
    try:
        return fetch_json(url, timeout_sec=30)
    except RuntimeError as e:
        raise RuntimeError(f"Failed to fetch account settings:\n{e}") from e


def validate_config(config: dict) -> None:
    missing = [k for k in ("base_url", "tenant") if not config.get(k)]
    if missing:
        raise RuntimeError(
            f"Required config fields missing: {', '.join(missing)}.\n"
            "Check the account-settings entry for this client."
        )


def get_oauth_token(config: dict) -> str:
    client_id = config.get("client_id")
    client_secret = config.get("client_secret")
    refresh_token = config.get("refresh_token")

    if not all((client_id, client_secret, refresh_token)):
        raise RuntimeError(
            "OAuth2 credentials missing from config.\n"
            "Expected: client_id, client_secret, refresh_token."
        )

    base_url = config["base_url"]
    tenant = config["tenant"]
    token_url = config.get("token_url") or (
        base_url.replace("/ccx/service", "/ccx") + f"/oauth2/{tenant}/token"
    )

    creds = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode("utf-8")
    body = f"grant_type=refresh_token&refresh_token={urllib.parse.quote(refresh_token, safe='')}".encode()
    headers = {
        "Authorization": f"Basic {creds}",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    try:
        data = fetch_json(
            token_url, headers=headers, method="POST", body=body, timeout_sec=30
        )
    except RuntimeError as e:
        raise RuntimeError(f"OAuth2 token request failed:\n{e}") from e

    token = data.get("access_token")
    if not token:
        raise RuntimeError(
            f"OAuth2 response missing access_token.\nResponse keys: {list(data.keys())}"
        )
    return token


def _report_url(
    config: dict,
    report_key: str,
    query_params: dict[str, str],
) -> str:
    reports = config.get("reports_api_config", {})
    service_name = reports.get("service_name", "customreport2")
    report_cfg = reports.get(report_key, {})
    report_user = report_cfg.get("report_user", "")
    report_name = report_cfg.get("report_name", "")

    if not report_user or not report_name:
        raise RuntimeError(
            f"{report_key} report not configured.\n"
            f"Missing report_user or report_name in reports_api_config.{report_key}."
        )

    base_url = config["base_url"]
    tenant = config["tenant"]
    params = urllib.parse.urlencode({**query_params, "format": "json"})
    return f"{base_url}/{service_name}/{tenant}/{report_user}/{report_name}?{params}"


def fetch_application_updates(
    config: dict, token: str, from_date: str, to_date: str
) -> list[dict]:
    url = _report_url(
        config,
        "application_updates",
        {"Created_On_From": from_date, "Created_On_To": to_date},
    )
    try:
        data = fetch_json(url, headers={"Authorization": f"Bearer {token}"})
    except RuntimeError as e:
        raise RuntimeError(f"application_updates RAAS call failed:\n{e}") from e

    return data.get("Report_Entry", [])


def fetch_req_association(config: dict, token: str, req_id: str) -> list[dict]:
    url = _report_url(config, "req_association", {"referenceID": req_id})
    try:
        data = fetch_json(url, headers={"Authorization": f"Bearer {token}"})
    except RuntimeError as e:
        raise RuntimeError(
            f"req_association RAAS call failed for requisition {req_id}:\n{e}"
        ) from e

    return data.get("Report_Entry", [])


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


def collect_candidate_and_req_ids(
    entries: list[dict],
    n_candidates: int,
    n_reqs: int,
) -> tuple[list[str], list[str]]:
    candidates: list[str] = []
    reqs: list[str] = []
    for rec in entries:
        cid = extract_id(rec, CANDIDATE_FIELDS)
        rid = extract_id(rec, REQ_FIELDS)
        if cid and cid not in candidates:
            candidates.append(cid)
        if rid and rid not in reqs:
            reqs.append(rid)
        if len(candidates) >= n_candidates and len(reqs) >= n_reqs:
            break
    return candidates, reqs


def is_workday_wid(value: str) -> bool:
    """Workday internal IDs (WIDs) are 32-character hexadecimal strings."""
    return len(value) == 32 and all(c in "0123456789abcdef" for c in value.lower())


def extract_workday_wids_from_req_association(entry: dict) -> list[str]:
    """Extract Workday WIDs (not employee numbers) from a req_association row."""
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
            if not val:
                continue
            wid = str(val).strip()
            if is_workday_wid(wid) and wid not in found:
                found.append(wid)
    return found


def collect_employees_from_reqs(
    config: dict,
    token: str,
    req_ids: list[str],
    n_employees: int,
) -> tuple[list[str], bool]:
    """
    Call req_association per requisition until enough employee IDs are found.

    Returns (employee_ids, stopped_early) where stopped_early is True when
    max attempts were exhausted without reaching n_employees.
    """
    employees: list[str] = []
    attempts = 0
    for req_id in req_ids:
        if len(employees) >= n_employees:
            break
        if attempts >= MAX_REQ_ASSOCIATION_ATTEMPTS:
            break
        attempts += 1
        print(f"  Fetching req_association for {req_id}...")
        try:
            entries = fetch_req_association(config, token, req_id)
        except RuntimeError as e:
            print(f"  Warning: {e}", file=sys.stderr)
            continue
        for entry in entries:
            for eid in extract_workday_wids_from_req_association(entry):
                if eid not in employees:
                    employees.append(eid)
                if len(employees) >= n_employees:
                    break
            if len(employees) >= n_employees:
                break

    stopped_early = (
        len(employees) < n_employees
        and attempts > 0
        and attempts >= min(len(req_ids), MAX_REQ_ASSOCIATION_ATTEMPTS)
    )
    return employees, stopped_early


def print_results(
    config: dict,
    candidates: list[str],
    reqs: list[str],
    employees: list[str],
    n_candidates: int,
    n_reqs: int,
    n_employees: int,
    *,
    employee_lookup_stopped: bool = False,
) -> None:
    sep = "─" * 50
    shortage_notes = []
    if len(candidates) < n_candidates:
        shortage_notes.append(
            f"Note: only found {len(candidates)} candidate(s) (requested {n_candidates})."
        )
    if len(reqs) < n_reqs:
        shortage_notes.append(
            f"Note: only found {len(reqs)} requisition(s) (requested {n_reqs})."
        )
    if len(employees) < n_employees:
        shortage_notes.append(
            f"Note: only found {len(employees)} employee Workday ID(s) "
            f"(requested {n_employees})."
        )
    if employee_lookup_stopped and len(employees) < n_employees:
        shortage_notes.append(
            f"Stopped after {MAX_REQ_ASSOCIATION_ATTEMPTS} req_association lookups "
            "without finding enough employee IDs."
        )

    print(f"\n{sep}")
    print(f"Tenant:       {config.get('tenant', 'unknown')}")
    print(f"Environment:  {ENVIRONMENT}")
    print("\nCandidates (with applications):")
    for cid in candidates[:n_candidates]:
        print(f"  {cid}")
    print("\nRequisitions:")
    for rid in reqs[:n_reqs]:
        print(f"  {rid}")
    print("\nEmployees (Workday WIDs, from req_association):")
    if employees:
        for eid in employees[:n_employees]:
            print(f"  {eid}")
    else:
        print("  (none found via req_association)")
    if shortage_notes:
        print()
        for note in shortage_notes:
            print(f"  ⚠  {note}")
    print(sep)


def main() -> None:
    client_name, cell_id, n_candidates, n_reqs, n_employees = parse_args()

    print(f"\nFetching config for '{client_name}' (cell {cell_id}, {ENVIRONMENT})...")
    try:
        config = get_config(client_name, cell_id)
        validate_config(config)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    if "req_association" not in config.get("reports_api_config", {}):
        print(
            "WARNING: req_association is not configured — employee IDs will not be available.",
            file=sys.stderr,
        )

    print("Authenticating via OAuth2...")
    try:
        token = get_oauth_token(config)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
    print("Token acquired.\n")

    today = datetime.date.today()
    candidates: list[str] = []
    reqs: list[str] = []
    all_entries: list[dict] = []

    for i, (days_back, label) in enumerate(DATE_WINDOWS):
        from_date = (today - datetime.timedelta(days=days_back)).isoformat()
        to_date = today.isoformat()
        print(f"Fetching application_updates ({label})...")
        try:
            entries = fetch_application_updates(config, token, from_date, to_date)
        except RuntimeError as e:
            print(f"\nERROR: {e}", file=sys.stderr)
            sys.exit(1)

        all_entries = entries
        candidates, reqs = collect_candidate_and_req_ids(entries, n_candidates, n_reqs)

        if len(candidates) >= n_candidates and len(reqs) >= n_reqs:
            if i < len(DATE_WINDOWS) - 1:
                print(
                    f"  Found {len(candidates)} candidate(s) and {len(reqs)} req(s) — "
                    "skipping wider date ranges.\n"
                )
            break

        found = f"{len(candidates)} candidate(s), {len(reqs)} req(s)"
        if i < len(DATE_WINDOWS) - 1:
            print(f"  Found {found} — widening date range.\n")
        else:
            print(f"  Found {found} — no wider window available.\n")

    if not candidates:
        print(
            "\nERROR: Could not extract candidate IDs from the response.",
            file=sys.stderr,
        )
        if all_entries:
            print(
                f"Available fields in first record: {list(all_entries[0].keys())}\n"
                "Adjust CANDIDATE_FIELDS / REQ_FIELDS in get_test_data.py to match.",
                file=sys.stderr,
            )
        else:
            print(
                "No application records returned for this tenant in the widest date range.",
                file=sys.stderr,
            )
        sys.exit(1)

    employees: list[str] = []
    employee_lookup_stopped = False
    if n_employees > 0 and "req_association" in config.get("reports_api_config", {}):
        print("Fetching employee Workday IDs via req_association...")
        employees, employee_lookup_stopped = collect_employees_from_reqs(
            config, token, reqs, n_employees
        )
        if not employees:
            print(
                "\nWARNING: No employee Workday IDs found after req_association lookups. "
                "The report may be missing recruiter/manager fields for these requisitions.",
                file=sys.stderr,
            )
    elif n_employees > 0:
        print(
            "Skipping employee lookup — req_association is not configured for this client.",
            file=sys.stderr,
        )

    print_results(
        config,
        candidates,
        reqs,
        employees,
        n_candidates,
        n_reqs,
        n_employees,
        employee_lookup_stopped=employee_lookup_stopped,
    )


if __name__ == "__main__":
    main()
