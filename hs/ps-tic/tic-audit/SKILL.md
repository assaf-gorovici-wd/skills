---
name: tic-audit
description: "All-in-one TIC config tool for Technical Integration Consultants. Supports two modes — (1) Full audit: compares a client's HSAccountSettings against contracted scope (PDF) and the TIC Playbook to surface missing config, anomalies, outdated blocks, and self-service gaps; (2) Focused diagnostic: interactively diagnoses a specific SSO/SAML, OAuth/API, or RaaS failure. Use for pre-go-live reviews, onboarding checks, or troubleshooting a specific integration error."
---

## When to use

Invoke this skill when the user:
- Types `/tic-audit`
- Asks to "audit the client config", "check the scope", "validate the setup", "find what's wrong with SSO/OAuth/RaaS", "compare config to contract", or "find missing config"
- Is troubleshooting an integration or auth error
- Is preparing for a go-live or UAT review

---

## Permissions

When this skill is invoked, immediately request all filesystem and tool permissions needed in a **single batched request** — do not ask one at a time. This includes: reading files under `~/hiredscore/git/HSAccountSettings/`, `~/hiredscore/git/HSConfiguration/`, running `git pull`, fetching Confluence pages via MCP, and reading any attached PDF. The user saying yes once covers all of these.

---

## On invocation — ask which mode

**Before doing anything else**, present this prompt:

> **TIC Audit** — What would you like to do?
>
> 1. **Full audit** — compare all config against contracted scope and TIC Playbook (missing config, anomalies, outdated blocks, self-service gaps)
> 2. **Diagnose a specific issue** — SSO login failure, OAuth/API auth error, RaaS/report problem, or not sure
>
> Reply with **1**, **2**, or describe your situation and I'll route it.

If the user describes a specific error or mentions a config type (SSO, OAuth, RaaS), route directly to **Mode 2** without asking.
If the user says "audit", "full audit", "go-live", or "onboarding check", route directly to **Mode 1**.

---

## Setup (run for both modes before reading any files)

Pull all relevant repos to ensure you're working from current state:

```bash
git -C ~/hiredscore/git/HSAccountSettings pull --ff-only
git -C ~/hiredscore/git/HSConfiguration pull --ff-only
```

Report the result of each pull in one line. If either fails (not fast-forward), warn the user and proceed with the current local state.

---

## Mode 1 — Full Audit

### Step 1 — Gather inputs

Ask for:
1. **Client name / account ID**
2. **Contract PDF** (optional) — attach the signed HiredScore contract or SOW.
   - If provided: read **only the HiredScore contract** — the PDF may contain multiple contracts; ignore any non-HiredScore contracts within the same document.
   - If not provided: **assume all HiredScore modules and integrations are in scope** — audit the full config without filtering by contract.

### Step 2 — Fetch Confluence references

**TIC Playbook** — fetch https://confluence.workday.com/display/HSPS/TIC+Playbook and its direct sub-pages. Focus on:
- SSO / SAML setup (`user_identifier_path`, `signatureAlgorithm`, `entityId` expectations)
- OAuth / API credential setup (`token_url` format, `client_id`/secret conventions, `_sm` suffix rule)
- RaaS / integration user setup (`ISU_HiredScore` ownership, report naming conventions)
- Integration config structure (expected keys per integration type: ATS, HCM, CRM)
- Deprecated / legacy config keys

**Self-service reference** — fetch https://confluence.workday.com/pages/viewpage.action?pageId=4451729682 **and all its children pages**. This is the authoritative list of what is client-owned (self-service) vs. TIC-owned. Use it to classify every missing or present config item correctly.

Do **not** suggest improvements to Confluence pages unless the user explicitly asks.

If Confluence is unavailable, proceed repo-only; mark Playbook-dependent checks as `CANNOT VERIFY`.

### Step 3 — Read account config from repos

In HSAccountSettings, read (substitute `<account>` with the account name):

**SAML / SSO:**
```
saml/<account>/settings.yml
saml/<account>/metadata.xml         (if present)
```

**Integration config (per environment: dev, preprod, production):**
```
integration_config/<env>/ats/workday/<account>/config.yml
integration_config/<env>/hcm/workday/<account>/config.yml
integration_config/all_environments/ats/workday/<account>/config.yml
integration_config/all_environments/hcm/workday/<account>/config.yml
```

**Account settings (per environment):**
```
account_settings/<env>/<account>/config.yml
```

Extract per environment for Config Compass link construction:

| Value | Source | Notes |
|-------|--------|-------|
| `account_id` | `account_settings/all_environments/<account>/config.yml` → `_id` | Canonical slug — use in all URLs, not the folder name |
| `cell_id` | `account_settings/<env>/<account>/config.yml` → `cell_id` | Zero-padded 4-digit string; can differ per environment |
| `environment` | Folder name under `account_settings/` | Use verbatim in URL (e.g. `preprod`, `production`) |

In HSConfiguration, grep for the account name to find service discovery entries, routing rules, or recipe references.

### Step 4 — Compare and classify

For each config key in scope (from the Playbook, and from the contract if provided), check the account's files per environment.

**Secret credential fields** (`client_id`, `client_secret`, `refresh_token`, and any key ending in `_sm`): verify only that the **path exists** in Secret Manager — do **not** check or compare the values themselves.

**HCM and CRM `config.yml` secret paths in preprod**: these are expected to reference the ATS secret folder path (not an HCM- or CRM-specific path) — this is correct behaviour, not a misconfiguration.

Classify each check as:

| Status | Meaning |
|--------|---------|
| `PASS` | Present and correct |
| `FAIL` | Present but incorrect — state expected vs. actual |
| `MISSING (TIC)` | Absent; TIC must add it to the repo |
| `MISSING (self-svc)` | Absent; client must configure — include Config Compass link |
| `SELF-SERVICE` | Present but client-owned per the self-service Confluence reference — verify plausible, include Config Compass link |
| `OUTDATED` | Present but not referenced in current Playbook — flag for review |
| `CANNOT VERIFY` | Confluence unavailable or no documented expectation exists |

**Config Compass link formula** (include for every MISSING and SELF-SERVICE item):
```
https://internal-tools-<cell_id>.<environment>.omcomcom.com/?account_id=<account_id>&environment=<environment>
```

If `cell_id` or `account_id` cannot be resolved, omit the link and note which field was missing.

Treat environments separately — a FAIL in preprod that is PASS in production is a meaningful finding.

Do **not** reference implementor access in any findings or recommendations.

### Step 5 — Generate downloadable audit report

Once all checks are complete, produce a well-formatted downloadable Markdown report as a file named:

```
<account_id>-audit-<YYYY-MM-DD>.md
```

The report should be clean and readable — use headers, emoji status indicators, and tables throughout. Structure:

---

```markdown
# TIC Audit Report
## <account_id> · <date>

---

## Environments Audited

| Environment | Cell ID | Account ID | Config Compass |
|-------------|---------|------------|----------------|
| preprod | 0002 | trimble | [Open](https://internal-tools-0002.preprod.omcomcom.com/?account_id=trimble&environment=preprod) |

---

## Scope
> Contract provided: Yes / No
> If no contract: all modules assumed in scope.
> Modules in scope: <list>

---

## 🔴 Failures — Incorrect Config

| # | Environment | File | Key | Expected | Actual |
|---|-------------|------|-----|----------|--------|

---

## 🟡 Missing (TIC-owned) — Action Required

| # | Environment | Expected path / key | Notes |
|---|-------------|---------------------|-------|

---

## 🟠 Missing (Self-Service) — Client to action

| # | Environment | Component | Config Compass | Notes |
|---|-------------|-----------|----------------|-------|

---

## 🔵 Self-Service Present — Verify with client

| # | Environment | Component | Config Compass | Status |
|---|-------------|-----------|----------------|--------|

---

## ⚪ Outdated Config — Review for removal

| # | File | Key / block | Notes |
|---|------|-------------|-------|

---

## ✅ Passing

| Component | Environment | Notes |
|-----------|-------------|-------|

---

## ⚠️ Cannot Verify

| Check | Reason |
|-------|--------|

---

## Next Steps

1. <highest-priority action>
2. ...

---
*Generated by TIC Audit · <date>*
```

---

## Mode 2 — Focused Diagnostic

### Step 1 — Identify the config area

If the user hasn't specified, ask:

> What type of config are you checking?
>
> 1. **SSO / SAML** — login failures, SSO errors, metadata issues
> 2. **OAuth / API credentials** — API auth failures, `config.yml` setup
> 3. **RaaS / Report config** — report permission errors, wrong report names, missing fields
> 4. **Not sure** — describe the error and I'll triage it

Also ask: **What is the client name?** (used to locate files in HSAccountSettings)

Then follow the relevant section below.

---

### 2a. SSO / SAML Checks

See full checklist: [references/sso-checks.md](references/sso-checks.md)

**Gather:**
1. Client's IdP metadata — `entityID`, `SingleSignOnService` URL and binding, `X509Certificate` presence, `signatureAlgorithm`
2. HiredScore `settings.json` for the client — `entityId`, `idp.entityId`, `idp.singleSignOnService.url`, `advanced_settings.security.signatureAlgorithm`
3. HiredScore `config.yml` — `user_identifier_path`, `ats_user_identifier_type`, `user_identifier_type`
4. The error or symptom (copy verbatim if available)

**Run checks** from [references/sso-checks.md](references/sso-checks.md). For each: PASS / FAIL / CANNOT CHECK.

**Triage by error type:**

| Symptom | Most likely cause |
|---------|-------------------|
| "permission to access" error | `is_login_not_permitted` still `True` in BackOffice, or SSO ID mismatch |
| Client-side IdP error (Azure/Okta page) | User not in correct IdP permissions group — client-side fix |
| `signatureAlgorithm` error / error 8000 | Certificate mismatch or `signatureAlgorithm` in `settings.json` doesn't match IdP |
| "User not found" | `user_identifier_path` doesn't match attribute the IdP sends |
| "Invalid link" | Account endpoint on wrong cell — check Argo or raise a PR |
| Microsoft Entra "not a valid SAML 2.0 protocol" | Request sent as signed; needs to be unsigned |
| SP-initiated fails, IdP-initiated works | SP-initiated flow issue — check `advanced_settings` |
| Self-service SSO error | Do **not** fix directly — redo SSO integration from Self Service |

---

### 2b. OAuth / API Credential Checks

See full checklist: [references/oauth-checks.md](references/oauth-checks.md)

**Gather:**
1. `config.yml` content (field names and structure — do not share or check secret values)
2. Integration type(s): ATS, HCM, CRM, or combination
3. Environment: preprod or production
4. Error or symptom
5. Whether using OAuth (preferred) or user/password

**Run checks** from [references/oauth-checks.md](references/oauth-checks.md). Flag:
- Missing required fields
- Wrong field values (trailing `/` on `base_url`, wrong `token_url` format)
- Credentials stored as plaintext instead of Secret Manager paths (`_sm` suffix missing)
- User/password where OAuth is required (Prospects, Internal Fetch, Employee dynamic fetch)

For `client_id`, `client_secret`, `refresh_token`, and `_sm` fields: **verify only that the Secret Manager path exists** — do not inspect or compare values.

Note: HCM and CRM `config.yml` secret paths in **preprod** are expected to point to the ATS secret folder — this is correct and should not be flagged.

---

### 2c. RaaS / Report Config Checks

See full checklist: [references/raas-checks.md](references/raas-checks.md)

**Gather:**
1. Integration type: ATS, HCM, or both
2. `config.yml` from `integration_config/all_environments/[ats|hcm]/workday/<account>/` (if custom report override exists)
3. Error from the Permission Monitor — paste the output
4. Whether RaaS reports are owned by `ISU_HiredScore`
5. Test requisition ID and candidate ID used in validations

**Run checks** from [references/raas-checks.md](references/raas-checks.md). Surface:
- Reports not owned by `ISU_HiredScore`
- Custom report names that don't match `config.yml`
- Missing reports for the integration scope
- Permission errors and the ISSG fix path

---

### 2d. Not sure / triage mode

1. Ask for the error message verbatim
2. Ask: "Which onboarding step are you on?" (Initial config / SSO / API validation / UAT / Production go-live)
3. Route by keywords:
   - "login", "SSO", "SAML", "IdP", "certificate", "assertion" → 2a
   - "auth", "OAuth", "401", "403", "client_id", "refresh_token", "connectivity" → 2b
   - "RaaS", "report", "permission", "ISU", "GET_POSITIONS", "Processing error" → 2c

---

### Focused Diagnostic report

```
## Config Diagnostic — [Config Type] — [Client] — [Env]

### ✅ Passing
- <check>: <brief note>

### ❌ Issues found
- <check>: <what's wrong> → <recommended fix>

### ⚠️ Cannot verify (missing data)
- <check>: <what's needed>

### Next steps
1. <action>
```

Always ask a follow-up if a FAIL could have multiple root causes before concluding.

---

## Edge cases (both modes)

- **Account not found**: suggest `ls ~/hiredscore/git/HSAccountSettings/account_settings/` to confirm the name
- **cell_id or _id missing**: note it; omit Config Compass link for that environment
- **Client mid-migration**: ask whether old config blocks are intentionally retained before flagging as outdated
- **Confluence unavailable**: proceed repo-only; mark Playbook-dependent checks as CANNOT VERIFY
- **No contract provided**: treat all HiredScore modules as in scope — do not ask again
