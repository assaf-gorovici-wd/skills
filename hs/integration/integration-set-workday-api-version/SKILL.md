---
name: integration-set-workday-api-version
description: Enable or revert the Workday SOAP API version (v44.1 or v33.0) for one or more HiredScore accounts by editing operations_with_specific_api_version_workday in HSAccountSettings integration_config. Handles per-account and env-wide config.yml, the per-call-site Get_Candidates form (default v44.1 / by_req_id v33.0), the pinned Get_Questionnaires v44.1, and version-keyed export_config.application.path_overrides. Use when the user wants to enable v44.1, roll out or roll back the Workday API version upgrade, pin an account to v33.0, or set the Workday API version for an account, environment, or integration type (ats/crm/hcm).
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/yotam.manne/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "integration-set-workday-api-version" \
      --skill-path "/Users/yotam.manne/.cursor/skills/integration-set-workday-api-version/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Set Workday API Version (v44.1 / v33.0)

Enable **v44.1** or revert to **v33.0** for one or more Workday accounts by editing the
`operations_with_specific_api_version_workday` block in HSAccountSettings `integration_config`.

The rollout is **config-only**: no code deploy is needed to change or roll back a version.
Background and rationale: [Workday API v44.1 Upgrade — Execution Plan](https://confluence.workday.com/pages/viewpage.action?pageId=4387711920) (epic [HSDEV-34128](https://jira2.workday.com/browse/HSDEV-34128)).

## When to Use

- "Enable v44.1 for `<account>`" / "roll out v44.1 to these accounts"
- "Enable v44.1 for `<account>` but keep `Get_Candidates` on v33.0" / "roll out v44.1 except candidate retrieval"
- "Revert `<account>` back to v33.0" / "roll back / pin an account to v33.0"
- "Turn on v44.1 for the whole preprod crm environment"
- Setting the Workday API version per account, per environment, or per integration type

## Mechanism (read first)

The version is selected per Workday SOAP operation via a config key:

```yaml
operations_with_specific_api_version_workday:
  Get_Positions: v44.1        # scalar: applies to all call-sites of this operation
  Get_Candidates:             # dict form: only Get_Candidates supports per-call-site versions
    default: v44.1            # global Get_Candidates export
    by_req_id: v33.0          # export-candidates-by-req flow stays on v33
```

- Validated by `Operations` in `configuration_manager/.../integration_specific_models/workday.py`.
- **Only `Get_Candidates`** accepts the dict form (`default` / `by_req_id`). Every other operation is a **scalar** (`v33.0` or `v44.1`).
- **`Get_Questionnaires` is always `v44.1`** — the `Get_Questionnaires` API is pinned to v44.1 to power questionnaire enrichment (HSDEV-46838). Keep it at `v44.1` even when reverting everything else to v33.0.
- **Config is hierarchically merged** (env-wide `config.yml` → account `config.yml`, account wins). To override an env-wide default you must set each operation explicitly — you cannot "unset" an inherited value.

### File locations

```
HSAccountSettings/integration_config/<env>/<integration_type>/workday/[<account>/]config.yml
```

- `<env>`: `preprod`, `production`, `production_de`, `production_qa`, `local` (and `all_environments` for env-agnostic base — usually leave alone unless the user specifically asks for it).
- `<integration_type>`: `ats`, `crm`, `hcm`. A Workday account often has **more than one**; ask which to change, or discover them:

```bash
ls HSAccountSettings/integration_config/<env>/*/workday/<account>/config.yml
```

- Omit the `<account>/` segment to target an **env-wide** default (e.g. `.../preprod/crm/workday/config.yml`).

## Parameters to collect

| Parameter | Values | Notes |
|-----------|--------|-------|
| Action | `enable v44.1` / `enable v44.1 (Get_Candidates v33.0)` / `revert to v33.0` | |
| Accounts | one or more account ids, or **env-wide** | e.g. `lhoist`, `seattle` |
| Environment | `preprod`, `production`, `production_de`, `production_qa`, `local` | |
| Integration type(s) | `ats`, `crm`, `hcm` | discover existing folders if unsure |

## Enabling v44.1

Add (or update) the block below in each target `config.yml`. **Preserve all existing keys**
(`base_url`, `tenant`, `username`, `token_url`, `grant_type`, `*_sm`, etc.) — only add/replace the
`operations_with_specific_api_version_workday` and (for ats/crm) `export_config` blocks.

**ATS / CRM template** (candidate-by-req flow is version-split):

```yaml
operations_with_specific_api_version_workday:
  Get_Server_Timestamp: v44.1
  Get_Positions: v44.1
  Get_Job_Postings: v44.1
  Get_Assess_Candidate: v44.1
  Get_Candidate_Attachments: v44.1
  Get_Job_Application_Additional_Data: v44.1
  Get_Recruiting_Agencies: v44.1
  Get_Organizations: v44.1
  Get_Locations: v44.1
  Get_References: v44.1
  Get_Workers: v44.1
  Get_Job_Profiles: v44.1
  # Per-call-site versions: default (global Get_Candidates export) uses v44.1;
  # by_req_id (export-candidates-by-req flow) uses v33.0.
  Get_Candidates:
    default: v44.1
    by_req_id: v33.0
  Get_Evergreen_Requisitions: v44.1
  Get_Job_Requisitions: v44.1
  Get_Interviews: v44.1
  Get_Questionnaires: v44.1

export_config:
  application:
    path_overrides:
      v44.1:
        application_id: Job_Application_ID
        application_wid: Job_Application_Data.Job_Application_Reference.WID
      # v33.0 omitted -> by_req_id call-site parses with v33 defaults
```

**HCM variation:** HCM has no export-candidate-by-req flow, so use a **scalar** `Get_Candidates: v44.1`
and **omit** the `export_config` block:

```yaml
operations_with_specific_api_version_workday:
  Get_Server_Timestamp: v44.1
  # ... all operations v44.1 ...
  Get_Candidates: v44.1
  # ... 
  Get_Questionnaires: v44.1
```

**Env-wide enable:** write the same block to `.../<env>/<integration_type>/workday/config.yml`
(no account segment). Individual accounts then inherit v44.1 unless they carry their own override.

## Enabling v44.1 but keeping Get_Candidates on v33.0

Use this when an account should move to **v44.1 for every operation except candidate retrieval**,
which stays on **v33.0** (both the global `Get_Candidates` export and the export-candidates-by-req
flow). This is the option to reach for when the v44.1 `Get_Candidates` response shape hasn't been
validated for an account yet, but the rest of the v44.1 operations are safe to roll out.

Write the full v44.1 operations list, but set `Get_Candidates` to a **scalar** `v33.0` (a scalar
overrides any inherited dict form), keep **`Get_Questionnaires: v44.1`**, and **omit** the
`export_config.application.path_overrides` block — the v44.1 path overrides are version-keyed and only
apply to v44.1 `Get_Candidates` call-sites, so they never apply while `Get_Candidates` is v33.0.

This shape is identical for **ats/crm and hcm** (neither carries an `export_config` block here, because
`Get_Candidates` is v33.0):

```yaml
operations_with_specific_api_version_workday:
  Get_Server_Timestamp: v44.1
  Get_Positions: v44.1
  Get_Job_Postings: v44.1
  Get_Assess_Candidate: v44.1
  Get_Candidate_Attachments: v44.1
  Get_Job_Application_Additional_Data: v44.1
  Get_Recruiting_Agencies: v44.1
  Get_Organizations: v44.1
  Get_Locations: v44.1
  Get_References: v44.1
  Get_Workers: v44.1
  Get_Job_Profiles: v44.1
  # Scalar v33.0 pins ALL candidate retrieval (global export + by_req_id) to v33,
  # and overrides any env-wide dict-form Get_Candidates inherited by the merge.
  Get_Candidates: v33.0
  Get_Evergreen_Requisitions: v44.1
  Get_Job_Requisitions: v44.1
  Get_Interviews: v44.1
  Get_Questionnaires: v44.1
```

**Env-wide interaction:** if the env-wide default already sets a dict-form `Get_Candidates`, the scalar
`v33.0` above wins the merge for this account. Conversely, to apply this across a whole environment,
write the same block to the env-wide `.../<env>/<integration_type>/workday/config.yml`.

## Reverting to v33.0

There are two cases — check the **env-wide** `config.yml` for the integration type first:

```bash
cat HSAccountSettings/integration_config/<env>/<integration_type>/workday/config.yml
```

### Case A — env-wide default is still v33.0 (account had its own v44.1 override)
Simply **remove** the account's `operations_with_specific_api_version_workday` (and `export_config.path_overrides`)
block. The account then inherits the v33.0 default. *Rollback = remove the config entry.*

### Case B — env-wide default is v44.1 (pin one account back to v33.0)
You must add an **explicit** v33.0 override to the account `config.yml`, because the env-wide v44.1
would otherwise win the merge. Set every operation to `v33.0`, use a **scalar** `Get_Candidates: v33.0`
(a scalar overrides the inherited dict form), keep **`Get_Questionnaires: v44.1`**, and do **not**
add an `export_config` path_overrides block (the v44.1 override is version-keyed, so it does not apply
to v33.0 call-sites):

```yaml
operations_with_specific_api_version_workday:
  Get_Server_Timestamp: v33.0
  Get_Positions: v33.0
  Get_Job_Postings: v33.0
  Get_Assess_Candidate: v33.0
  Get_Candidate_Attachments: v33.0
  Get_Job_Application_Additional_Data: v33.0
  Get_Recruiting_Agencies: v33.0
  Get_Organizations: v33.0
  Get_Locations: v33.0
  Get_References: v33.0
  Get_Workers: v33.0
  Get_Job_Profiles: v33.0
  Get_Candidates: v33.0
  Get_Evergreen_Requisitions: v33.0
  Get_Job_Requisitions: v33.0
  Get_Interviews: v33.0
  Get_Questionnaires: v44.1
```

## Operation reference

The 17 operations used in configs (all `str` values `v33.0` or `v44.1`):

`Get_Server_Timestamp`, `Get_Positions`, `Get_Job_Postings`, `Get_Assess_Candidate`,
`Get_Candidate_Attachments`, `Get_Job_Application_Additional_Data`, `Get_Recruiting_Agencies`,
`Get_Organizations`, `Get_Locations`, `Get_References`, `Get_Workers`, `Get_Job_Profiles`,
`Get_Candidates` (dict-capable), `Get_Evergreen_Requisitions`, `Get_Job_Requisitions`,
`Get_Interviews`, `Get_Questionnaires` (keep at v44.1).

Operation names must exactly match the `OperationNames` enum in `configuration_manager`. `Get_Integration_Systems` is valid in the schema but is not set in rollout configs.

## Steps

1. Confirm action, accounts, environment, and integration type(s). Discover existing config folders if unsure.
2. For a **revert**, read the env-wide `config.yml` to decide Case A (remove block) vs Case B (explicit v33.0).
3. Edit each target `config.yml`, preserving all credential/other keys. Match the shape (ats/crm vs hcm; enable / enable-with-`Get_Candidates`-v33.0 / revert).
4. Verify YAML is valid and indentation matches the surrounding file (2 spaces).
5. Do **not** commit or open a PR unless the user asks. When asked for a PR description, follow the user's per-repo PR format.

## Verifying

- Confirm the block matches the intended shape (dict `Get_Candidates` + `path_overrides` for ats/crm enable; scalar `Get_Candidates: v33.0` with no `export_config` for the "v44.1 except candidates" and revert/hcm cases; `Get_Questionnaires: v44.1` always).
- Reference known-good examples in the repo, e.g. `integration_config/production/ats/workday/lhoist/config.yml` (v44.1) and `integration_config/preprod/crm/workday/lhoist/config.yml` (v33.0 pin under an env-wide v44.1 default).
- Optionally validate against the Pydantic schema with `configuration_manager` `make validate_models` / the account-settings validation script.
