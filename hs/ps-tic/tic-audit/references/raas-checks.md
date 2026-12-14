# RaaS / API Canonical Checks

Source: HSPS Confluence — "03 | API & RaaS Validations"

---

## Prerequisites before running validations

| # | Check | What to verify |
|---|---|---|
| PR1 | ISSG export completed and validated | Client has configured ISSG and HiredScore ISU; use `/hs-issg-validate` skill to check |
| PR2 | OAuth credentials provided and saved | Client has sent `client_id`, `client_secret`, `refresh_token` and they're in Secret Manager |
| PR3 | `integration_config` branch merged to master | The config branch must be merged before validation tools will pick it up |
| PR4 | HiredScore Workday package migrated | Client has migrated the HS package including relevant RaaS reports |
| PR5 | Test requisition and candidate IDs available | Client provided, or retrieved via Bruno |
| PR6 | RaaS adjustments completed (preprod only) | Required before preprod validations |

---

## Quick connectivity test

Run via Internal Tools → Workday Integration Status.

| Result | Action |
|---|---|
| All fail | Go back to `config.yml` — check for typos, wrong tenant, wrong secrets. Also verify secrets in Secret Manager match what the client sent |
| Some fail, some pass | Proceed to Detailed Permission Monitor |
| All pass | Proceed to RaaS validations |

**Troubleshooting connectivity failures:**
- Double-check `config.yml`: misspelled field, copied wrong tenant from another client
- Verify secrets via Internal Tools — compare value against what the client sent
- If using RaaS: check that `ISU_HiredScore` is the report owner in the Workday tenant UI

---

## API validations (Detailed Permission Monitor)

Run via Internal Tools → Detailed Permission Monitor → APIs tab.

| # | API | Scope | Notes |
|---|---|---|---|
| A1 | `get_worker` | HCM only (not ATS) | Skip for ATS-only integrations |
| A2 | All other APIs | ATS + HCM | Use a test candidate with CV attachment and answered questionnaire |

For each API:
- Insert test candidate and job requisition IDs
- Check the boxes for the APIs to test
- Mark passed items in the checklist

---

## RaaS validations (Detailed Permission Monitor)

Run via Internal Tools → Detailed Permission Monitor → RaaS tab.

| RaaS | Required parameter | Notes |
|---|---|---|
| `req_association` | Job Requisition ID | |
| `application_questions` | Candidate ID | Candidate must have completed initial questionnaire |
| `candidate_history` | Candidate ID | |
| `business_steps` | `YYYY-MM-DD hh:mm -hhmm` + number of days | Try 30 days. Error message will show which business steps passed/failed |
| `users` | Workday ID | Use test requisition recruiter's WD ID: Related Actions → View IDs |
| `application_monitoring` | Job Requisition ID | |
| `application_updates` | `YYYY-MM-DD hh:mm -hhmm` + number of days | Try 30 days |
| `req_updates` | `YYYY-MM-DD hh:mm -hhmm` + number of days | Try 30 days |
| `internal_candidate_job_history` | Workday ID (HCM only) | |
| `internal_candidate_details` | Workday ID (HCM only) | |

---

## RaaS ownership check

| # | Check | What to verify | Fix |
|---|---|---|---|
| R1 | All RaaS reports owned by `ISU_HiredScore` | Check in Workday tenant UI or Permission Monitor | Transfer ownership to ISU for all reports in Workday |
| R2 | Custom report names match `config.yml` override | If client uses non-default names, the `config.yml` override file must list them | Update the `all_environments` config override |

---

## Permission error troubleshooting

### General permission errors in RaaS

1. Check if all reports are owned by `ISU_HiredScore`
2. After confirming ISU ownership, if errors persist → ISSG permission issue:
   - If you have UI access: go to the business object → Related Actions → View Security → Edit → add HiredScore ISSG
   - If no UI access: ask the client to update ISSG permissions or grant you the required UI access

### `Server raised fault: 'Processing error occurred. The task submitted is not authorized.'`

Example: `GET_POSITIONS` failing.

1. Go to Workday UI → search for the API task (e.g. `GET_POSITIONS`)
2. Identify the relevant task (rule out payroll/irrelevant functional areas)
3. Click "View Security" → check if HiredScore ISSG is under "Permitted Security Groups"
4. If ISSG is listed but still failing → check the ISSG's functional area scope:
   - Navigate to the ISSG details → second tab → filter for HiredScore
   - Review the "Scope (functional areas)" column — the relevant functional area (e.g. "Staffing") may be missing
   - Ask the client to add the missing functional area to the ISSG

---

## Report name checks

Default report names (if client has not overridden):

**ATS (8 reports):**

| Report key | Default name |
|---|---|
| `req_association` | `HiredScore_Requisition_Association` |
| `candidate_history` | `HiredScore_Candidate_History` |
| `application_questions` | `HiredScore_Application_Questions` |
| `application_status_events` | `HiredScore_Business_Steps` |
| `worker_by_id` | `HiredScore_Users` |
| `application_recovery_report` | `HiredScore_Application_Monitoring` |
| `application_updates` | `HiredScore_Application_Updates` |
| `requisition_updates` | `HiredScore_Requisition_Updates` |

**HCM (2 reports):**

| Report key | Default name |
|---|---|
| `internal_candidate_job_history` | `HiredScore_Internal_Candidate_Job_History` |
| `internal_candidate_details` | `HiredScore_Internal_Candidate_Details` |

If the client has custom report names, verify the `all_environments` override config matches exactly.
