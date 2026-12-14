# OAuth / API Credential Canonical Checks

Source: HSPS Confluence — "01 | Initial Account Configuration"

---

## config.yml — OAuth (preferred)

Required fields and format for **OAuth** configuration:

| # | Field | Expected format / value | Common failure |
|---|---|---|---|
| O1 | `base_url` | Workday tenant base URL — e.g. `https://wd2-impl-services1.workday.com/ccx/service/<tenant>`. **No trailing `/`** | Trailing slash causes 404; copy from RaaS report → Related Actions → Web Services → View URL → WSDL |
| O2 | `tenant` | The tenant name extracted from the Workday URL after `workday.com/` — e.g. `swinerton2` | Including the full URL instead of just the tenant name |
| O3 | `username` | Default: `ISU_HiredScore`. If client uses a different ISU name with spaces, replace spaces with `+` | Wrong ISU name → auth fails silently |
| O4 | `token_url` | `https://wd2-impl-services1.workday.com/ccx/oauth2/<tenant>/token` | Tenant name missing or wrong; wrong Workday domain for the region |
| O5 | `grant_type` | Must be `refresh_token` | Any other value breaks OAuth flow |
| O6 | `client_id_sm` | Path format: `integration_config/<ENV>/ats/workday/<ACCOUNT_ID>/config/client_id` | Raw value instead of SM path; wrong environment in path |
| O7 | `client_secret_sm` | Path format: `integration_config/<ENV>/ats/workday/<ACCOUNT_ID>/config/client_secret` | Same as above |
| O8 | `refresh_token_sm` | Path format: `integration_config/<ENV>/ats/workday/<ACCOUNT_ID>/config/refresh_token` | Same as above |

> **Secret Manager path rule:** Fields ending in `_sm` must contain a path to the secret, **not the actual secret value**. If a raw value is found in the config, the secret must be moved to Secret Manager and the field updated to the path.

---

## config.yml — User/Password (alternative, limited)

| # | Field | Expected format / value | Common failure |
|---|---|---|---|
| P1 | `base_url` | Same as O1 | Same |
| P2 | `tenant` | Same as O2 | Same |
| P3 | `username` | ISU username | Same as O3 |
| P4 | `password` | Should be stored in Secret Manager, not inline | Raw password in config is a security risk |

> **Important limitations of user/password:** The following features **require OAuth** and will not work with user/password:
> - Prospects
> - Internal Fetch
> - Employees / dynamic fetch
>
> If these features are in scope, escalate to get OAuth credentials from the client.

---

## File path checks

| # | Check | Expected path | Common failure |
|---|---|---|---|
| F1 | Environment-specific config location | `HSAccountSettings/integration_config/<ENV>/<INTEGRATION_TYPE>/workday/<ACCOUNT_ID>/config.yml` | Wrong `<ENV>` or `<INTEGRATION_TYPE>` folder |
| F2 | All-environments report override (if custom report names) | `HSAccountSettings/integration_config/all_environments/ats/workday/<ACCOUNT_ID>/config.yml` | Missing override file when client uses custom report names |
| F3 | HCM report override (if applicable) | `HSAccountSettings/integration_config/all_environments/hcm/workday/<ACCOUNT_ID>/config.yml` | Same as above |
| F4 | `<ACCOUNT_ID>` consistent across all integration types | Same account ID used for ats/, hcm/, crm/ folders | Different account IDs per integration type causes lookup failures |

---

## Scope checks

| # | Check | What to verify |
|---|---|---|
| SC1 | CRM folder only created if WD CRM prospects are in scope | Do **not** create a `config.yml` under `crm/` unless explicitly needed |
| SC2 | Correct integration types have config files | ATS config → `ats/workday/<ACCOUNT_ID>/config.yml`; HCM → `hcm/workday/<ACCOUNT_ID>/config.yml` |

---

## Branch and PR checks

| # | Check | What to verify |
|---|---|---|
| PR1 | Branch created from latest master | `git pull` before creating the branch |
| PR2 | Commit message follows convention | `HSDLV-XXXXX <Client Name> <env> <integration>` |
| PR3 | PR reviewer set to `HiredScore/hssolutionarchitects` | Must be assigned before merge |
| PR4 | PR posted in TIC PIR pull request Slack channel | Required before approval |

---

## Secret Manager verification

After saving secrets, verify via Internal Tools or Argo that the values exist at the exact paths specified in `config.yml`. Common issues:

- Secret saved to wrong path (environment typo)
- Secret saved but `_sm` field in config points to a different path
- Secret value has whitespace or newline appended
