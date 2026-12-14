# SOW field mapping

Use this reference when a Statement of Work (SOW) is provided for `/hs-create-new-account`.

## Workflow

1. Run automated extraction:

```bash
python3 "$SKILL_DIR/scripts/parse_sow.py" extract --pdf /path/to/sow.pdf
```

2. If `extraction_quality` is `none` or `partial`, read the SOW visually (many signed SOW PDFs are scanned images with no text layer). Build a supplement JSON with values you read, then re-run:

```bash
python3 "$SKILL_DIR/scripts/parse_sow.py" extract \
  --pdf /path/to/sow.pdf \
  --supplement /tmp/sow_supplement.json
```

3. Show the user what was pre-filled from the SOW, then ask **only** for keys listed in `still_required` — **one field per message**, in Step 1 table order. Merge SOW `fields` with user answers into `/tmp/provisioning.json`, then validate with `validate_provisioning.py`.

## Label → provisioning field

| SOW label / source | Provisioning JSON key | Notes |
|---|---|---|
| **Customer Name** | `account_name` | Strip trailing legal suffix such as `("Customer")` |
| **HiredScore Data Center Location** (also **Hirescore Data Center Location**) | `hs_region` | `Germany` / `Europe` / `EU` → `EU`; `United States` / `US` / `USA` → `US` |
| **Country(ies)** | `countries` | Comma- or semicolon-separated list; normalized by `validate_provisioning.py` |
| **HiredScore Project Scope Table** | `integrations` | See integration rows below |

## Integration scope (Project Scope table)

In **HiredScore Project Scope Table**, read the **Description** column for each integration row:

| Row label in SOW | Integration key |
|---|---|
| Customer ATS | `ATS` |
| Customer CRM | `CRM` |
| Customer HCM | `HCM` |

Include the integration when the Description value is **not** `N/A`. Exclude it when the Description is `N/A`.

## Fields never taken from SOW (always ask)

- `customer_tenant_prefix`
- `prod_wd_data_center`
- `preprod_wd_data_center`
- `production_wd_tenants`
- `preprod_wd_tenants`
- `client_emails_list`
- `company_type` (suggest default `medium` unless user overrides)

## Supplement JSON example

Use when the PDF is scanned and automated extraction cannot read the body:

```json
{
  "account_name": "Airbus SAS",
  "hs_region": "EU",
  "countries": ["France", "Germany", "Spain", "United Kingdom"],
  "integrations": ["ATS", "HCM", "CRM"]
}
```

Keys match the provisioning JSON used by `validate_provisioning.py`.
