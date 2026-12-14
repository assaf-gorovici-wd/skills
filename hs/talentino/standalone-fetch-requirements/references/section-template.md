# Standalone Fetch Requirements — Section Template

> Fill every section. If a section is N/A for the variant, write **"N/A — <reason>"**. Keep numbering stable across variants so the team can diff Passive vs Reverse vs Internal etc.
>
> **Sub-tab variants (Reverse Fetch)** — Reverse Fetch is a sub-tab inside another variant's profile overview. It has **no** `ui_conf/applications/<variant>.yml` or `ui_conf/profile/<variant>.yml`, **no** columns / filters / insights / dismiss reasons / sorting / history / attachments of its own — only actions (Recommend, Contact). Fill §1, §2 (point at the host's entity), §3.4 (`logical_settings.reverse_fetch`), §3.6 (Reverse Fetch enablement — see below), §4, §7 (actions only), §9, §11–§14. Mark §5 / §6 / §8.3 / §8.4 / §8.5 / §8.6 / §8.7 / §10 as **"N/A — sub-tab variant"**. See `SKILL.md` §3a for the full table.

Replace placeholders:
- `<VARIANT>` — uppercase variant name (e.g. `PASSIVE`, `REVERSE`, `INTERNAL`, `EMBEDDED_PASSIVE`, `DYNAMIC`)
- `<variant>` — preset string used in code (e.g. `passive_fetch`, `reverse_fetch`, `internal_fetch`, `embedded_passive_fetch`, `interactive_fetch`)
- `<entity>` — Mongo collection / class name (`recommended_candidate`, `recommended_employee`, …)
- `<ticket>` — Jira ticket (e.g. `HSDEV-44171`)

---

```markdown
# <ticket> — Standalone <VARIANT> Fetch: Complete Prerequisites Checklist

> **Purpose**: a single, exhaustive list of *everything* that must exist for <VARIANT> Fetch to be sold and shipped as a standalone product.
> Companion docs (if produced): `<ticket>_<VARIANT>_FETCH_FLOW.md`, `<ticket>_<VARIANT>_FETCH_DEPENDENCIES.md`, `<ticket>_<VARIANT>_FETCH_BRAIN_INTEGRATION.md`.
> **Out of scope** (still): Celery internals, business rules, configuration-api-factory.
> **In scope** (added): outreach via Email Service / Paradox / Randstad and RPA-driven outreach are part of Standalone Fetch — see §11.

---

## TL;DR — 7 things you must have

| # | What | Owner | Without it… |
|---|---|---|---|
| 1 | A `<entity>` Mongo document per (<row scope>) — including parsed `samurai_json` and `attachments` (these live on the same doc when <entity> extends `Application`) | <upstream pipeline> | No row appears / profile Description tab empty |
| 2 | The doc indexed into the `<entity>` ES index | data_sync_worker | Table query returns empty / filters break |
| 3 | A `req` Mongo document the recommendation points to | ATS connector | Header, distance, auth all break |
| 4 | `application` Mongo documents for the candidate's other reqs | ATS connector | Profile History tab empty |
| 5 | The required Feature Flags set per account | DevOps / FF rollout | Tab hidden, embedded broken |
| 6 | The required HSAccountSettings YAMLs per account: `config.yml > past_candidates.logical_settings.<variant>` (variant must be `is_active: true` / tuned), `ui_conf/applications/<variant>.yml`, `ui_conf/profile/<variant>.yml` | TIC / Self-Service | Variant never runs / UI renders blank columns/profile |
| 7 | The required GraphQL mutations available | Already in screenit | No status changes / no outreach possible |

> **Important — there is no separate Mongo `talent` collection** (for variants that use `recommended_candidate` / `recommended_employee`). The actual parsed-resume content (`samurai_json`), `attachments`, and `ats_samurai` live on the **same** doc via `Application` / `Applicant` inheritance.

---

## 1. Databases & Stores you need

### 1.1 MongoDB collections (REQUIRED)
| # | Collection | Required for | Owner that writes it |
|---|---|---|---|

### 1.2 MongoDB collections (OPTIONAL)
| Collection | Needed only if… |
|---|---|

### 1.3 Elasticsearch indices (REQUIRED)
| Index | Required for | Schema |
|---|---|---|

### 1.4 PostgreSQL tables
| Table | Needed only if… |
|---|---|

### 1.5 Redis
| Key namespace | Purpose | Owner |
|---|---|---|

### 1.6 S3 / Blob storage
| Bucket | Required for |
|---|---|

---

## 2. The `<entity>` document — required fields by use-case

Schema constants: `gimme/hs_gimme/constants/objects/<entity>.py`.

### 2.1 Required for the doc to be valid

### 2.2 Required for the **table** to render

### 2.2b Required for the **profile Description tab** to render

### 2.3 Required for **filters** to work (drives ES filter values)

### 2.4 Required for **insights** (per insight; populate only those you ship)

---

## 3. Configuration files needed (per account)

### 3.1 HSAccountSettings YAMLs (REQUIRED)
| # | File | Section keys that matter | Drives |
|---|---|---|---|
| 1 | `account_settings/all_environments/config.yml` (shipped default) **and** `account_settings/<env>/<account>/config.yml` (per-account override) | `feature_flags.*` (top of file — every `*fetch*` key), `past_candidates.*`, `past_candidates.logical_settings.<variant>.*`, `past_candidates.logical_settings.fetch_auto_outreach.*` (if shipping outreach), `past_candidates.logical_settings.career_hub.*` (if relevant) | Whether the variant runs at all, all pipeline tuning, outreach gating |
| 2 | `account_settings/<env>/<account>/ui_conf/applications/<variant>.yml` | `columns`, `filters`, `bulk_actions`, `default_sort_field`, `export_fields`, `self_service_*_pool` | Table |
| 3 | `account_settings/<env>/<account>/ui_conf/profile/<variant>.yml` | `tabs_block.tabs`, `main_actions`, `menu_actions`, `insights`, `profile_card_sections`, `dismiss_reasons`, `context_rules`, `self_service_*_pool` | Profile |
| 4 | `account_settings/<env>/<account>/account_statuses/*.yml` | Status code → cell ID mapping | Only the History tab |

### 3.2 HSAccountSettings YAMLs for Embedded variant
| File | Notes |
|---|---|

### 3.3 HSAccountSettings YAMLs (OPTIONAL)
| File | Needed only if… |
|---|---|

### 3.4 `all_environments/config.yml` — variant block (paste the shipped defaults)
> Path in the file: `past_candidates > logical_settings > <variant>` (and sibling blocks the variant uses: `fast_fetch_grading`, `fetch_auto_outreach`, `career_hub`). These are the **shipped defaults**; an account inherits them unless its own `config.yml` overrides the key.

```yaml
past_candidates:
  run_on_open: <bool>
  run_on_post: <bool>
  run_on_approve: <bool>
  run_on_internal_post: <bool>
  licensed_recruiter_only: <bool>
  disable_recommendation_emails: <bool>
  logical_settings:
    <variant>:
      # paste every key from all_environments/config.yml verbatim
      <key>: <value>
    # paste any sibling sub-blocks the variant relies on
    fast_fetch_grading: { ... }
    fetch_auto_outreach: { ... }
    career_hub: { ... }
```

For each key explain in one line: **what it controls**, **safe range**, **what breaks if missing**.

### 3.5 HSConfiguration files (shipped with code)
| File | Purpose |
|---|---|

### 3.6 Sub-tab enablement (Reverse Fetch only — otherwise N/A)
> Reverse Fetch has no own `ui_conf` files. It is enabled by adding a tab whose name ends in **`_with_reverse_fetch`** to a *host* profile's `tabs_block.tabs`. Code constant: `REVERSE_FETCH_TAB_SUFFIX = "_with_reverse_fetch"` (`configuration-api-factory/src/configuration_api_factory/fast_app/constants/reverse_fetch_config.py`).

| Host profile | Host YAML | Tab name to add (replaces the base tab) |
|---|---|---|
| Applicants / Spotlight | `account_settings/<env>/<account>/ui_conf/profile/spotlight.yml` | `talent_overview_with_reverse_fetch` (swaps `talent_overview`) |
| Talent Search | `account_settings/<env>/<account>/ui_conf/profile/talent_search.yml` | `lead_overview_with_reverse_fetch` (swaps `lead_overview`) |
| Pipeline Leads | `account_settings/<env>/<account>/ui_conf/profile/pipeline_leads.yml` | `lead_overview_with_reverse_fetch` (swaps `lead_overview`) |
| Dynamic / Interactive Fetch | `account_settings/<env>/<account>/ui_conf/profile/interactive_fetch.yml` | `df_overview_with_reverse_fetch` (swaps `df_overview`) |
| Contingent Dynamic Fetch | `account_settings/<env>/<account>/ui_conf/profile/contingent_interactive_fetch.yml` | `df_overview_with_reverse_fetch` (swaps `df_overview`) |

The **"Reverse Fetch enabled"** state is **derived**, not stored — true if any of the host YAMLs above contains the `_with_reverse_fetch` tab. A self-service PUT can touch up to 4 YAML files in one operation.

---

## 4. Feature Flags — minimum matrix

### 4.0 Shipped defaults from `all_environments/config.yml > feature_flags`
> Paste every `feature_flags.*` key whose name contains `fetch` or that gates the variant (e.g. `interactive_fetch`, `internal_fetch`, `unified_fetch_statuses`, `new_fetch_profile`, `enable_non_workday_leads_embedded_fetch`, `enable_recommended_by_fetch`, `enable_fetch_reasons_per_account`, `enable_new_table_in_fetch_tab`, `remove_fetch_updated_in_column`). These are what an account inherits **unless overridden**.

| Flag (in `feature_flags`) | Shipped default | Relevant to this variant because… |
|---|---|---|

### 4.1 REQUIRED ON (per account)
| Flag | Required for | Code that gates it |
|---|---|---|

### 4.2 REQUIRED ON for Embedded variant only
### 4.3 REQUIRED OFF (or irrelevant) for Standalone
### 4.4 OPTIONAL
### 4.5 Outreach feature flags (per channel)
| Flag | Enable if shipping… |
|---|---|

---

## 5. Columns — the complete catalog

> Listed in `ui_conf/applications/<variant>.yml > columns` (top-level key). Resolvers registered in `screenit/screenit/gql/adapters/field_resolvers_provider.py > FIELD_RESOLVERS`.

### 5.1 Default columns (from `all_environments/ui_conf/applications/<variant>.yml`)
| # | Column ID | Resolver class | Field source on `<entity>` |
|---|---|---|---|

### 5.2 Other columns supported (from `self_service_columns_pool` in the general defaults)
### 5.3 Sort (`default_sort_field`)
### 5.4 Export fields (general default)

---

## 6. Filters — the complete catalog

> Listed in `ui_conf/applications/<variant>.yml > filters`. Implemented in `screenit/screenit/gql/adapters/filters/`.

### 6.1 Default filters (from `all_environments/...`)
| # | Sidebar label | Filter ID | ES field on `<entity>` | Filter class |
|---|---|---|---|---|

### 6.2 Other filters available (from `self_service_filters_pool`)

---

## 7. Actions — the complete catalog

### 7.1 Profile main actions
| Action ID | Icon / label | What it does | Required? | GQL mutation |
|---|---|---|---|---|

#### 7.1b Optional outreach actions (per channel)

### 7.2 Profile menu actions (••• menu)
### 7.3 Bulk actions (table-level)
#### 7.3a Most-relevant bulk actions (default set)
#### 7.3b Other bulk actions (less common)

### 7.4 Implicit actions (automatic)
### 7.5 Required GraphQL mutations
#### Outreach mutations
### 7.6 Embedded variant — default action set

---

## 8. Profile — required tabs & sections

### 8.1 Tabs (top strip)
### 8.2 Left rail icons inside Overview
| Icon | Always shows | Data source |
|---|---|---|
| Insights (lightbulb) | If `insights:` list is non-empty | `<entity>` + computed by `gimme/hs_gimme/insights/insights_builders/` |
| Description (page) | If `samurai_json` is populated on the doc | `<entity>.samurai_json` |
| History (clock) | If the candidate has any other `application` doc | `application` joined with `req` |

### 8.3 Description sections (right-hand panel)
```yaml
profile_card_sections:
  - personal_details
  - summary
  - work_experience
  - education
  - skills
```

### 8.4 Insights — full catalog available for <VARIANT> Fetch
> From `account_settings/all_environments/ui_conf/profile/<variant>.yml > self_service_insights_pool`.

```
insight_<name>                  ← <source field>
```

### 8.5 Dismiss reasons
### 8.6 History tab — required collections
### 8.7 Attachments tab — required fields

---

## 9. External services needed at runtime

### 9.1 Quick matrix
| Service | Purpose for Fetch | Required for standalone? |
|---|---|---|

### 9.2 Per-service detail
> One subsection per service (ASS, DAS, App API, Brain / equivalent, GeoNames, HS-DAS, S3, Email Service, Paradox, Randstad, RPA): what Fetch calls it for, how, failure mode, standalone consideration.

---

## 10. Embedded variant — the delta from Standalone

| Delta | Where |
|---|---|

---

## 11. Outreach integrations (Email Service, Paradox, Randstad)

### 11.1 Channel matrix
| Channel | UI action ID | GQL mutation | FF | Per-account setup |
|---|---|---|---|---|

### 11.2 How the generic outreach action dispatches per channel
### 11.3 Email Service — what Brain / Standalone needs to provide
### 11.4 Paradox — what Brain / Standalone needs to provide
### 11.5 Randstad — what Brain / Standalone needs to provide
### 11.6 Recommended rollout per outreach channel

---

## 12. The shippable checklist (print this, tick this)

### Brain pipeline (or equivalent producer)
- [ ] Produces `<entity>` Mongo doc with all §2.1 fields
- [ ] Denormalised display fields in §2.2 populated
- [ ] §2.3 filter-driving fields populated
- [ ] §2.4 insight inputs populated
- [ ] `<entity>.samurai_json` populated — required for Description tab
- [ ] `<entity>.attachments` populated — required for Attachments tab

### ATS connectors / Talent
- [ ] `req` doc current
- [ ] `application` collection current (drives History)

### Per-account configuration
- [ ] Variant active: `config.yml > past_candidates.logical_settings.<variant>` present and (where applicable) `is_active: true`
- [ ] `config.yml > past_candidates` lifecycle keys aligned with desired triggers (`run_on_open`, `run_on_post`, `run_on_approve`, `run_on_internal_post`)
- [ ] Required FFs set in `config.yml > feature_flags` (see §4.0 and §4.1)
- [ ] `ui_conf/applications/<variant>.yml` populated
- [ ] `ui_conf/profile/<variant>.yml` populated
- [ ] `config.yml > past_candidates.logical_settings.fetch_auto_outreach` present (only if shipping auto-outreach)

### Infrastructure
- [ ] Mongo collections (§1.1)
- [ ] ES `<entity>` index up-to-date (data_sync_worker running)
- [ ] Redis (ASS cache will warm)
- [ ] S3 reachable

### Code / mutations
- [ ] All mutations in §7.5 deployed and tested

### Smoke test
- [ ] `cloud.hiredscore.com/#/req/<reqId>?phase=<variant>` shows ≥1 row
- [ ] Profile opens with 3 left-rail icons populated
- [ ] Status change persists
- [ ] Dismiss persists
- [ ] Attachment downloads
- [ ] Embedded URL works (if shipping embedded)

---

## 13. The biggest risks

1. **<Risk 1>** — <description>. *Mitigation*: <action>.
2. **<Risk 2>** — <description>. *Mitigation*: <action>.
3. **<Risk 3>** — <description>. *Mitigation*: <action>.

---

## 14. Cross-references

- Sister docs (if any): `<ticket>_<VARIANT>_FETCH_FLOW.md`, `<ticket>_<VARIANT>_FETCH_DEPENDENCIES.md`, `<ticket>_<VARIANT>_FETCH_BRAIN_INTEGRATION.md`
- Code anchors:
  - Schema: `gimme/hs_gimme/constants/objects/<entity>.py`
  - Table resolver: `screenit/screenit/gql/schema/queries/inbox_table.py`
  - Profile resolver: `screenit/screenit/gql/schema/queries/profile.py`
  - History service: `hs_screenit/hs_screenit/services/candidate_history/application_history.py`
  - Attachments projection: `hs_screenit/hs_screenit/projections/application_attachments_projections.py`
  - Field resolver registry: `screenit/screenit/gql/adapters/field_resolvers_provider.py`
  - ES schema: `data_sync_worker/elastic_db/hs_elastic_db/schema/es_<entity>_schema.yaml`
  - Insight builders: `gimme/hs_gimme/insights/insights_builders/`
  - Inbox tab gating: `screenit/screenit/services/inbox_service.py`
  - Feature flags: `gimme/hs_gimme/constants/feature.py`
```
