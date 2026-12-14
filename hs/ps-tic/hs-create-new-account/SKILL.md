---
name: hs-create-new-account
description: Create a HiredScore Customer Tenant Provisioning Jira ticket in HSDLV by gathering required fields interactively or pre-filling from a Statement of Work (SOW) PDF when provided, validating inputs, and creating the ticket. Optionally moves the ticket to Selected for Development to trigger automated provisioning. Use when onboarding a new customer account.
---

## Invocation format

```
/hs-create-new-account
/hs-create-new-account <path-to-sow.pdf>
```

- No arguments — ask whether the user has a SOW to share, or gather all fields manually.
- With a SOW path — extract fields from the document first, then ask only for missing values.

## When to use

Invoke this skill when the user:
- Types `/hs-create-new-account` (with or without a SOW file path)
- Asks to create a new HiredScore customer account or tenant provisioning ticket
- Is onboarding a new client and needs an HSDLV provisioning ticket filed
- Provides a signed Workday/HiredScore Statement of Work for a new account

## Required MCPs

| MCP | Used for |
|-----|----------|
| `user-jira` (`executeApi`) | Create the HSDLV ticket and optionally transition it to Selected for Development. `executeApi` runs JavaScript server-side in the MCP sandbox. |

# HiredScore New Account Provisioning

Creates a new Customer Tenant Provisioning ticket in the [HSDLV Account Creation board](https://jira2.workday.com/secure/RapidBoard.jspa?rapidView=19896&projectKey=HSDLV) based on the template [HSDLV-52987](https://jira2.workday.com/browse/HSDLV-52987).

## Flow

1. **SOW (optional)** — if a SOW path was passed or the user has one, extract fields with `parse_sow.py`; ask only for `still_required` keys (see [references/sow-field-mapping.md](references/sow-field-mapping.md))
2. **Gather remaining inputs** — collect any fields not pre-filled from the SOW
3. **Validate with Python** — run `scripts/validate_provisioning.py` against the merged JSON; fix all reported issues before continuing
4. **Create ticket** — use the generated `create_issue_script` from `build-payload` with `user-jira` `executeApi`
5. **Optionally transition** — ask whether to move to "Selected for Development"; if yes, run `transition-script` output via `executeApi`
6. **Return the ticket URL**

Validation, normalization, Jira payload construction, and SOW parsing live under `scripts/provisioning/` (SOLID modules + CLI).

---

## Step 0: Statement of Work (optional)

**If no SOW path was provided**, ask once:

> Do you have a signed Statement of Work (SOW) PDF to use for this account? You can share the file path, attach the PDF, or say no to enter all fields manually.

**If the user provides a SOW** (path on invocation or in response):

```bash
SKILL_DIR="$(find ~/.cursor/skills/hs-create-new-account \
  ~/hiredscore/git/hs-ai-knowledge/skills/ps-tic/hs-create-new-account \
  2>/dev/null -maxdepth 0 -type d | head -1)"

python3 "$SKILL_DIR/scripts/parse_sow.py" extract --pdf "/path/to/sow.pdf"
```

Install PDF dependency on first use if needed:

```bash
python3 -m pip install -r "$SKILL_DIR/requirements.txt"
```

### Scanned / image-only PDFs

Many signed SOWs (including Workday procurement PDFs) have **no text layer**. When `extraction_quality` is `none` or key SOW labels are missing:

1. **Read the PDF visually** (open the file the user provided).
2. Extract values using [references/sow-field-mapping.md](references/sow-field-mapping.md).
3. Save a supplement JSON and re-run:

```bash
python3 "$SKILL_DIR/scripts/parse_sow.py" extract \
  --pdf "/path/to/sow.pdf" \
  --supplement /tmp/sow_supplement.json
```

### SOW → field mapping (summary)

| SOW source | JSON key |
|---|---|
| Customer Name | `account_name` |
| HiredScore / Hirescore Data Center Location | `hs_region` (`Germany`→`EU`, `United States`→`US`) |
| Country(ies) | `countries` |
| HiredScore Project Scope Table: Customer ATS / Customer CRM / Customer HCM | `ATS` / `CRM` / `HCM` in `integrations` (Description ≠ `N/A`) |

**Always ask** (never inferred from SOW): `customer_tenant_prefix`, prod/preprod WD data centers, prod/preprod WD tenants, `client_emails_list`, `company_type` (suggest `medium`).

Show the user what was pre-filled from the SOW, then ask **only** for keys in `still_required`.

**Ask one field at a time.** Walk through `still_required` in the order of the Step 1 table below — one question per message, wait for the user's answer before asking the next field. Do not batch multiple remaining fields into a single prompt.

---

## Step 1: Gather Remaining Inputs

Build a JSON object. Start from SOW `fields`, then fill gaps **one field at a time** as the user responds. Keys (snake_case):

| JSON key | Jira field | Notes |
|---|---|---|
| `account_name` | `ACCOUNT_NAME` | No `"` or `'`; trim whitespace |
| `customer_tenant_prefix` | `CUSTOMER_TENANT_PREFIX` | `^[a-z0-9]{1,26}$` |
| `hs_region` | `HS_REGION` | `EU` or `US` |
| `prod_wd_data_center` | `PROD_WD_DATA_CENTER` | See list below; shorthand `WD3` → `wd3-prod` |
| `preprod_wd_data_center` | `PREPROD_WD_DATA_CENTER` | See list below; shorthand `WD12` → `wd12-impl` |
| `production_wd_tenants` | `PRODUCTION_WD_TENANTS` | Non-empty free text |
| `preprod_wd_tenants` | `PREPROD_WD_TENANTS` | Non-empty; must differ from production |
| `countries` | `COUNTRIES` | String or array; blank allowed; see country rules |
| `client_emails_list` | `CLIENT_EMAILS_LIST` | Comma-separated emails |
| `company_type` | `COMPANY_TYPE` | `micro`, `small`, `medium`, `large`, `not_relevant` (default `medium`) |
| `integrations` | ATS/CRM/HCM fields | Array like `["ATS","HCM"]` or object `{"ats": true, "hcm": true}` |

`ENVS` is always `Preprod/Prod` — do not ask.

### Production WD data centers

```
wd1-prod   wd3-prod   wd5-prod   wd12-prod
wd103-prod wd107-prod wd108-prod wd115-prod
wd116-prod wd118-prod wd501-prod wd502-prod
```

### Preprod WD data centers

```
wd2-impl   wd3-impl   wd5-impl   wd12-impl
wd103-impl wd107-impl wd108-impl wd115-impl
wd116-impl wd118-impl wd501-impl wd502-impl
```

### Countries

- Leave blank if no countries are needed
- Accept comma-, semicolon-, or newline-separated input, or a JSON array
- Common aliases are normalized automatically (`United States` → `United States of America`, `Turkey` → `Türkiye`, `Republic of Korea` → `Korea, Republic of`)
- Names are validated against [references/valid-countries.md](references/valid-countries.md)

### Integrations

If not already set from the SOW, ask: "Which integrations are included? (select all that apply: ATS, CRM, HCM)"

The script maps selections to `workday` (lowercase) or empty string per integration field.

---

## Step 2: Validate with Python

```bash
python3 "$SKILL_DIR/scripts/validate_provisioning.py" validate --input /tmp/provisioning.json
```

- Exit `0` + `{"ok": true}` — proceed
- Exit `1` — show **all** `issues` to the user and collect corrections; re-run until clean

To build the Jira payload and `executeApi` script:

```bash
python3 "$SKILL_DIR/scripts/validate_provisioning.py" build-payload --input /tmp/provisioning.json
```

On success, the JSON output includes:
- `issue_payload` — REST body for `POST /rest/api/2/issue`
- `create_issue_script` — JavaScript to pass to `user-jira` `executeApi`

---

## Step 3: Create the Jira Ticket

Call `user-jira` `executeApi` with the `create_issue_script` from Step 2.

The API response contains `key` (e.g. `HSDLV-57999`). The ticket URL is `https://jira2.workday.com/browse/{key}`.

**Epic Link:** `customfield_10006` = `HSDLV-52401` (included in the generated payload).

---

## Step 4: Optionally Transition to "Selected for Development"

Ask: "Move this ticket to 'Selected for Development' to trigger automated provisioning? (yes / no)"

If yes:

```bash
python3 "$SKILL_DIR/scripts/validate_provisioning.py" transition-script HSDLV-57999
```

Run the printed JavaScript via `user-jira` `executeApi`.

---

## Step 5: Return

Print the ticket URL: `https://jira2.workday.com/browse/{key}`

---

## Example input JSON

```json
{
  "account_name": "Acme Corp",
  "customer_tenant_prefix": "acme",
  "hs_region": "US",
  "prod_wd_data_center": "WD3",
  "preprod_wd_data_center": "wd3",
  "production_wd_tenants": "acme",
  "preprod_wd_tenants": "acme2",
  "countries": ["United States", "Ireland"],
  "client_emails_list": "owner@acme.com,admin@acme.com",
  "company_type": "medium",
  "integrations": ["ATS", "HCM"]
}
```

---

## References

- [SOW field mapping](references/sow-field-mapping.md)
- [Valid WD Country Names](references/valid-countries.md)
- Template ticket: [HSDLV-52987](https://jira2.workday.com/browse/HSDLV-52987)
- [Account Creation Board](https://jira2.workday.com/secure/RapidBoard.jspa?rapidView=19896&projectKey=HSDLV&view=detail)
