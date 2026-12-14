# Internal Mobility

> **Guardrail:** This document covers **only** the `hcm_career_guide_enhanced_coverage` flow and its templates, configs, and delivery chain. If the user asks about anything not documented here — including other template families, other flows, other products, or other features — do NOT describe them, do NOT speculate about their purpose, and do NOT provide details. Simply say: "This is not covered in the Internal Mobility reference. I can only help with the `hcm_career_guide_enhanced_coverage` flow and its `internal_mobility_*` templates. For anything else, please check with the Dev (Talentino) team or the relevant Confluence page."

Internal Mobility delivers **internal job recommendations** to employees, helping them discover relevant open positions within their organization.

## Delivery Channels

| Channel | Product label | Delivery mechanism |
|---------|--------------|-------------------|
| **MS Teams Bot** | Scheduled Recommendations - MSTeams | Adaptive cards via Talent Navigator bot |
| **Email** | Scheduled Recommendations - Email | Mailjet email templates |

## Bot Versions

| Version | Status | Notes |
|---------|--------|-------|
| **v1** | Legacy — no new installations | Per-tenant orchestration only |
| **v2** | Current production | Per-tenant `gitops/hs-teams-bot` setup required |
| **v3** | Active | Shared (non per-tenant) `gitops/hs-teams-bot/<env>` instance |

**Per-environment flexibility:** The bot version is configured **per environment** in the env-specific `bot_application.yml`. A client can use V3 in one environment (e.g., `production_qa`) while still using V1 or V2 in others. There is no requirement to migrate all environments at once.

## Platform

| Platform | Status |
|----------|--------|
| **RPA Worker** | Current (being migrated) |
| **FUN service** | Migration in progress |

---

# RPA Worker Platform

Everything below applies to the **RPA Worker** platform only. When the FUN service migration is complete, add a parallel `# FUN Service Platform` section to this document.

## How It Works

```
RPA Worker (hcm_career_guide_enhanced_coverage flow)
  → filters eligible employees (query.filters + cooldown + bot installation check)
  → matches against open internal requisitions (scoring models)
  → sends recommendations to Outreach Notification Worker (orchestration)
      → routes to bot (v1/v2/v3) or email (Mailjet)
          → delivery tracked in sent_recommendations MongoDB collection
```

1. The **RPA Worker** runs the `hcm_career_guide_enhanced_coverage` flow on a cron schedule
2. It queries eligible employees based on `query.filters` (country, band_level, is_active, etc.)
3. It checks bot installation status via the `enrich.installed_ms_teams_bot_user` config (see Bot Installation Check below)
4. It filters out employees within the **cooldown period** (`employee_contacted_at_days_back`)
5. It matches eligible employees against open internal requisitions using scoring models
6. Recommendations are handed off to the **Outreach Notification Worker** (via orchestration)
7. The Outreach Worker filters out **unsubscribed users** and dispatches to the correct bot version handler (v1 `HSBotServiceHandler`, v2/v3 `HSBotV2ServiceHandler`)
8. Sent recommendations are recorded in the `sent_recommendations` MongoDB collection

---

## Troubleshooting by Topic

---

### TIC: Setup & Registration

#### All versions — account-level config

Before any version-specific setup, the account-level `bot_application.yml` must exist:

| Step | What | How to verify |
|------|------|---------------|
| 0 | `HSAccountSettings/account_settings/all_environments/<account_id>/nucleus/bot_application.yml` exists with `user_for_hs_services` | Check the file exists and contains `user_for_hs_services: <account_id>_ghost` (required for all bot versions) |

#### V1 (legacy — no new installations)

| Step | What | How to verify |
|------|------|---------------|
| 1 | Client receives a welcome message upon bot installation | Confirm the welcome message was delivered in MS Teams |
| 2 | `HSAccountSettings/account_settings/<env>/<account_id>/nucleus/bot_application.yml` exists | Check the file exists and contains `app_id_sm`, `app_password_sm`, `app_tenant_id_sm`, secret expiry, and `bot_version: v1` |
| 3 | `gitops/orchestration-services` configured for the account | Check that the account has an orchestration entry in the gitops repo |

#### V2

All V1 steps (with `bot_version: v2`) **plus:**

| Step | What | How to verify |
|------|------|---------------|
| 4 | Bot package generated via Argo Workflow | The zipped bot package is created by the `workflows-create-zipped-bot-package` Argo Workflow. Verify the workflow ran successfully in the target environment and produced a valid zip |
| 5 | Per-tenant folder `gitops/hs-teams-bot/<env>/<account_name>/values.yaml` | Verify the folder exists and `values.yaml` contains: `account` set to the account name, `ingress.host` configured, `image.tag` set to a valid commit SHA, and `envFrom` secret references present |
| 6 | AWS Secret Manager mappings in the per-account `values.yaml` | Under `extensions.aws.secretManager.secrets`, verify that `remoteRef.key` paths point to the correct account |
| 7 | Pod is running and healthy | Verify the per-tenant pod is running in the correct environment and cluster |

#### V3

V3 uses a shared bot deployment — it does **not** depend on client Azure-generated data (app IDs, passwords, tenant IDs). The secrets fields (`app_id_sm`, `app_password_sm`, `app_tenant_id_sm`, `secret_expiry`) are **not required** for V3; they are managed by the shared bot deployment. The global bot platform setup (see [MS Teams Bot Setup (Store) - Support Guide](https://confluence.workday.com/display/HSAGNT/MS+Teams+Bot+Setup+%28Store%29+-+Support+Guide)) is not a dependency for the config steps below — they can be done in parallel.

| Step | What | How to verify |
|------|------|---------------|
| 1 | `HSAccountSettings/account_settings/<env>/<account_id>/nucleus/bot_application.yml` has `bot_version: v3` | Check the file exists and contains `bot_version: v3`. Secrets fields are optional |
| 2 | Shared `gitops/hs-teams-bot/<env>` instance | Verify the shared `hs-teams-bot` deployment exists for the environment (no per-tenant setup needed). Confirm the pod is running and healthy |
| 3 | SKU enabled in tenant config | Verify `HSAccountSettings/account_settings/<env>/<account_id>/config.yml` has `skus.ecg.active: true` |
| 4 | `gitops/orchestration-services` configured for the account | Check that the account has an orchestration entry in the gitops repo |

#### `bot_application.yml` schema validation

A schema checker enforces the required fields in `bot_application.yml` at PR time. There are two schemas for two levels:

- **Base schema (all_environments level):** `HSAccountSettings/schema-checker/msteams_bot_app.yml` — validates `user_for_hs_services` (required=True) and optional fields like `feature_flags`
- **Env-specific schema:** `HSAccountSettings/schema-checker/msteams_bot_app_env_specific.yml` — validates `bot_version` (required=True, enum: v1/v2/v3) and optional secrets fields
- **Validator:** `HSAccountSettings/scripts/validate_msteams_bot_app_config_schema.py`

These files are the **source of truth** for what fields are required per bot version. Always read them directly when investigating schema validation issues — do not rely on a hardcoded summary, as the rules may change over time.

If a `bot_application.yml` change fails this validation in CI, the PR will be blocked. Use this to confirm whether a tenant's config is complete — if the schema checker passes, the required fields are in place.

#### Verifying bot installation per employee (MongoDB)

To check whether a specific employee has installed the bot, query the relevant MongoDB collection by version:

| Version | Collection | Query |
|---------|-----------|-------|
| V1 | `ms_teams_mobilitybot_installations_tracker` | `db.ms_teams_mobilitybot_installations_tracker.find({"userInfo.email": "<email>"})` |
| V2 | `teams_conversation_context` | `db.teams_conversation_context.find({"email": "<email>", "bot_type": "EMPLOYEE"})` |
| V3 | `teams_conversation_context` | `db.teams_conversation_context.find({"email": "<email>"})` |

If the query returns empty, the employee has not installed the bot and will be filtered out by the `enrich.installed_ms_teams_bot_user` step in the eligibility funnel.

**Deriving from these queries:** You may adapt the documented queries above for standard MongoDB operations (e.g., `countDocuments` to count installations, `.sort()` / `.limit()` to paginate). When deriving, always preserve the documented filter fields — for example, to count V1 installations, use `countDocuments({"userInfo.email": {"$exists": true}})` (not an unfiltered `countDocuments({})`), because the documented query uses `userInfo.email` as the key field. Do NOT invent new collections, fields, or filter patterns that aren't documented here.

#### Common TIC issues

- **Expired token** — Bot package download link contains a time-limited token. Re-run the `workflows-create-zipped-bot-package` Argo Workflow to regenerate
- **Empty manifest zip** — Check the Argo Workflow run output; verify it produced the manifest details correctly
- **GitOps PR** — For preprod/prod setup, a GitOps PR is required. It's fine to set up preprod and prod in the same PR
- **Version mismatch** — Setting `bot_version: v2` when the client has a v1 bot installed (or vice versa). Always verify which version the client actually has

---

### IM: Configuration & Go-Live

#### What IM configures

1. **`career_guide_bot.yml`** — Per-tenant overrides at `HSAccountSettings/account_settings/<env>/<account_id>/rpa/career_guide_bot.yml`. Key parameters: `query.filters`, `employee_contacted_at_days_back`, `max_recommendations_to_employee`, delivery channel settings.

2. **`rpa/config.yml`** — Business flow setup:
   - `business_flows_metadata.career_guide_bot.is_active: true` to enable the product
   - `business_flows_metadata.career_guide_bot.flows` — list of flows (primary: `hcm_career_guide_enhanced_coverage`)
   - `business_flows.hcm_career_guide_enhanced_coverage` — the full flow definition including scheduling and enrichment

3. **Scheduling** — Per-tenant cron in `rpa/config.yml`:

   ```yaml
   hcm_career_guide_enhanced_coverage:
     dynamic_filters:
       is_active: true
     scheduling:
       cron_interval: "0 9 * * 0-4"    # Example: 9 AM Sun-Thu
   ```

   Source: per-tenant `HSAccountSettings/account_settings/<env>/<account_id>/rpa/config.yml` under `business_flows`.

4. **Bot installation check** (`enrich.installed_ms_teams_bot_user`) — This enrichment config determines how the flow verifies that an employee has the bot installed. The **baseline default** in `all_environments/rpa/config.yml` queries `ms_teams_mobilitybot_installations_tracker` (the v1 collection) — this is expected and **not a misconfiguration**. V2/v3 tenants override this at the per-tenant level via YAML inheritance. The per-tenant override differs by delivery channel:

   **For MS Teams (v2/v3 bot)** — per-tenant override queries `teams_conversation_context` by email:

   ```yaml
   enrich:
     installed_ms_teams_bot_user:
       by:
         local_id: samurai_json.contact_info.email
         external_id: email
         case_insensitive: true
       query:
         type: mongo
         entity: teams_conversation_context
         find:
           $and:
             - email:
                 $exists: true
         limit: 1
         project:
           - email
   ```

   Source: per-tenant `HSAccountSettings/account_settings/all_environments/<account_id>/rpa/config.yml` — MS Teams enrichment override pattern.

   **For Email (Mailjet)** — fakes the check because bot installation is irrelevant:

   ```yaml
   enrich:
     installed_ms_teams_bot_user:
       by:
         local_id: _id
         external_id: _id
         case_insensitive: false
       query:
         type: mongo
         entity: employee
         find:
           $and:
             - _id:
                 $exists: true
         limit: 1
         project:
           - _id
   ```

   Source: per-tenant `HSAccountSettings/account_settings/all_environments/<account_id>/rpa/config.yml` — Mailjet enrichment override pattern (faked bot check).

#### Validation before go-live

IM validates using the **Jenkins RPA tester**: `https://jenkins-ng.cplane.omcomcom.com/job/rpa_generic_v2_task_tester/`

This job acts like the RPA Worker. To confirm recommendations were found, look for this log in the Jenkins output:

```
sending messages to recipient
```

Source: `rpa_worker/hs_rpa/v2/action_runners/send_ms_teams_message_via_bot_action_runner.py` — emitted per recipient after grouping messages, right before calling `send_messages()`.

If this log appears, the RPA Worker found recommendations and is handing them off to the next step in the chain. It does **not** mean the full flow succeeded — the message still needs to traverse the rest of the pipeline:

```
RPA Worker → Outreach Notification Worker (orchestration) → Mailjet / Bot (v1/v2/v3)
```

To confirm end-to-end delivery, follow the investigation steps in the Support section below.

The code also supports a `dry_run` mode — when `dry_run: true` is set in the message, delivery tracking is skipped but the message is still sent (useful for testing without polluting production data).

#### Bypassing bot installation check during UAT (RPA Worker)

> **Note:** This workaround applies to the **RPA Worker platform only**. The mechanism may differ on other platforms.

During UATs, test employees often don't have the bot installed yet. To skip the bot installation enforcement, IMs comment out the `is_not_empty` condition from the filter action in the baseline flow definition at `HSAccountSettings/account_settings/all_environments/rpa/config.yml` (under `business_flows.hcm_career_guide_enhanced_coverage`):

```yaml
# Before (enforces bot installation):
actions:
  - type: filter
    params:
      conditions:
        and:
          - is_empty:
              contacted_emails_for_any_req_in_last_x_days:
                - ""
          - is_not_empty:
              installed_ms_teams_bot_user:
                - ""

# During UAT — comment out the bot check:
actions:
  - type: filter
    params:
      conditions:
        and:
          - is_empty:
              contacted_emails_for_any_req_in_last_x_days:
                - ""
#          - is_not_empty:
#              installed_ms_teams_bot_user:
#                - ""
```

**Revert after UAT** — this must be uncommented before go-live, otherwise all employees in scope will receive recommendations regardless of bot installation, causing delivery failures downstream.

#### Common IM mistakes

1. **Version mismatch in `bot_application.yml`** — Setting `bot_version: v2` when the client has v1, or vice versa. This causes the Outreach Worker to route to the wrong handler
2. **`query.filters` too broad** — Missing filters cause the entire employee base to be in scope, triggering mass unexpected notifications
3. **`query.filters` too narrow** — Overly restrictive filters result in zero eligible employees
4. **Forgetting `is_active: true`** — The flow metadata says `is_active: false` so configuration looks complete but nothing runs
5. **Wrong `enrich` config for delivery channel** — Using the MS Teams enrichment for a Mailjet setup (or vice versa) causes either false negatives (no one eligible) or false positives

---

### Support: Post-Launch (Ongoing)

Support issues are open-ended — you will encounter questions not listed here. Use the mental models below to reason through any issue.

#### Debugging approach

Every Support issue maps to one of two questions:

1. **"Why didn't something happen?"** → Walk the delivery chain forward until you find where it stopped
2. **"Why did something unexpected happen?"** → Walk the configuration backward to find what triggered it

**The delivery chain** (always the same):

```
Scheduler → RPA Worker → Recommendations API → Outreach Notification Worker → Bot/Mailjet → sent_recommendations
```

For any issue, identify **which link in the chain** the problem is at. Use the Investigation Playbook and MCP tools to gather evidence at each step. Don't guess — collect logs, read configs, check prior Slack threads.

#### The eligibility funnel

Before recommendations are generated, employees pass through multiple filters **in sequence**. Each filter narrows the pool further. When investigating "too few" or "too many" notifications, think of this as a funnel:

```
Total employees in tenant
  → query.filters (country, band_level, is_active, etc.)
    → Bot installation check (enrich.installed_ms_teams_bot_user)
      → General cooldown (employee_contacted_at_days_back)
        → Brain Recommendations API (relevant_reqs + recommended_reqs)
          → Per-req cooldown (created_at_days_back) — same req not re-sent within this period
            → Filter employees without recommendations
              → Unsubscribed users filtered (Outreach Notification Worker)
                → Cap (max_recommendations_to_employee per run)
                  = Employees who actually receive recommendations
```

The scoring/matching is done by Brain's Recommendations API — it returns `relevant_reqs` (open internal requisitions for the account) and `recommended_reqs` (matched employees). Employees with no recommendations from Brain are filtered out before dispatch.

When the pool is unexpectedly small, read the tenant's `career_guide_bot.yml` and `rpa/config.yml` and walk through each funnel step. A tenant with 55K employees but 78 bot installations has a tiny pool before any filtering begins. Conversely, when filters are missing or too broad, the entire employee base is in scope.

#### Configuration as the source of truth

Almost every Support question can be answered by reading the tenant's configuration files. Before reaching for logs, start with:

1. `HSAccountSettings/account_settings/all_environments/<account_id>/nucleus/bot_application.yml` — Does `user_for_hs_services` exist?
2. `HSAccountSettings/account_settings/<env>/<account_id>/nucleus/bot_application.yml` — What bot version? Are secrets valid (V1/V2) or absent (V3)?
3. `HSAccountSettings/account_settings/<env>/<account_id>/rpa/config.yml` — Is the flow active? What's the schedule? What enrichment config is used?
4. `HSAccountSettings/account_settings/<env>/<account_id>/rpa/career_guide_bot.yml` — What are the filters, cooldowns, adaptive card settings?

**Config inheritance:** YAML files are always extended based on their parent environment. If a parameter is missing at the tenant level, check up the hierarchy:

```
HSAccountSettings/account_settings/<env>/<account_id>/rpa/config.yml        ← tenant + env override
HSAccountSettings/account_settings/all_environments/<account_id>/rpa/config.yml  ← tenant defaults (all envs)
HSAccountSettings/account_settings/all_environments/rpa/config.yml          ← global baseline
HSAccountSettings/account_settings/rpa/config.yml                           ← root baseline (if exists)
```

The same pattern applies to `career_guide_bot.yml` and other config files. Always walk up the chain to understand the effective configuration.

If these files don't explain the issue, move to logs (GroundCover) and traces (recommendations-api).

#### Key domain knowledge

These are facts the AI should know when reasoning about issues. They are not exhaustive — use them as building blocks.

**Cooldown — there are two separate cooldowns:**

1. **General contacting cooldown** (`employee_contacted_at_days_back` in `career_guide_bot.yml`):
   - Prevents an employee from being contacted again during this period, regardless of which req
   - Must be ≤ 0. Negative activates the cooldown (e.g., `-7` = don't contact again for 7 days). `0` disables it (no impact). Positive values are not valid
   - Default: `-7` (7 days)
   - Starts from the **send time**, not from employee engagement
   - Engagement (applying, declining) does **not** reset it

2. **Per-req cooldown** (`created_at_days_back` in `career_guide_bot.yml`):
   - Prevents the same req from being recommended to an employee again during this period
   - Must be ≤ 0. Negative activates the cooldown (e.g., `-30` = don't re-send the same req for 30 days). `0` disables it (no impact). Positive values are not valid
   - The global baseline has `1` — this is effectively no impact but is not a correct value; per-tenant overrides should use `0` or a negative number
   - An employee can still receive recommendations for *different* reqs within this window

Both cooldowns are ECG-specific, not related to Internal Fetch.

**Dashboard / reporting:**
- ECG dashboard reflects **successfully sent** recommendations only
- Data warehouse updates **twice per day** — recent data may lag
- A reporting bug was fixed end of March 2026 — historical data before that may be inaccurate
- For real-time truth, query `sent_recommendations` MongoDB collection directly

**Emergency stop options** (when notifications must be stopped immediately):
- Set `business_flows_metadata.career_guide_bot.is_active: false` in `rpa/config.yml` — then **make sure the scheduler is synced** so the change takes effect before the next scheduled run
- Set `query.filters` to an impossible condition (e.g., `is_active: false`)
- Set `employee_contacted_at_days_back: -99999`

**Teamit — "Find Employees with Recommendations":**
- Simulates who would receive recommendations without actually sending anything
- Reads `career_guide_bot.yml` filters, fetches reqs from Recommendations API, returns employees with non-empty recommendations (max 100)
- Confluence: https://confluence.workday.com/display/HSCG/Teamit+-+Find+Employees+with+Recommendations

**Adaptive cards:**
- Rendering guide: https://confluence.workday.com/display/HSCG/ECG+MSTeams+Adaptive+Cards+Adjustments
- Toggles in `career_guide_bot.yml`: `adaptive_cards.enable_missing_information_check`, `adaptive_cards.enable_summary_card`, `adaptive_cards.enable_number_of_recommendations_card`
- When asked about templates or rendering, always reference the templates actually used by the `hcm_career_guide_enhanced_coverage` flow. The active templates are:

  | Template name | Purpose | Conditional |
  |--------------|---------|-------------|
  | `internal_mobility_card` | Welcome/wrapper card with given_name | `should_send_welcome_message` |
  | `internal_mobility_recommendations_found` | "N recommendations found" count card | `should_send_number_of_recommendations_card` |
  | `internal_mobility_recommendation_employee_display` | Individual recommendation per req (job title, location, days since posted, highly qualified) | No — always sent per recommendation |
  | `internal_mobility_missing_information` | Missing profile info prompt (skills, education, experience) | `should_send_missing_information_card` |
  | `internal_mobility_summary` | Summary card with career site link and unsubscribe action | `should_send_summary_card` |

  Source: `HSAccountSettings/account_settings/all_environments/rpa/config.yml` lines ~6664–6759 — the `send_notification` action's `cards_data` list under `business_flows.hcm_career_guide_enhanced_coverage`.


---

## Configuration Reference

The full config files are at `HSAccountSettings/account_settings/all_environments/rpa/career_guide_bot.yml` (baseline) and per-tenant overrides at `HSAccountSettings/account_settings/<env>/<account_id>/rpa/career_guide_bot.yml`. Read them directly — they are the source of truth. Below are only the parameters the RPA Worker actively uses in the `hcm_career_guide_enhanced_coverage` flow.

### Eligibility & Filtering

| Parameter | Where | Described in |
|-----------|-------|-------------|
| `query.filters` | `career_guide_bot.yml` | Eligibility funnel — employee-level filters (country, band_level, is_active) |
| `recommendations_api_filters` | `career_guide_bot.yml` | Passed to Brain's Recommendations API to filter reqs and matches |
| `enrich.installed_ms_teams_bot_user` | `rpa/config.yml` | IM: Configuration — Bot installation check (MS Teams vs Email variants) |

### Cooldowns

| Parameter | Where | Described in |
|-----------|-------|-------------|
| `employee_contacted_at_days_back` | `career_guide_bot.yml` | Key domain knowledge — General cooldown (per-tenant override only) |
| `created_at_days_back` | `career_guide_bot.yml` | Key domain knowledge — Per-req cooldown |

### Delivery & Capping

| Parameter | Where | Described in |
|-----------|-------|-------------|
| `max_recommendations_to_employee` | `career_guide_bot.yml` | Eligibility funnel — cap per employee per run (default: 5) |
| `send_email_params` | `career_guide_bot.yml` | Email delivery parameters (Mailjet) |
| `send_notification_type` | `career_guide_bot.yml` | Delivery channel: `ms_teams_bot` or `email` |

### Adaptive Cards

| Parameter | Where | Described in |
|-----------|-------|-------------|
| `adaptive_cards.enable_missing_information_check` | `career_guide_bot.yml` | Key domain knowledge — Adaptive cards |
| `adaptive_cards.enable_summary_card` | `career_guide_bot.yml` | Key domain knowledge — Adaptive cards |
| `adaptive_cards.enable_number_of_recommendations_card` | `career_guide_bot.yml` | Key domain knowledge — Adaptive cards |

### Flow Activation — `rpa/config.yml`

| Parameter | Where | Described in |
|-----------|-------|-------------|
| `business_flows_metadata.career_guide_bot.is_active` | `rpa/config.yml` | IM: Configuration — must be `true` to enable ECG flows |
| `business_flows.hcm_career_guide_enhanced_coverage` | `rpa/config.yml` | IM: Configuration — flow definition, scheduling, enrichment |
| `dynamic_filters.is_active` | `rpa/config.yml` | Investigation Playbook — scheduling-level enable flag |
| `scheduling.cron_interval` | `rpa/config.yml` | IM: Configuration — cron schedule for the flow |

Source: `HSAccountSettings/account_settings/all_environments/rpa/config.yml` under `business_flows_metadata` (line ~581).

### RPA Flow Definition — `hcm_career_guide_enhanced_coverage`

Source: `HSAccountSettings/account_settings/all_environments/rpa/config.yml` (line ~5894). The flow is a `schedule_based_automation_task` with these stages:

| Stage | What it does | Key config references |
|-------|-------------|----------------------|
| **query** | Queries `employee` collection using `query.filters` from `career_guide_bot.yml`. Projects: email, given_name, talent_id, information_status, communication_language | `query.filters` |
| **enrich: recommendations_sent_in_last_x_days_for_employee** | Queries `sent_recommendations` collection for this employee within `created_at_days_back` window | `created_at_days_back` (per-req cooldown) |
| **enrich: welcome_message_filter_employee_contacted_in_last_x_days** | Queries `sent_recommendations` for welcome message cooldown | `adaptive_cards.welcome_message_filter_employee_contacted_at_days_back` |
| **enrich: contacted_emails_for_any_req_in_last_x_days** | Queries `sent_recommendations` for general cooldown — if non-empty, employee is filtered out | `employee_contacted_at_days_back` (general cooldown) |
| **enrich: installed_ms_teams_bot_user** | Checks bot installation. The baseline default queries `ms_teams_mobilitybot_installations_tracker` (v1 collection) — this is the **inherited default**, not a misconfiguration. V2/v3 tenants override this per-tenant to query `teams_conversation_context` instead (see IM: Configuration). Always check the effective config after inheritance before flagging a mismatch | `enrich.installed_ms_teams_bot_user` in `rpa/config.yml` |
| **action: filter** | Keeps only employees where `contacted_emails_for_any_req_in_last_x_days` is empty AND `installed_ms_teams_bot_user` is not empty | — |
| **action: get_recommendations** | Calls Brain's Recommendations API with `recommendations_api_filters` | `recommendations_api_filters` |
| **action: filter (has recommendations)** | Drops employees with no recommendations from Brain | — |
| **action: cap** | Limits to `max_recommendations_to_employee` per employee | `max_recommendations_to_employee` |
| **action: transformation** | Builds adaptive card data, resolves locale, URLs, missing info flags | `default_locale`, `internal_career_site`, `complete_information_url`, adaptive card toggles |
| **action: send_notification** | Dispatches to bot or Mailjet based on `send_notification_type` | `send_notification_type`, `send_email_params` |

### Per-Tenant Overrides

Override path convention:

```
HSAccountSettings/account_settings/all_environments/[account_id]/nucleus/bot_application.yml  ← account-level (user_for_hs_services)
HSAccountSettings/account_settings/[environment]/[account_id]/nucleus/bot_application.yml     ← env-specific (bot_version)
HSAccountSettings/account_settings/[environment]/[account_id]/rpa/career_guide_bot.yml
HSAccountSettings/account_settings/[environment]/[account_id]/rpa/config.yml
```

The per-tenant files use the same structure as the baseline and override only the keys that differ.

---

## Investigation Playbook

Follow the delivery chain step by step. Each step has its own GroundCover namespace and key logs.

> **MCP tools are available** — If the user asks you to investigate, use the tools listed in the [MCP Tools for Investigation](#mcp-tools-for-investigation) section below to query logs, search Slack history, pull Confluence docs, and look up Jira tickets directly.

### Step 0: Scheduler — Did the Flow Run?

If the flow appears to have not executed at all:

1. GroundCover namespace: `rpa-worker` — search for `"hcm_career_guide_enhanced_coverage"` in the expected timeframe. Use **GroundCover MCP** if available, or navigate via **browser MCP** (`browser_navigate` to the GroundCover UI)
2. If nothing found, check `namespace:scheduler` for the same flow name — confirms whether the scheduler triggered the run
3. Verify `dynamic_filters.is_active: true` and `cron_interval` in the tenant's `rpa/config.yml`. You can read these files directly from the `HSAccountSettings` repo in the workspace

### Step 1: RPA Worker — Recommendation Generation

The RPA Worker runs the `hcm_career_guide_enhanced_coverage` flow and generates recommendations.

**Testing (pre-production):** Use the Jenkins RPA tester:
`https://jenkins-ng.cplane.omcomcom.com/job/rpa_generic_v2_task_tester/`

**GroundCover (production):**
- Namespace: `rpa-worker`
- Filter: `"hcm_career_guide_enhanced_coverage"`
- Set the correct timeframe and environment
- **Key log:** `"sending messages to recipient"` (source: `rpa_worker/hs_rpa/v2/action_runners/send_ms_teams_message_via_bot_action_runner.py`)
- If this log appears, recommendations were found and are being handed off to the Outreach Notification Worker

### Step 1.5: Recommendations API — Did the API Return Results?

If the RPA Worker ran but no recommendations were generated, check the Recommendations API:

**GroundCover TRACES (not logs):**
- Namespace: `recommendations-api`
- Search for `relevant_reqs*<account_id>` — did the API return any relevant requisitions?
- Search for `recommended_reqs*<account_id>` — did the API return recommendations for employees?
- If either returns empty, the issue is upstream (no matching reqs or employees didn't score high enough)

### Step 2: Outreach Notification Worker — Orchestration & Dispatch

Recommendations flow from the RPA Worker to the Outreach Notification Worker via the orchestration setup.

**GroundCover:**
- Namespace: `*orchestration*<account_name>*`
- The worker runs `process_single_ecg_ms_teams_message` (source: `outreach_notifications_worker/tasks/outreach_notifications_tasks.py`) which:
  - Reads `bot_version` from `nucleus/bot_application.yml`
  - Routes to `HSBotServiceHandler` (v1) or `HSBotV2ServiceHandler` (v2/v3)
  - For v3, sets `remove_account_id_from_endpoint: true`
  - Tracks delivery success in `sent_recommendations` (unless `dry_run: true`)
- **Error to watch:** `UnprocessableEntity` — means "user not found in msteams bot service" (employee email not recognized by the bot)

### Step 3: Bot Delivery — Version-Specific Verification

**V1:**
- GroundCover namespace: `teams-bot-app`
- Look for the employee email from the RPA log (`recipient_email`)
- **Key log:** `"message sent"` attached to the email — confirms successful delivery

**V2 / V3:**
- Check the `teams_conversation_context` MongoDB collection for the employee — if the employee exists, the bot can deliver to them

**All versions:**
- Verify delivery via the `sent_recommendations` MongoDB collection

### Step 4: Verify End-to-End

**MongoDB:** Query `sent_recommendations` to confirm the recommendation was recorded:

```
db.sent_recommendations.find({ account_id: "<account_id>" }).sort({ updated_at: -1 }).limit(10)
```

Check for gaps in `updated_at` timestamps to identify periods where no recommendations were sent.

### ECG Dashboard Caveats

- Data warehouse updates **twice per day** — recent recommendations may not yet appear
- After a bug fix, historical data before the fix date may be inaccurate
- For real-time verification, always cross-reference with MongoDB `sent_recommendations` and GroundCover logs

### Slack Channel

The `#ecg-and-manager-moderated-enablements` channel has a structured request workflow. Requests include Account ID, Cell ID, Environment, Bot Version, Product, and Urgency. Use **Slack MCP** `slack_archive_search` to search this channel for prior discussions about the same account.

---

## MCP Tools for Investigation

When the user asks you to investigate an issue, use the following MCP tools to gather evidence directly. Always prefer automated tool usage over asking the user to manually check.

### Slack — `user-slack`

| Tool | When to use | Example |
|------|-------------|---------|
| `slack_archive_search` (documentType: `message`) | Search for prior ECG issues by account ID, employee email, or error message in `#ecg-and-manager-moderated-enablements` | `{ "documentType": "message", "query": { "query": { "bool": { "must": [{ "match": { "text": "<account_id>" }}, { "match": { "channel": "C09E3FJ0W15" }}] }}, "size": 10, "sort": [{ "@timestamp": "desc" }] }}` |

### Confluence — `user-confluence`

| Tool | When to use | Example |
|------|-------------|---------|
| `confluence_search` | Find ECG-related documentation or updates | `{ "query": "ECG career guide", "spaces_filter": "HSCG" }` |
| `confluence_get_page` | Pull specific ECG docs (adaptive cards guide, Teamit docs, config reference) | `{ "page_id": "3843823736" }` for the ECG configuration reference page |

### Jira — `user-jira`

| Tool | When to use | Example |
|------|-------------|---------|
| `jira_get_issue` | Look up a specific ECG-related ticket | `{ "issue_key": "HSDEV-43637" }` |
| `jira_search` | Find ECG bugs, incidents, or related tickets | `{ "jql": "project = HSDEV AND labels = ecg AND status != Done", "limit": 10 }` |

### GroundCover — `user-groundcover`

The primary tool for log and trace investigation. If the GroundCover MCP is available, use it to query the following namespaces:

| Namespace | What to search | Investigation step |
|-----------|---------------|-------------------|
| `rpa-worker` | `"hcm_career_guide_enhanced_coverage"` | Step 0 & Step 1 — scheduler and RPA execution |
| `scheduler` | `"hcm_career_guide_enhanced_coverage"` | Step 0 — did the scheduler trigger the run |
| `recommendations-api` | `relevant_reqs*<account_id>`, `recommended_reqs*<account_id>` (traces) | Step 1.5 — API results |
| `*orchestration*<account_name>*` | `process_single_ecg_ms_teams_message` | Step 2 — outreach dispatch |
| `teams-bot-app` | employee email, `"message sent"` | Step 3 — bot delivery |

**Fallback:** If the GroundCover MCP is unavailable, use the **browser MCP** (`browser_navigate`) to open the GroundCover web UI and take snapshots of relevant logs.

### Browser — `cursor-ide-browser`

Use as a fallback when a dedicated MCP is unavailable, or to interact with web UIs:

| Tool | When to use |
|------|-------------|
| `browser_navigate` | Open GroundCover, Jenkins RPA tester, or Argo Workflows UI |
| `browser_snapshot` / `browser_take_screenshot` | Capture log output or workflow results for the user |
| `browser_search` | Find specific text in large log pages |

### Workspace file access

You can read configuration files directly from repos in the workspace:

| Repo | Path pattern | What to check |
|------|-------------|---------------|
| `HSAccountSettings` | `account_settings/<env>/<account_id>/rpa/career_guide_bot.yml` | Per-tenant ECG config overrides |
| `HSAccountSettings` | `account_settings/<env>/<account_id>/rpa/config.yml` | Flow activation, scheduling, enrichment |
| `HSAccountSettings` | `account_settings/all_environments/<account_id>/nucleus/bot_application.yml` | Account-level config (`user_for_hs_services`) |
| `HSAccountSettings` | `account_settings/<env>/<account_id>/nucleus/bot_application.yml` | Bot version, secrets (V1/V2), or just `bot_version: v3` (V3) |
| `HSAccountSettings` | `account_settings/all_environments/rpa/career_guide_bot.yml` | Baseline ECG config |
| `gitops` | `hs-teams-bot/<env>/<account_name>/values.yaml` | V2 per-tenant deployment config |
| `gitops` | `orchestration-services/` | Orchestration setup for the account |

---

## External References

These links contain living documentation that may be updated independently. Always check them for the latest information.

| Resource | URL |
|----------|-----|
| **Teamit — Find Employees with Recommendations** | https://confluence.workday.com/display/HSCG/Teamit+-+Find+Employees+with+Recommendations |
| **ECG MSTeams Adaptive Cards Adjustments** | https://confluence.workday.com/display/HSCG/ECG+MSTeams+Adaptive+Cards+Adjustments |
| **ECG Configuration Reference (Confluence)** | https://confluence.workday.com/pages/viewpage.action?pageId=3843823736 |
| **Slack: ECG & Manager Moderated Enablements** | `#ecg-and-manager-moderated-enablements` (channel ID: `C09E3FJ0W15`) |
| **Slack: ECG Request Tracker (List)** | https://workday.enterprise.slack.com/lists/T02DL7TM7/F0AGDQLQWD7 |
| **Jenkins RPA Tester** | https://jenkins-ng.cplane.omcomcom.com/job/rpa_generic_v2_task_tester/ |
| **MS Teams Bot Setup (Store) - Support Guide** | https://confluence.workday.com/display/HSAGNT/MS+Teams+Bot+Setup+%28Store%29+-+Support+Guide |
| **ECG V3 Setup Guide (Confluence)** | https://confluence.workday.com/pages/viewpage.action?pageId=4388010507 |
