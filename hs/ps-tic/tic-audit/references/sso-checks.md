# SSO / SAML Canonical Checks

Source: HSPS Confluence — "02 | SSO Configuration"

---

## Metadata file checks

| # | Check | What to verify | Common failure |
|---|---|---|---|
| M1 | File starts with `<EntityDescriptor` | First line of XML must be the EntityDescriptor tag. No comment line above it. | Client sent a URL response with a browser comment prepended — strip the comment |
| M2 | Filename is lowercase | The `.xml` filename must be all lowercase before uploading to Jenkins | Mixed case causes the Jenkins job to silently fail |
| M3 | `entityID` is present | `EntityDescriptor entityID="..."` must be populated | Missing entityID → IdP can't be identified |
| M4 | `SingleSignOnService` URL present | `SingleSignOnService` binding and `Location` must be present | Missing → SP can't redirect to the right IdP endpoint |
| M5 | Certificate present | `X509Certificate` block present under `KeyDescriptor use="signing"` | Missing cert → signature validation fails |
| M6 | `signatureAlgorithm` noted | Check `ds:SignatureMethod Algorithm=` in the metadata — note the value for M10 | |

---

## settings.json checks

| # | Check | What to verify | Common failure |
|---|---|---|---|
| S1 | `idp.entityId` matches client metadata `entityID` | Must be identical, character-for-character | Copy-paste errors; trailing slashes |
| S2 | `idp.singleSignOnService.url` matches `SingleSignOnService Location` | Must match exactly | Wrong environment URL (e.g., prod URL in preprod settings) |
| S3 | `entityId` URL format is correct | Format: `https://<clientname>.<env>.hiredscore.com/<clientname>/saml_sp/metadata` (cell) or `https://cloud[-preprod|-de].hiredscore.com/<clientname>/saml_sp/metadata` (legacy) | Wrong subdomain or clientname mismatch |
| S4 | `advanced_settings.security.signatureAlgorithm` matches IdP metadata | Must be the same algorithm as in M6 | Mismatch → error 8000 / signature validation failure |
| S5 | File is up to date | Auto-handled: `git pull` runs on skill invocation — always checking latest master | |
| S6 | Folder structure: `saml/[ACCOUNT_ID]/[ENV]/settings.json` | Correct path must exist | Wrong folder path causes "invalid link" errors |

---

## config.yml checks (SSO-related fields)

| # | Check | What to verify | Common failure |
|---|---|---|---|
| C1 | `user_identifier_path` is defined | Must be set (e.g., `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress`) | Not set → SSO ID can't be extracted from SAML assertion |
| C2 | `user_identifier_path` matches the attribute the IdP sends | Compare with client's IdP attribute mapping configuration | IdP sends `email`, we expect `emailaddress` → user not found |
| C3 | For Workday: `ats_user_identifier_type` = `sso_id` | Must be `sso_id` for Workday integrations | Defaults to wrong type → SSO ID not matched to HiredScore user |
| C4 | For Workday: `user_identifier_type` = `sso_id` | Same as above | |
| C5 | File path: `account_settings/[ENV]/[ACCOUNT_ID]/config.yml` | Correct environment and account | Wrong environment config applied |

---

## BackOffice checks

| # | Check | What to verify | Common failure |
|---|---|---|---|
| B1 | Test user created in BackOffice before client tests | Use "Create Custom User" tab — not the default Create tab | No user → SSO assertion has no matching HS account |
| B2 | `is_login_not_permitted` set to `False` | Must be changed from default `True` after user creation | Forgotten → "permission to access" error even with valid SSO |
| B3 | User's SSO ID matches the value the IdP will send | The SSO ID field in BackOffice must match the exact attribute value from the IdP | Mismatch → "user not found" |

---

## SP vs IdP initiated

| # | Check | What to verify |
|---|---|---|
| SP1 | Identify whether the product requires SP-initiated | Embedded Fetch **requires** SP-initiated; standard login supports both |
| SP2 | If SP-initiated fails but IdP-initiated works | Check `advanced_settings` for SP-initiated configuration issues |

---

## Self-service SSO

| # | Check | What to verify |
|---|---|---|
| SS1 | Was the SSO set up via Self Service? | If yes and there's an error: **do not fix code directly** — redo the SSO integration from Self Service in Workday |
