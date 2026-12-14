---
name: hs-clone-demo-account-settings
description: Clone all HSAccountSettings and integration gitops configuration from a source account to a target account (typically for demo/trial tenant onboarding), applying identity-key preservation, secret-path rewriting, and tenant/datacenter substitutions. Creates PRs in HSAccountSettings and integration gitops. Use when onboarding a new demo or production tenant by copying config from an existing one.
---

## Tracking

<!-- hs-claude-telemetry:start -->
<!-- hs-claude-telemetry:end -->

# Clone Demo Account Settings

Clone the full configuration of a HiredScore account from a source tenant to a new target tenant. Covers all config areas, rewrites AWS Secrets Manager paths, and opens PRs in the affected repos.

**Script location:** `scripts/clone_account_settings.py` in this skill directory (synced to `~/.claude/skills/hs-clone-demo-account-settings/scripts/`).

---

## What gets cloned

| Area | Source path | Notes |
|------|-------------|-------|
| Account settings | `account_settings/<env>/<id>/` | Deep YAML merge; identity keys preserved from target |
| Adaptation config | `adaptation_config/<env>/<type>/workday/<id>/` | Verbatim copy |
| Account statuses | `account_statuses/<id>.yaml` | Verbatim copy |
| Binary account statuses | `binary_account_statuses/<id>.pickle` | Binary copy |
| SAML | `saml/<id>/` | Verbatim copy; SP URLs rewritten to target |
| Integration config | `integration_config/**/<id>/` | Verbatim copy; `_sm` **paths** rewritten — secret **values** are never created (see Step 9) |
| Gitops ArgoCD | `argocd/<cell>/<id>.yaml` and `bg/` variant | Verbatim copy; cell substituted |
| Gitops account values | `integration_chart/account_values/production/<id>.yaml` and `production-bg/` | Verbatim copy |

**Skipped:** `analytics_bucket_to_phase_id_mapping/` — tenant-specific, not cloned.

**Identity keys** (always kept from target, never overwritten):
`_id`, `account_hash`, `company_name`, `route`, `id_prefix`, `bi_active`, `cell_id`, `wd_tenants`, `workday_data_center_name`

**Preserving `id_prefix` is not enough:** other values *derive* from it (notably req IDs) and are copied verbatim. See **Step 6** for the required remap.

---

## Workflow

### Step 1 — Gather inputs

Ask the user for:

| Field | Example |
|-------|---------|
| **Source account ID** | `wdsaleshstalentgms02` |
| **Target account ID** | `gmstalent01` |
| **Source WD tenant ID** | `talent_gmssilver02` (if different from source account ID) |
| **Target WD tenant ID** | `gmstalent01` (if different from target account ID) |
| **Source datacenter prefix** | `sales100` |
| **Target datacenter prefix** | `sales300` |
| **Source cell** | `production-0001` |
| **Target cell** | `production-0003` |
| **Jira ticket** | `HSDEV-46155` (used for branch names and PR titles) |
| **Environments** | `all_environments preprod production` (default) |
| **HSAccountSettings path** | `/path/to/HSAccountSettings` |
| **Integration gitops path** | `/path/to/gitops_master/integration` |

### Step 2 — Confirm repo paths

Verify the paths supplied in Step 1 exist:

```
<path/to/HSAccountSettings>/
<path/to/gitops_master/integration>/
```

### Step 3 — Create branches

Create a branch in each affected repo using the Jira ticket prefix:

```bash
# HSAccountSettings (default branch is `master`, not `main`)
cd /path/to/HSAccountSettings
git checkout master && git pull
git checkout -b <TICKET>-clone-<source>-to-<target>

# integration gitops (base: gitops_master)
cd /path/to/gitops_master/integration
git checkout gitops_master && git pull
git checkout -b <TICKET>-clone-<source>-to-<target>
```

### Step 4 — Run dry-run first

```bash
python ~/.claude/skills/hs-clone-demo-account-settings/scripts/clone_account_settings.py \
  --source <source_id> \
  --target <target_id> \
  --source-cell <source_cell> \
  --target-cell <target_cell> \
  --substitute <source_wd_tenant> <target_wd_tenant> \
  --substitute <source_dc> <target_dc> \
  --base-path /path/to/HSAccountSettings \
  --gitops-path /path/to/gitops_master/integration \
  --dry-run
```

Review the colored diff output. Confirm with the user before applying.

### Step 5 — Apply changes

Re-run without `--dry-run`. The script will:
- Merge/copy all config files
- Rewrite `_sm` secret paths to reference the target account
- Print an **ACTION REQUIRED** summary of AWS Secrets Manager entries to upload

### Step 6 — Remap source-prefixed IDs (required)

Identity keys are preserved, but **values that embed the source account's `id_prefix` are copied verbatim** and must be remapped by hand. The deep YAML merge has no way to know that a string like `ANQR-02017` is account-scoped.

Known case: `spotlight_brain.llm_basic_qualifications_req_ids`. Req IDs are formed from the account's `id_prefix` (e.g. `id_prefix: ANQ` → `ANQR-<number>`), so a clone leaves the target pointing at reqs that only exist in the source tenant. With `llm_basic_qualifications_use_req_allowlist: true` this silently disables the feature on the target.

Find every occurrence — note it appears in **country-override configs as well as the main `config.yml`**:

```bash
cd /path/to/HSAccountSettings
rg -n "<SOURCE_ID_PREFIX>" account_settings/*/<target_id>
```

Read each account's own prefix and rewrite the leading segment, keeping the rest of the ID intact:

```bash
python3 -c "
import yaml
print(yaml.safe_load(open('account_settings/all_environments/<target_id>/config.yml'))['id_prefix'])
"
```

So for `id_prefix: AOQ`, `ANQR-02017` becomes `AOQR-02017`. Verify nothing is left over:

```bash
rg -n "<SOURCE_ID_PREFIX>" account_settings/*/<target_id>   # must return nothing
```

Two caveats to raise with the user:

- The **numeric portion still comes from the source**, so the allowlist only resolves once reqs with those numbers exist in the target tenant. Ask whether they want the IDs re-pointed at real reqs, or the allowlist dropped so the feature applies to all reqs.
- The req-ID suffix convention is **not uniform** across accounts (`gmstalent01` uses `<prefix>R-`, `pernodricard` uses `<prefix>JR-`). Derive it from the source's existing IDs rather than assuming.

### Step 7 — Commit changes

```bash
# HSAccountSettings
cd /path/to/HSAccountSettings
git add -A
git commit -m "<TICKET> clone <source> → <target> account settings"

# integration gitops
cd /path/to/gitops_master/integration
git add -A
git commit -m "<TICKET> add integration gitops files for <target>"
```

### Step 8 — Create PRs

Open a PR for each repo. Ask the user to confirm PR titles and descriptions before pushing:

```bash
# HSAccountSettings PR (base: master)
git push -u origin <branch>
gh pr create \
  --title "<TICKET> clone <source> → <target>" \
  --body "Clones HSAccountSettings from \`<source>\` to \`<target>\`.\n\nCovers: account_settings, adaptation_config, account_statuses, binary_account_statuses, saml, integration_config.\n\nSecret PATHS have been rewritten, but no secret VALUES were created — see the ACTION REQUIRED list; they must be added to AWS Secrets Manager manually." \
  --base master

# integration gitops PR (base: gitops_master)
git push -u origin <branch>
gh pr create \
  --title "<TICKET> add integration gitops for <target>" \
  --body "Adds ArgoCD Application manifests and account values for \`<target>\` on cell \`<target_cell>\`." \
  --base gitops_master
```

### Step 9 — Secrets (manual, via internal tools)

**The script never touches AWS.** It has no `boto3` dependency and makes no network calls — it only rewrites `_sm` *path strings* inside YAML/JSON so they point at the target account. **No secret value is ever created or copied.** Say this explicitly to the user; it is easy to read a rewritten `_sm` path in the diff and assume the secret now exists.

After the run, copy the **ACTION REQUIRED** block and hand it to the user. They must create each entry in AWS Secrets Manager **manually, using the internal HiredScore tooling**, before the account goes live. The integration pods will fail to authenticate until then.

Do not stop at the script's report — **verify independently**, since the block only covers files the script actually walked:

```bash
cd /path/to/HSAccountSettings
rg -n "_sm\b" account_settings/*/<target_id> adaptation_config integration_config saml | rg "<target_id>"
```

Typical Workday tenant (3 distinct secrets per account — the `ats`, `crm`, and `hcm` configs all reference the same `ats` path):

```
integration_config/production/ats/workday/<target_id>/config/client_id
integration_config/production/ats/workday/<target_id>/config/client_secret
integration_config/production/ats/workday/<target_id>/config/refresh_token
```

Plus, when `saml/` is cloned, one `x509cert` per environment:

```
saml/<env>/<target_id>/settings/idp/x509cert//<hash>
```

**Never copy the source account's secret values.** The Workday entries are OAuth credentials bound to the `ISU_HiredScore` integration system user in one specific Workday tenant; reusing them would make the target authenticate against the *source's* Workday. Each tenant needs its own credentials issued in its own tenant. The same applies to the SAML `x509cert` — it belongs to the source's Okta application.

Also check whether the demo-account provisioning automation already created these entries before asking the user to create them by hand.

---

## Creating a demo account via Jira

Demo accounts are provisioned through a Jira automation board. Direct the user to:

1. **Open the board:** [https://jira2.workday.com/secure/RapidBoard.jspa?rapidView=19896](https://jira2.workday.com/secure/RapidBoard.jspa?rapidView=19896)
2. **Clone the template ticket:** [HSDLV-52987](https://jira2.workday.com/browse/HSDLV-52987)
3. **Fill in the cloned ticket** with the values below. Ask the user for the tenant name, description, and their email, then populate the table:

| Field | Value |
|-------|-------|
| `ACCOUNT_NAME` | `[tenant description]` |
| `CUSTOMER_TENANT_PREFIX` | `[tenant-name]` |
| `ATS_INTEGRATION_NAME` | `workday` |
| `CRM_INTEGRATION_NAME` | `workday` |
| `HCM_INTEGRATION_NAME` | `workday` |
| `HS_REGION` | `US` |
| `ENVS` | `Preprod/Prod` |
| `COUNTRIES` | _(leave blank unless specified)_ |
| `PROD_WD_DATA_CENTER` | `wd99` |
| `PREPROD_WD_DATA_CENTER` | `wd503-impl` |
| `PRODUCTION_WD_TENANTS` | `[tenant-name]` |
| `PREPROD_WD_TENANTS` | `[tenant-name]_impl` |
| `COMPANY_TYPE` | `medium` |
| `CLIENT_EMAILS_LIST` | `[creator-email]` |

Substitutions:
- `[tenant-name]` — lowercase hyphenated identifier for the tenant (e.g. `gmstalent01`)
- `[tenant description]` — human-readable name (e.g. `GMS Talent`)
- `[creator-email]` — email of the person requesting the demo account

After submitting the cloned ticket, the automation board handles provisioning. No further manual steps are needed for the demo account creation itself — proceed to the config cloning workflow above if HSAccountSettings config also needs to be copied.

---

## Script CLI reference

```
python clone_account_settings.py \
  --source SOURCE_ID \
  --target TARGET_ID \
  [--environments ENV [ENV ...]]     # default: all_environments preprod production
  [--preserve-keys KEY [KEY ...]]    # extra identity keys to preserve from target
  [--base-path PATH]                 # HSAccountSettings root (default: cwd)
  [--gitops-path PATH]               # gitops_master/integration root
  [--source-cell CELL]               # e.g. production-0001
  [--target-cell CELL]               # e.g. production-0003
  [--substitute FROM TO]             # repeatable; applies to all files
  [--dry-run]                        # print diff, write nothing
```

---

## Notes

- The script performs a **deep YAML merge** for `config.yml` files: source values win except for identity keys, which are always taken from the target.
- `SKIP_IF_NOT_IN_TARGET_KEYS` fields (e.g. `external_job_site_url`) are only copied if the target already has them.
- Cell substitution (`--source-cell` / `--target-cell`) is auto-applied as an `--substitute` pair to all gitops file content.
- `analytics_bucket_to_phase_id_mapping/` is intentionally excluded — it is tenant-specific and must be managed manually.
- Values derived from the source's `id_prefix` (req IDs) are **not** handled by the script — remap them manually per Step 6.
- The script only rewrites `_sm` **paths**. Creating the secret **values** in AWS Secrets Manager is always a manual follow-up (Step 9).
- `_rewrite_sm_in_text` must run **before** the blanket source→target rename in `process_plain_file`. If reordered, the `if source_id in val` guard never matches and the ACTION REQUIRED report silently comes back empty even though secrets are required.
- When cloning to several targets, run the script once per target; there is no multi-target mode.
