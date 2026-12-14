# Methodology — how to actually research each section

Copy-paste shell recipes + a per-variant cheatsheet. Works the same for every Fetch variant: `passive_fetch`, `embedded_passive_fetch`, `contingent_passive_fetch`, `internal_fetch`, `embedded_internal_fetch`, `interactive_fetch` (Dynamic), and `reverse_fetch`. Substitute `<variant>` and `<entity>` per the cheatsheet at the bottom.

Working assumption: you have these repos cloned under `~/hiredscore/git/` (or `$HSCODE`):

- `screenit` (Python backend + GraphQL schema)
- `gimme` (schemas + insights + feature flags)
- `HSAccountSettings` (per-account YAML configuration)
- `HSConfiguration` (shipped configuration)
- `data_sync_worker` (ES schemas + indexing)
- `app_api` (Node GraphQL gateway — only when you need to confirm a mutation is exposed)
- `react-components` (only when you need to inspect a UI component's data binding)

If you don't, `Glob` and `Grep` over whatever you have and the absences are fine — anchor what exists, mark the rest "verify".

---

## Step 0 — Anchor the variant in code

Find the **preset string** and the **ui_conf branching** for the variant. This is the single most error-prone step.

```bash
# Where the inbox table picks a ui_conf folder for a given preset
rg -n "ui_block\s*=" screenit/screenit/gql/schema/queries/inbox_table.py
# Variant preset constants
rg -nw "passive_fetch|reverse_fetch|internal_fetch|interactive_fetch|contingent_passive_fetch|embedded_passive_fetch|embedded_internal_fetch" \
   gimme/hs_gimme/constants/ screenit/screenit/services/
# Tab gating
rg -n "Feature\.(PASSIVE_FETCH|REVERSE_FETCH|INTERNAL_FETCH|INTERACTIVE_FETCH|EMBEDDED_PASSIVE_FETCH)" gimme/hs_gimme/constants/feature.py
# Profile config name (sometimes differs from variant)
rg -n "profile.*<variant>" screenit/screenit/gql/schema/queries/profile.py

# Sub-tab variant detection — does this variant live inside another profile's overview?
# (Reverse Fetch is the canonical example; suffix is "_with_<variant>".)
rg -n "_with_<variant>" HSAccountSettings/account_settings/
rg -n "<VARIANT>_TAB_SUFFIX" configuration-api-factory/src/
```

**If the variant has no `ui_conf/applications/<variant>.yml` and no `ui_conf/profile/<variant>.yml` in `all_environments/`**, and the search above shows it appears as a `_with_<variant>` tab-name suffix inside other profile YAMLs, it is a **sub-tab variant** — follow `SKILL.md` §3a instead of Step 1's standard YAML-extraction flow. (Currently: **Reverse Fetch** is the only sub-tab variant in production.)

Record findings:

| Aspect | Value |
|---|---|
| Preset string | `<value>` |
| Table YAML | `ui_conf/applications/<value>.yml` |
| Profile YAML | `ui_conf/profile/<value>.yml` |
| Tab FF | `Feature.<NAME>` |
| Embedded FF | `Feature.<NAME>` (if applicable) |
| Primary entity | `recommended_candidate` / `recommended_employee` / other |

> Verify the `ui_block` branch sends your preset to `applications` and **not** `applications_inbox` (Spotlight). If both, document the branch in the doc.

---

## Step 1 — Read the YAMLs (general defaults first)

> **The single most error-prone omission** is `all_environments/config.yml`. Always read it first; the variant's `ui_conf` is meaningless if the engine block isn't there.

```bash
# 1a) The engine config — feature_flags defaults + past_candidates + variant tuning
#     File: HSAccountSettings/account_settings/all_environments/config.yml
#
#     Pull these three sub-trees for the variant:
#       feature_flags.*                                 (every key matching *fetch*; the variant's own FF)
#       past_candidates.*                               (run_on_open, run_on_post, run_on_approve,
#                                                        run_on_internal_post, licensed_recruiter_only,
#                                                        disable_recommendation_emails)
#       past_candidates.logical_settings.<variant>.*    (variant tuning — max_distance,
#                                                        employees_limit, max_fast_fetch_recommendations,
#                                                        fast_fetch_min_acceptable_grade, apply_days_back,
#                                                        is_active, exclude_req_phases, mode sub-blocks
#                                                        like redeployment / general for reverse_fetch)
#     Also note sibling blocks the variant references:
#       past_candidates.logical_settings.fast_fetch_grading
#       past_candidates.logical_settings.fetch_auto_outreach
#       past_candidates.logical_settings.career_hub

# Quick scan to locate them:
grep -nE "^(feature_flags|past_candidates|  logical_settings|    (internal_fetch|external_fetch|reverse_fetch|interactive_fetch|fast_fetch_grading|fetch_auto_outreach|career_hub)):" \
   HSAccountSettings/account_settings/all_environments/config.yml

# And every *fetch* feature flag default:
grep -nE "^  [a-z_]*fetch[a-z_]*:" HSAccountSettings/account_settings/all_environments/config.yml

# 1b) The UI defaults (table + profile)
ls HSAccountSettings/account_settings/all_environments/ui_conf/applications/ | grep "<variant>"
ls HSAccountSettings/account_settings/all_environments/ui_conf/profile/ | grep "<variant>"

# 1c) Sanity-check the same keys on a reference account (screenshot context only)
ls HSAccountSettings/account_settings/all_environments/<account>/ui_conf/applications/ | grep "<variant>"
```

Paste the full variant tree from `config.yml` into the doc's §3.4 verbatim, then explain each key in one line (**what it controls**, **safe range**, **what breaks if missing**). Do **not** rely on schema docs — the YAML itself is the contract.

For each `ui_conf` file, read and copy out the lists (do **not** paraphrase):

```bash
# Tables YAML keys to extract
columns:
filters:
bulk_actions:
default_sort_field:
export_fields:
self_service_columns_pool:
self_service_filters_pool:
self_service_bulk_actions_pool:

# Profile YAML keys to extract
tabs_block.tabs
main_actions:
menu_actions:
insights:
profile_card_sections:
dismiss_reasons:
context_rules:
self_service_main_actions_pool:
self_service_menu_actions_pool:
self_service_insights_pool:
```

Reference account: only after the defaults are in place, look at one example customer to sanity-check that the same fields render in production (`HSAccountSettings/account_settings/all_environments/<account>/ui_conf/...`). Cite the account name when you do.

---

## Step 2 — Resolve every column / filter / action to its source

### Columns → resolver classes

```bash
rg -n "FIELD_RESOLVERS\s*=\s*\{" screenit/screenit/gql/adapters/field_resolvers_provider.py
# Then for each column ID from the YAML, find its mapping
rg -n "'<column_id>'" screenit/screenit/gql/adapters/field_resolvers_provider.py
```

For each mapping, open the resolver class and copy the Mongo / ES field it returns.

### Filters → filter classes

```bash
ls screenit/screenit/gql/adapters/filters/
rg -n "filter_id\s*=" screenit/screenit/gql/adapters/filters/
```

For each filter from the YAML, find the class, the ES field, and the value parser.

### Insights → builders

```bash
ls gimme/hs_gimme/insights/insights_builders/
rg -n "class \w+InsightBuilder" gimme/hs_gimme/insights/insights_builders/
```

For each insight from the YAML, identify the source field(s) on the entity.

### Actions → GraphQL mutations

```bash
rg -n "<action_id>" screenit/screenit/gql/schema/mutations/
rg -n "<action_id>" app_api/src/  # to confirm the gateway exposes it
```

---

## Step 3 — Map the data contract

```bash
# Schema constants for the entity
cat gimme/hs_gimme/constants/objects/<entity>.py
# What does it extend?
rg -n "class \w+\(.*\):" gimme/hs_gimme/constants/objects/<entity>.py
# Cross-check ES schema (source of truth for "is this filterable")
cat data_sync_worker/elastic_db/hs_elastic_db/schema/es_<entity>_schema.yaml
```

Things to confirm:
- Does `<entity>` extend `Application` → if yes, `samurai_json` and `attachments` are on the same doc; **state this explicitly in §1 of the output**.
- Does the entity carry a `is_from_<variant>` flag (typical for `interactive_fetch` / `reverse_fetch`)?
- Which ES fields are `analyzed` vs `keyword` (affects filter implementation).

---

## Step 4 — Profile sections

```bash
# Tabs strip + left rail wiring
rg -n "tabs_block|talent_overview|attachments" screenit/screenit/gql/schema/queries/profile.py
# Description sections
rg -n "profile_card_sections" HSAccountSettings/account_settings/all_environments/ui_conf/profile/<variant>.yml
# History tab
cat hs_screenit/hs_screenit/services/candidate_history/application_history.py | head -120
# Attachments tab
cat hs_screenit/hs_screenit/projections/application_attachments_projections.py | head -80
```

Confirm:
- The History tab joins `application` (and optionally `req`) — **not** a `talent` collection.
- The Attachments tab reads from `<entity>.attachments` (when `<entity>` extends `Application`) and resolves S3 URLs via `screenit/services/resume_url_service.py`.

---

## Step 5 — Feature flags

Two sources of truth — document **both**:

1. **Shipped defaults** in `all_environments/config.yml > feature_flags:` (top of file). These are what an account inherits unless its own `config.yml` overrides the key. Populate §4.0 from this list.
2. **Code-side definitions** in `gimme/hs_gimme/constants/feature.py` (and the gates that read them in `screenit/`). Populate §4.1–§4.5 from these.

```bash
# Shipped defaults — every *fetch* flag and the variant's own flag
grep -nE "^  [a-z_]*fetch[a-z_]*:" HSAccountSettings/account_settings/all_environments/config.yml
grep -n "^  <variant>:" HSAccountSettings/account_settings/all_environments/config.yml

# Code definitions
rg -nw "<variant>" gimme/hs_gimme/constants/feature.py
# Track everything outside the variant that gates Fetch behaviour
rg -nw "UNIFIED_FETCH_STATUSES|ENABLE_NON_WORKDAY_LEADS_EMBEDDED_FETCH|ENABLE_EXTERNAL_TALENT_POOLS|PAST_CANDIDATES_MODE|INTERACTIVE_FETCH|NEW_FETCH_PROFILE|ENABLE_RECOMMENDED_BY_FETCH|ENABLE_FETCH_REASONS_PER_ACCOUNT|ENABLE_NEW_TABLE_IN_FETCH_TAB" \
   screenit/screenit/services/ gimme/hs_gimme/constants/feature.py
```

For each flag listed in §4 of the output:
- What gate it controls (cite the function / file)
- Default value (from `all_environments/config.yml > feature_flags`)
- Whether embedded variants need a different default

---

## Step 6 — Outreach integrations (Email Service / Paradox / Randstad / RPA)

```bash
# Outreach action mutations
rg -nw "contact_passive_lead|contact_recommended_candidate_via_paradox|invite_to_apply_via_randstad|send_email_via_email_service" \
   screenit/screenit/gql/schema/mutations/

# Outreach feature flags
rg -nw "EMAIL_SERVICE_OUTREACH|PARADOX_INTEGRATION|RANDSTAD_INTEGRATION|RPA_FETCH_OUTREACH" \
   gimme/hs_gimme/constants/feature.py screenit/screenit/services/
```

For each channel, document in §11:
- The variant's **generic** UI action and the dispatching code (per variant — see cheatsheet for examples like `contact_passive_lead`, `contact_recommended_employee`, the variant's equivalent)
- The channel-specific action ID + mutation file
- The FF (and whether per-account YAML config is needed)
- The failure mode (per channel — e.g. Paradox is manual-fallback, Randstad requires ETP enablement, Email Service requires a verified sender, RPA requires a worker queue)

---

## Step 7 — Final QA

Run the §5 checklist from `SKILL.md`. Four pieces are non-negotiable regardless of variant:

1. **The engine block is documented.** §3.4 contains the verbatim `past_candidates.logical_settings.<variant>` tree (or, for variants that live entirely under `feature_flags`, the listed FFs) — without it, the variant either never runs or is silently mistuned.
2. **No specific-account default tables.** All "default columns/filters/actions" come from `all_environments/ui_conf/applications/<variant>.yml` and `all_environments/ui_conf/profile/<variant>.yml`. Specific accounts are screenshot-only context.
3. **Data model is stated truthfully.** For variants whose primary entity extends `Application` (`recommended_candidate`-based), `samurai_json` and `attachments` live on the same doc — not in a separate `talent` collection. For `recommended_employee`-based variants (Internal), the equivalent is whatever the entity's parent class is — state it explicitly in §1.
4. **Outreach is treated as in-scope.** The variant's generic outreach action (whatever the YAML calls it) is REQUIRED; channel-specific actions (Email Service / Paradox / Randstad / RPA) are OPTIONAL but listed.

---

## Variant-specific cheatsheet

| Variant | Preset | Table YAML | Profile YAML | Primary entity | Tab FF | Engine block in `all_environments/config.yml` |
|---|---|---|---|---|---|---|
| Passive Fetch | `passive_fetch` | `ui_conf/applications/passive_fetch.yml` | `ui_conf/profile/passive_fetch.yml` | `recommended_candidate` | `PASSIVE_FETCH` | `past_candidates.*` (Passive is the default Fetch — most of `past_candidates` applies) |
| Embedded Passive | `embedded_passive_fetch` | `ui_conf/applications/embedded_passive_fetch.yml` | `ui_conf/profile/embedded_passive_fetch.yml` | `recommended_candidate` | `PASSIVE_FETCH` + `EMBEDDED_PASSIVE_FETCH` | `past_candidates.*` + `feature_flags.enable_non_workday_leads_embedded_fetch` |
| Contingent Passive | `contingent_passive_fetch` | `ui_conf/applications/contingent_passive_fetch.yml` | `ui_conf/profile/contingent_passive_fetch.yml` | `recommended_candidate` (`is_contingent`) | `CONTINGENT_PASSIVE_FETCH` (verify) | `past_candidates.*` (verify if there is a `logical_settings.contingent_passive_fetch` sub-block) |
| Internal Fetch | `internal_fetch` | `ui_conf/applications/internal_fetch.yml` | `ui_conf/profile/internal_fetch.yml` | `recommended_employee` | `INTERNAL_FETCH` (verify) | `past_candidates.logical_settings.internal_fetch.*` (max_distance, employees_limit, max_fast_fetch_recommendations, fast_fetch_min_acceptable_grade, countries / countries_mapping, only_internal_posted_now_reqs, highly_qualified_insight_min_grade, filter_by_degree_level, skills_rating_type_order) |
| Embedded Internal | `embedded_internal_fetch` | `ui_conf/applications/embedded_internal_fetch.yml` | `ui_conf/profile/embedded_internal_fetch.yml` | `recommended_employee` | `INTERNAL_FETCH` + `EMBEDDED_INTERNAL_FETCH` (verify) | Same as Internal + embedded FFs |
| Dynamic (Interactive) | `interactive_fetch` | `ui_conf/applications/interactive_fetch.yml` | `ui_conf/profile/interactive_fetch.yml` | `recommended_candidate` (`is_from_dynamic_fetch`) | `INTERACTIVE_FETCH` (top-level FF in `feature_flags`) | `feature_flags.interactive_fetch` + `feature_flags.new_fetch_profile` + `feature_flags.enable_recommended_by_fetch` (verify any dedicated `logical_settings.interactive_fetch` block) |
| **Reverse Fetch** *(sub-tab — see SKILL.md §3a)* | `reverse_fetch` | **None** — no own YAML | **None** — lives as a sub-tab inside the host profile's overview | host's entity (`recommended_candidate` for Spotlight / Talent Search; `application` for Interactive Fetch host) | Enablement is the **`_with_reverse_fetch` tab-name suffix** in a *host* profile's `tabs_block.tabs` (`talent_overview_with_reverse_fetch` for `spotlight.yml`; `lead_overview_with_reverse_fetch` for `talent_search.yml` / `pipeline_leads.yml`; `df_overview_with_reverse_fetch` for `interactive_fetch.yml` / `contingent_interactive_fetch.yml`). Code constant: `REVERSE_FETCH_TAB_SUFFIX = "_with_reverse_fetch"` (`configuration-api-factory/src/configuration_api_factory/fast_app/constants/reverse_fetch_config.py`) | `past_candidates.logical_settings.reverse_fetch.{redeployment,general}.*` — two modes, each with `is_active`, `exclude_req_phases`, `max_distance`, `max_recommendations`, `apply_days_back` (general only), `min_num_recommendations_considered_enough_coverage` |

> Anything marked **(verify)** is best-effort — confirm in code (Step 0) before quoting it in the output doc.
