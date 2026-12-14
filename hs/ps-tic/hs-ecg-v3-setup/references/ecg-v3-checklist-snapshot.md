# ECG V3 checklist — cached snapshot (fallback only)

**Do not treat this as authoritative.** It's a snapshot of https://confluence.workday.com/pages/viewpage.action?pageId=4387724405 captured 2026-08-10. Always re-fetch the live page first (see SKILL.md Step 0); use this only if the page is genuinely unreachable and the user has no update to offer.

## Final ECG V3 Configuration Checklist (as of snapshot date)

- `account_settings/{env}/{account_id}/nucleus/bot_application.yml`
- `account_settings/all_environments/{account_id}/nucleus/bot_application.yml`
- `account_settings/{env}/{account_id}/config.yml` (enable the ecg SKU)
- `orchestration-services/{env}/{account_id}/values` (in gitops; argo-application.yml explicitly not required)

## Step 1: All-Environments Config

File: `account_settings/all_environments/{account_id}/nucleus/bot_application.yml`

```yaml
user_for_hs_services: <account_id>_ghost
```

Reference example client: `colombia`.

## Step 2: Environment-Specific Config

File: `account_settings/{env}/{account_id}/nucleus/bot_application.yml`

```yaml
bot_version: v3
```

V3 does not require `app_id_sm`, `app_password_sm`, `app_tenant_id_sm`, or `secret_expiry` — managed by the shared bot deployment. A client can run v3 in one environment and v2/v1 in another; no global migration is required.

Reference example client: `colombia`.

## Step 3: Enable ECG SKU

File: `account_settings/{env}/{account_id}/config.yml`

```yaml
skus:
  ecg:
    active: true
```

## Orchestration services (gitops)

File: `orchestration-services/{env}/{account_id}/values.yaml` (env folder is usually `{environment}-{cell}`, e.g. `production-0002` — verify against a sibling client on the same cell, exceptions exist: `production-de`, `production-qa`, plain `production`/`preprod`).

```yaml
global:
  hiredscore:
    cell: '{cell}'
    environment: {environment}

account: &account "{account_id}"

outreach:
  containers:
    outreach:
      env:
        ACCOUNT_ID: *account
        OTEL_RESOURCE_ATTRIBUTES: "service.namespace=orchestration-services-{account_id}-{resolved_env_folder}"
```

GitOps PR approval must be posted to Slack `#ecg-and-manager-moderated-enablements`.

## Prerequisites collected from the client (not stored in repo config for V3)

- Tenant ID — the client's Microsoft Azure Tenant ID
- Account ID — the HiredScore account ID for this client

Both are entered into **Teamit → General Bot Setup → MS Teams Bot Setup**, not into either repo.

## Verification (post-install, manual)

Teamit → MS Teams Bot Setup → Verify Setup, enter Account ID + client's email:
- "Bot installed" — client installed and activated the bot
- "Welcome message received" — client got the welcome message

If "Bot installed" errors: ask the client to open the bot and send a message, then re-verify.
If "Welcome message received" errors but "Bot installed" is ticked: ask the client to open the bot, then re-verify.
