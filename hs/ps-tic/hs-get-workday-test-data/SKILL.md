---
name: hs-get-workday-test-data
description: Fetch 3 candidates (with job applications), 3 requisition IDs, and 3 employee Workday IDs from a Workday implementation tenant for testing. Prompts for client name and cell ID; environment is always preprod. Uses application_updates for candidates/reqs and req_association (HiredScore_Requisition_Association) for employee IDs via OAuth2. Use when setting up test data for a new client or debugging HiredScore Workday integration.
---

## Invocation format

```
/hs-get-workday-test-data <client_name> <cell_id> [n_candidates] [n_reqs] [n_employees]
```

- `<client_name>` — required. The account_id (e.g. `doubleverify`)
- `<cell_id>` — required. The cell identifier (e.g. `0005`)
- `[n_candidates]` — optional. Number of candidates to return (default: 3)
- `[n_reqs]` — optional. Number of requisitions to return (default: 3)
- `[n_employees]` — optional. Number of employee Workday IDs to return (default: 3; pass `0` to skip employee lookup)

If fewer results exist than requested, the maximum available are returned with a note.

**Examples:**
```
/hs-get-workday-test-data doubleverify 0005
/hs-get-workday-test-data lhoist 0004 5
/hs-get-workday-test-data lhoist 0004 5 2
/hs-get-workday-test-data lhoist 0004 5 2 10
```

## When to use

Use this skill when you need sample test data from a client's Workday preprod tenant:
- Setting up a new client integration for testing
- Reproducing a bug that requires real candidate/requisition/employee IDs
- Validating HiredScore RAAS report connectivity for a client

## How to run

Parse the arguments from the invocation and pass them to the script:

```bash
python ~/.cursor/skills/hs-get-workday-test-data/scripts/get_test_data.py <client_name> <cell_id> [n_candidates] [n_reqs] [n_employees]
```

(Claude Code synced copy: `~/.claude/skills/hs-get-workday-test-data/scripts/get_test_data.py`)

## What it does

1. Fetches ATS integration config from the account-settings service for the given client + cell (preprod)
2. Authenticates via OAuth2 (refresh token flow) — exits with a clear error if auth fails
3. Calls the `application_updates` RAAS report with a date range starting at 60 days back, widening to 6 months then 1 year **only if** candidates or requisitions are still short (stops early once both are satisfied)
4. Extracts unique candidate IDs and requisition IDs from application records
5. Fetches **Workday WIDs** (32-char hex, e.g. `Hiring_Manager_ID` / `Recruiter_ID`) from the **`req_association`** report (`HiredScore_Requisition_Association` in http-requests-collections) — one lookup per requisition until enough are found. Does **not** return employee numbers (`*_Employee_ID` like `002002`).
6. Prints results to the terminal

Employee IDs are **best-effort**: if `req_association` is missing or returns no IDs, the script warns and still succeeds when candidates are available. Lookups stop after 10 requisitions or when the requested count is reached. HTTP requests time out after 120 seconds.

## Output format

```
──────────────────────────────────────────────────
Tenant:       my_tenant_impl
Environment:  preprod

Candidates (with applications):
  C100001
  C100002
  C100003

Requisitions:
  JR-00001
  JR-00002
  JR-00003

Employees (Workday WIDs, from req_association):
  6eb68bd4a7ef01a3bad596e7b901b622
  d35da4eac13d10011af38a5838100000
  a1b2c3d4e5f6789012345678abcdef01

  ⚠  Note: only found 2 employee Workday ID(s) (requested 5).
──────────────────────────────────────────────────
```

The warning line only appears when fewer results were found than requested.

## Troubleshooting

**"OAuth2 token request failed"** — the client_id/client_secret/refresh_token in the config are invalid or expired. Check the account-settings entry for this client.

**"application_updates report not configured"** — the `application_updates` key is missing from `reports_api_config`. Verify the client's ATS config in account-settings.

**"Could not extract candidate IDs from response"** — the script prints the available field names from the first record. Adjust the field name list in `get_test_data.py` (`CANDIDATE_FIELDS` / `REQ_FIELDS`) to match.

**No employee IDs but candidates found** — `req_association` may be unconfigured or the looked-up requisitions have no recruiter/manager fields. The script warns and continues. See `http-requests-collections` → Workday API → `Requisition Association`.

**Request timed out** — the RAAS call exceeded 120s (often a very large `application_updates` date range). Re-run; the script now stops widening once candidates and reqs are satisfied.

**No results after widening to 1 year** — the client's tenant may have no application activity. Try a different date range or verify the tenant has data.

## Requirements

- Python 3.13+
- No external dependencies (uses stdlib only)
- Must be on VPN or internal network to reach account-settings
