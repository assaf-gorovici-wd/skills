# TIC Audit — Check Catalogue

This file catalogues the individual checks run during a TIC Audit. The audit logic in `SKILL.md` references this file for the full check list; update here when the TIC Playbook changes.

---

## Pass 1 — Missing scope checks

For each contracted component, verify the following config keys exist and are non-null/non-false.

| Component | Required config key(s) | Notes |
|-----------|------------------------|-------|
| SSO / SAML | `sso.enabled`, `sso.idp.entityId`, `sso.idp.singleSignOnService.url` | Must all be present if SSO is in scope |
| OAuth / API auth | `oauth.client_id`, `oauth.client_id_sm`, `oauth.token_url` | Prefer `_sm` (Secret Manager) variants |
| RaaS / HCM integration | `raas.base_url`, `raas.integration_system_user` | Required for any HCM data flow |
| ATS integration | `ats.type`, `ats.base_url` | `ats.type` must match the contracted ATS |
| Sourcing module | `sourcing.enabled` | Must be `true` if Sourcing is contracted |
| Screening module | `screening.enabled` | Must be `true` if Screening is contracted |
| Scheduling module | `scheduling.enabled` | Must be `true` if Scheduling is contracted |
| Analytics module | `analytics.enabled` | Must be `true` if Analytics is contracted |
| Internal Mobility | `internal_mobility.enabled` | Must be `true` if IM is contracted |
| CRM integration | `crm.type`, `crm.base_url` | Required if CRM integration in scope |

> **Note:** The exact key paths vary by HSACCOUNT schema version. If a key is not found at the path above, search for the component name as a top-level or nested key and flag if absent.

---

## Pass 2 — Anomaly checks

| Check | Expected pattern | Common anomaly |
|-------|-----------------|----------------|
| URL format | No trailing slash; production domain (not staging/preprod) | Trailing `/`, `preprod.` prefix in prod env |
| Secret Manager paths | Credential keys end in `_sm` | Plaintext secret value stored directly |
| Account ID consistency | Account ID matches across all references in the file | Typo or copy-paste error from another client |
| Environment flag | `environment: production` in prod; `preprod` in preprod | Mismatch between env flag and actual deployment |
| Feature flags vs contract | No feature enabled beyond contracted scope | Extra modules enabled (may indicate test config left over) |
| Token URL format | `https://<tenant>.workday.com/ccx/oauth2/<tenant>/token` | Wrong tenant name, missing `/token` suffix |
| Base URL format | `https://<tenant>.workday.com/ccx/service/<tenant>` | Wrong tenant, wrong path segment |

---

## Pass 3 — Outdated / irrelevant config keys

Keys that appear in client configs but are **no longer referenced in the TIC Playbook** are candidates for removal. The skill should flag them; the TIC decides whether to clean up.

Common examples (update this list as the Playbook evolves):
- Legacy `v1_api.*` blocks (superseded by OAuth flow)
- `legacy_sso.*` keys (pre-SAML 2.0 config)
- `webhook.v1.*` keys (deprecated in favour of event streaming)
- Any key with a `_deprecated` or `_legacy` suffix

---

## Pass 4 — Self-service items

All components require the client to complete their side of the setup. The TIC verifies completion but does **not** configure the client's systems directly.

| Component | What the client must do | How to verify |
|-----------|------------------------|---------------|
| SSO / SAML | Configure IdP metadata in Workday; provide SP metadata to HiredScore | Request IdP metadata XML; confirm entity IDs match |
| OAuth app | Register HiredScore OAuth app in Workday tenant; provide `client_id` and `client_secret` | Check `client_id` is populated in config; confirm secret is in Secret Manager |
| RaaS user | Create `ISU_HiredScore` integration system user in Workday; assign correct security groups | Run Permission Monitor; confirm user exists and owns required reports |
| API endpoint allowlist | Client's firewall / network team allowlists HiredScore IP ranges | Ask client's IT to confirm; check connectivity test result |
| ISSG security groups | Client Workday admin applies ISSG export permissions | Validate with hs-issg-validate skill |
