---
name: standalone-fetch-requirements
description: >-
  Produce two "Standalone Fetch" deliverables for any Fetch product (Passive
  Fetch, Embedded Passive Fetch, Reverse Fetch, Internal Fetch, Embedded
  Internal Fetch, Dynamic / Interactive Fetch, or Contingent Passive Fetch):
  (1) a comprehensive Confluence-ready markdown requirements document, and
  (2) a short 4-column CSV one-pager summarising the same checklist.
  Captures everything needed to ship the SKU standalone: data contract Brain
  must produce, Mongo collections, ES indices, configuration YAMLs (including
  all_environments/config.yml engine block), feature flags, columns, filters,
  actions, profile sections (Insights / Description / History / Attachments),
  embedded variant deltas, outreach integrations (Email Service / Paradox /
  Randstad / RPA), and the Reverse-Fetch sub-tab special case. Use when the
  user asks to document Standalone Fetch requirements, write a Fetch product
  spec, prepare a Confluence page for any Fetch variant, or list "what we
  need for standalone X fetch"
---

# Standalone Fetch Requirements (Confluence-ready)

> Goal: produce a single comprehensive document that lists **everything** required to ship a given Fetch product as a standalone SKU — data, DBs, configuration, columns, filters, actions, profile, embedded variant, outreach integrations, and feature flags. The output is intended to be posted to Confluence (template: [Standalone Fetch](https://confluence.workday.com/display/HSCG/Standalone+Fetch)).

This skill encodes the methodology used for **Passive Fetch (HSDEV-44171)** and generalises it so the same structure can be applied to **Reverse / Internal / Dynamic / Contingent / Embedded** Fetch.

---

## 1. Inputs — confirm with the user before writing anything

Ask the user (in one batch) and **do not start writing** until answered:

1. **Which Fetch variant** is this document for? (choose one or more — the skill will produce one section per variant chosen)
   - `passive_fetch`
   - `embedded_passive_fetch`
   - `contingent_passive_fetch`
   - `internal_fetch`
   - `embedded_internal_fetch`
   - `interactive_fetch` (aka Dynamic Fetch)
   - `reverse_fetch`
2. **Reference account** to anchor concrete YAMLs (default: `paris` for passive_fetch; ask otherwise). The skill should still prefer **general defaults** (`HSAccountSettings/account_settings/all_environments/ui_conf/applications/<variant>.yml` and `.../ui_conf/profile/<variant>.yml`) and only mention the reference account for screenshot mapping.
3. **Output target**: Confluence page (markdown), local `.md` file, or both. Default — produce **two** files in `~/hiredscore/git/screenit/`:
   - `HSDEV-<ticket>_STANDALONE_<VARIANT>_REQUIREMENTS.md` — the long, detailed doc (matches the existing Passive Fetch artefact location).
   - `HSDEV-<ticket>_STANDALONE_<VARIANT>_SUMMARY.csv` — the short one-pager from [references/summary-csv-template.csv](references/summary-csv-template.csv). Open in Google Sheets / Excel for review meetings; the long doc is the deep reference.
4. **Ticket ID** (optional — used in the filename and as a Jira reference at the top).

If a single variant is chosen, follow the section template once. If multiple variants are chosen, follow the section template for the **primary variant** and add a final "Variant deltas" appendix per additional variant (do **not** duplicate sections — only show the diff).

---

## 2. Workflow — 6 phases

### Phase A — Anchor the variant in code (2 minutes)

For each variant, locate exactly where it branches in screenit so you cite real paths, not assumptions:

```bash
# Inbox table → which ui_conf "block" loads
rg "ui_block\s*=" screenit/screenit/gql/schema/queries/inbox_table.py
# Tab gating
rg "get_inbox_lead_tabs|Feature\.\w+FETCH\w*" screenit/
# Variant preset constants
rg "PASSIVE_FETCH|INTERNAL_FETCH|INTERACTIVE_FETCH|REVERSE_FETCH" gimme/hs_gimme/constants/
```

Confirm:
- The **preset string** (e.g. `passive_fetch`)
- The **ui_conf folder** the table loads (`ui_conf/applications/<variant>.yml` vs `ui_conf/applications_inbox/config.yml` — Spotlight uses the latter; **all** Fetch variants use the former)
- The **profile ui_conf file** (`ui_conf/profile/<variant>.yml`)
- The **feature flag(s)** gating the tab

> Cite the exact file path + line range for each, like the Passive Fetch doc does. Anchors give the document its evergreen value.

### Phase B — Read the actual YAMLs (5 minutes)

For the variant, read these YAMLs in order. The first one (`all_environments/config.yml`) is the **single most important file** and is the easiest to forget — it contains both **global Fetch feature-flag defaults** and **variant-specific tuning knobs** that drive the entire pipeline before the UI ever loads.

1. **General defaults — `config.yml` (REQUIRED — the source of truth for FFs + pipeline knobs)**
   `HSAccountSettings/account_settings/all_environments/config.yml`
   Three sub-trees to extract per variant:
   - **`feature_flags:` (top of file)** — every key whose name contains `fetch` (and the variant's own FF, e.g. `interactive_fetch`, `internal_fetch`). These are the **shipped defaults**; what an account does *not* override is what is in effect.
   - **`past_candidates:`** — Fetch lifecycle defaults shared by all Fetch variants (`run_on_open`, `run_on_post`, `run_on_approve`, `run_on_internal_post`, `licensed_recruiter_only`, `disable_recommendation_emails`, `logical_settings.*`).
   - **`past_candidates.logical_settings.<variant>:`** — variant-specific tuning (e.g. `max_distance`, `employees_limit`, `max_fast_fetch_recommendations`, `apply_days_back`, mode sub-blocks like `reverse_fetch.redeployment` vs `reverse_fetch.general`). Plus sibling blocks the variant depends on: `fast_fetch_grading`, `fetch_auto_outreach`, `career_hub`.
2. **General table defaults**: `HSAccountSettings/account_settings/all_environments/ui_conf/applications/<variant>.yml`
3. **General profile defaults**: `HSAccountSettings/account_settings/all_environments/ui_conf/profile/<variant>.yml`
4. **Reference account** (only for screenshot mapping): `HSAccountSettings/account_settings/all_environments/<account>/ui_conf/applications/<variant>.yml`

Extract from `ui_conf/applications/<variant>.yml`:
- `columns:` (default + `self_service_columns_pool`)
- `filters:` (default + `self_service_filters_pool`)
- `bulk_actions:` (default + `self_service_bulk_actions_pool`)
- `default_sort_field:`, `export_fields:`

Extract from `ui_conf/profile/<variant>.yml`:
- `main_actions:`, `menu_actions:`, `insights:` (default + `self_service_*_pool`)
- `profile_card_sections:`, `dismiss_reasons:`, `tabs_block:`, `context_rules:`

> **Always use the general defaults for the "Default X" tables, not a specific account.** The Passive Fetch v1 of this doc was wrongly account-specific (Paris) and had to be rewritten.
> **Never skip `config.yml`.** If you only document the `ui_conf/*.yml` files you describe the UI without the engine — and an account can have a perfectly populated `ui_conf/profile/<variant>.yml` while the variant itself is disabled at `past_candidates.logical_settings.<variant>.is_active: false`.

### Phase C — Map the data contract (10 minutes)

For the variant, identify the Mongo document Brain produces (or that the equivalent pipeline produces — for Reverse Fetch the entity may be different).

Use the entity schema constants:

| Variant | Primary Mongo doc | Schema file |
|---|---|---|
| `passive_fetch`, `embedded_passive_fetch`, `contingent_passive_fetch` | `recommended_candidate` | `gimme/hs_gimme/constants/objects/recommended_candidate.py` |
| `internal_fetch`, `embedded_internal_fetch` | `recommended_employee` | `gimme/hs_gimme/constants/objects/recommended_employee.py` |
| `interactive_fetch` (Dynamic Fetch) | `recommended_candidate` with `is_from_dynamic_fetch=true` | same as passive |
| `reverse_fetch` | `recommended_candidate` with `is_from_reverse_fetch=true` (verify in code) | same as passive |

For each variant, document:
- **Identity & lifecycle fields** required for the doc to be valid
- **Display fields** required for the table to render (one row per column — see Phase D)
- **Filter-source fields** required for each filter to work
- **Insight-source fields** required for each insight in the YAML

> Remember: there is **no separate `talent` Mongo collection**. `samurai_json`, `attachments`, and `ats_samurai` live on the same doc (inherited from `Application` / `Applicant`). State this explicitly in §1 of the output.

### Phase D — Map each UI element to its origin (15 minutes)

This is the longest phase. For every YAML key, identify the resolver / filter class and the underlying Mongo / ES field. Anchors:

- Field resolvers: `screenit/screenit/gql/adapters/field_resolvers_provider.py` → `FIELD_RESOLVERS` dict (~60 entries)
- Filter classes: `screenit/screenit/gql/adapters/filters/`
- Insight builders: `gimme/hs_gimme/insights/insights_builders/<insight_name>.py`
- ES schema (the source of truth for any indexed field): `data_sync_worker/elastic_db/hs_elastic_db/schema/es_<entity>_schema.yaml`

For every column produce a row:

```
| # | Column ID (YAML) | Resolver class | Field source on <entity> |
```

For every filter:

```
| # | Sidebar label | Filter ID (YAML) | ES field on <entity> | Filter class |
```

For every insight:

```
| Insight ID | Source field(s) on <entity> | Builder |
```

### Phase E — Cover the profile (10 minutes)

For the variant's `ui_conf/profile/<variant>.yml`, document:

- **Tabs strip** (`tabs_block.tabs`) — typically `talent_overview` + `attachments`
- **Left-rail icons** inside Overview — Insights / Description / History (these are baked into the React tab component, not configured per-account; document their data origin)
- **Description sections** (`profile_card_sections`) — each section maps to fields under `samurai_json` on the same doc
- **History tab** — joins to OTHER `application` docs of the same `talent_ids`. Code anchor: `hs_screenit/services/candidate_history/application_history.py`. For Reverse Fetch the join may be different — verify.
- **Attachments tab** — `recommended_candidate.attachments` (dict, same doc) → S3 via `screenit/services/resume_url_service.py`. Code anchor: `hs_screenit/projections/application_attachments_projections.py`

### Phase F — Outreach + Embedded variant + Risks (5 minutes)

- **Outreach integrations** — one subsection per channel the variant supports (Email Service / Paradox / Randstad / RPA). For each, list: action ID, mutation file, feature flag, per-account setup, failure mode. **Outreach is in-scope**, not out-of-scope.
- **Embedded variant** — when documenting an embedded variant, do not duplicate sections; show only the delta (preset, additional FF, `ui_conf/applications/embedded_*.yml` + `ui_conf/profile/embedded_*.yml`, default action set differences, mutation no-ops that return `[{}]`).
- **Risks & open questions** — at least 3 risks with mitigations.

---

## 3. Required output sections (the Confluence template)

Use **`references/section-template.md`** as the authoritative outline. Fill every section; if a section is N/A for the variant, write "N/A — <reason>" rather than deleting it.

Mandatory sections (numbering matches the Passive Fetch artefact `HSDEV-44171_STANDALONE_FETCH_PREREQUISITES.md` so the team can diff variants):

| § | Section | Required deliverable |
|---|---|---|
| TL;DR | 7-row table: "things you must have" | Row per concern: data, ES, configuration, FF, mutations, infra, smoke |
| 1 | Databases & Stores | Mongo collections (REQUIRED + OPTIONAL), ES indices, Postgres, Redis, S3 |
| 2 | The `<entity>` document — required fields by use-case | 2.1 identity/lifecycle, 2.2 table rendering, 2.2b profile Description, 2.3 filters, 2.4 insights |
f| 3 | Configuration files needed | **`all_environments/config.yml`** (global FFs + `past_candidates` + `past_candidates.logical_settings.<variant>` + `fetch_auto_outreach` / `career_hub` as relevant), `ui_conf/applications/<variant>.yml`, `ui_conf/profile/<variant>.yml`, per-account overrides, `account_statuses` (only if History tab is shipped) |
| 4 | Feature Flags | Global defaults from `all_environments/config.yml > feature_flags` (every `*fetch*` key) / REQUIRED ON / Embedded ON / Required OFF / Optional / Outreach FF per channel |
| 5 | Columns — complete catalog | Default columns (from `all_environments/...<variant>.yml`) + `self_service_columns_pool` + sort + `export_fields` |
| 6 | Filters — complete catalog | Default filters + `self_service_filters_pool` |
| 7 | Actions | 7.1 Main actions (with `contact_passive_lead`-style generic + optional channel actions), 7.2 Menu actions, 7.3 Bulk actions (split "most-relevant" first, then "other"), 7.4 Implicit, 7.5 Required mutations + outreach mutations, 7.6 Embedded default action set |
| 8 | Profile — tabs & sections | Tabs strip, left-rail icons (Insights/Description/History), profile_card_sections, full insight catalog, dismiss reasons, History tab fields, Attachments tab fields |
| 9 | External services | Quick matrix + per-service detail (ASS, DAS, App API, Brain/equivalent, GeoNames, HS-DAS, S3, Email Service, Paradox, Randstad, RPA) — each with what it's called for, how, failure mode |
| 10 | Embedded variant — delta from Standalone | Only the diff; do not re-list every field |
| 11 | Outreach integrations | Channel matrix + dispatch flow + per-channel (Email/Paradox/Randstad) setup + rollout plan |
| 12 | Shippable checklist | Tick-box list across Brain / ATS / per-account / infra / code / smoke test |
| 13 | Risks | At least 3, each with mitigation |
| 14 | Cross-references | Sister docs + every code anchor used |

---

## 3a. Special case — **sub-tab Fetch variants (Reverse Fetch)**

**Reverse Fetch is not a top-level Fetch tab.** It is a sub-tab inside another Fetch variant's **profile overview**, surfaced as a "Recommendations" panel with a small set of actions (`Recommend`, `Contact`). For this variant, the standard template sections work differently — **skip or N/A** the ones marked below.

| Aspect | What changes for Reverse Fetch |
|---|---|
| **Top-level tab** | None. Reverse Fetch never appears in the inbox sidebar. |
| **`ui_conf/applications/reverse_fetch.yml`** | **Does not exist.** Do not look for it. |
| **`ui_conf/profile/reverse_fetch.yml`** | **Does not exist.** Do not look for it. |
| **Enablement** | Driven by **`tabs_block.tabs`** in a *host* profile YAML. The tab name has the suffix **`_with_reverse_fetch`**. Code constant: `REVERSE_FETCH_TAB_SUFFIX = "_with_reverse_fetch"` (`configuration-api-factory/src/configuration_api_factory/fast_app/constants/reverse_fetch_config.py`). |
| **Host profiles (3 variants of the suffix)** | • `talent_overview_with_reverse_fetch` → `ui_conf/profile/spotlight.yml` (Applicants)<br>• `lead_overview_with_reverse_fetch` → `ui_conf/profile/talent_search.yml` or `ui_conf/profile/pipeline_leads.yml` (Talent Search / Pipeline Leads)<br>• `df_overview_with_reverse_fetch` → `ui_conf/profile/interactive_fetch.yml` or `ui_conf/profile/contingent_interactive_fetch.yml` (Dynamic Fetch) |
| **"Enabled" boolean** | **Derived**, not stored — true if any of the three host profile YAMLs contains the suffix in `tabs_block.tabs`. Self-service write swaps `<base_tab>` ↔ `<base_tab>_with_reverse_fetch` across the relevant host YAMLs. |
| **Engine config (`all_environments/config.yml`)** | Still required: `past_candidates.logical_settings.reverse_fetch.{redeployment,general}.*`. **This part is the same as every other variant** — keep it in §3.4. |
| **Mongo / ES** | Reuses the host's data — `recommended_candidate` for Spotlight / Talent Search, etc. There is **no separate Reverse Fetch entity** to filter or index by; the data contract row in §2 of the doc points at the host's entity. |
| **Sections to mark N/A in the long doc** | §5 Columns, §6 Filters, §8.3 Description sections, §8.4 Insights, §8.5 Dismiss reasons, §8.6 History tab, §8.7 Attachments tab — Reverse Fetch is **actions-only**. |
| **Sections to keep** | §1 Stores, §2 Data contract (point at the host's entity), §3.4 Engine config (`logical_settings.reverse_fetch`), §3.* with the host profile YAML path + the `_with_reverse_fetch` tab name, §4 FFs, §7 Actions (`Recommend`, `Contact`), §9 External services (Brain still produces the recommendations), §11 Outreach (`Contact` action), §12 Checklist, §13 Risks. |
| **CSV one-pager** | The CSV template's first row already calls this out — write `N/A — Reverse Fetch is a sub-tab` in the `Where / Source` cell of any row that doesn't apply (Columns, Filters, Profile Description/Insights/History/Attachments, Sorting, Embedded). |

> **Detection recipe** for any future "sub-tab" variant (use this in Phase A): if Phase B can't find `ui_conf/applications/<variant>.yml` or `ui_conf/profile/<variant>.yml` in `all_environments/` **and** the variant appears as a `_with_<variant>` suffix in some other profile's `tabs_block.tabs`, treat it as a sub-tab variant and follow the table above.

---

## 4. Anti-patterns (caught the hard way on Passive Fetch — do not repeat)

These are explicit mistakes the Passive Fetch v1 made; **double-check each before you ship**:

| Anti-pattern | Why it's wrong | Correct |
|---|---|---|
| Documenting only `ui_conf/*` and skipping `all_environments/config.yml` | The `ui_conf/*` files describe what the UI *shows*; `config.yml > past_candidates.logical_settings.<variant>` is what makes the variant *run*. An account with a perfect `ui_conf` and no engine block sees nothing. | Always document `all_environments/config.yml > feature_flags`, `past_candidates`, and `past_candidates.logical_settings.<variant>` — paste the shipped defaults verbatim |
| Looking for `ui_conf/applications/reverse_fetch.yml` or `ui_conf/profile/reverse_fetch.yml` | Reverse Fetch is a **sub-tab** inside another variant's profile overview — it has no own table or profile YAML. Enablement is the `_with_reverse_fetch` tab suffix in a host profile (`spotlight.yml` / `talent_search.yml` / `pipeline_leads.yml` / `interactive_fetch.yml` / `contingent_interactive_fetch.yml`). | Follow §3a "Special case — sub-tab Fetch variants" |
| Citing `ui_conf/applications_inbox/config.yml > <variant>` for the Fetch table | `applications_inbox` is the **Spotlight (Applicants)** tab. Fetch loads from `ui_conf/applications/<variant>.yml` (`screenit/screenit/gql/schema/queries/inbox_table.py:44`). | Always cite `ui_conf/applications/<variant>.yml` for Fetch variants |
| Listing a Mongo `talent` collection | There is **no** Mongo `talent` collection. `Talent` is identifier-only (`gimme/hs_gimme/constants/objects/talent.py`); `samurai_json` lives on the same `recommended_candidate` doc via `Application`/`Applicant` inheritance. | State this in §1 explicitly and join only to `application` for History |
| Using a specific account (e.g. Paris) for the "default columns/filters/actions" tables | These tables describe the **shipped default**, not a customer override | Read `account_settings/all_environments/ui_conf/applications/<variant>.yml` for general defaults |
| Marking Email Service / Paradox / Randstad / RPA as "out of scope" | Outreach is the entire point of `contact_passive_lead` and the equivalent actions on other variants | Mark each as "YES if shipping <channel> outreach" and dedicate §11 to integrations |
| Using Spotlight-style action IDs (`status_change`, `multiple_status_change`) in Fetch examples | Fetch uses `fetch_status_change` + `disposition` | Verify against the YAML; never copy across products |
| Using `recommendation_status` / `candidate_status_change_date` as Fetch column IDs | Fetch uses `fetch_status` + `fetch_status_change_date` (mapped via `fetch_status_configuration`) | This is exactly what `Feature.UNIFIED_FETCH_STATUSES` is meant to clean up |
| Forgetting `entity_favorite` / `is_external_talent_pool` differences between standalone and embedded | Embedded typically drops both | Show the diff in §10 |

---

## 5. Validation before handoff

Before sharing the document with the user / posting to Confluence:

- [ ] Every code reference uses an exact file path (and a line range when citing a specific function)
- [ ] Every "default" table is from `all_environments/ui_conf/...` — not a customer-specific account
- [ ] §3.4 contains the **verbatim** shipped variant tree from `all_environments/config.yml > past_candidates.logical_settings.<variant>` (plus relevant siblings like `fetch_auto_outreach`, `career_hub`, `fast_fetch_grading`) with each key explained
- [ ] §4.0 lists every `feature_flags.*` key whose name contains `fetch` (or whose name is the variant itself, e.g. `interactive_fetch`, `internal_fetch`) with its shipped default
- [ ] CSV one-pager produced alongside the md doc, with every `<variant>` / `<entity>` placeholder substituted
- [ ] CSV row count is reasonable (≈30–40 rows). If you've blown past 50, you're duplicating the long doc — trim back to the categories in `references/summary-csv-template.csv`
- [ ] §1 explicitly states there is no `talent` Mongo collection (for variants that use `recommended_candidate`)
- [ ] §7.1 includes `contact_passive_lead` (or the variant's equivalent generic outreach action) as REQUIRED, not out-of-scope
- [ ] §7.3 lists most-relevant bulk actions first
- [ ] §9 includes Email Service / Paradox / Randstad / RPA as in-scope when shipping outreach
- [ ] §10 (embedded) only contains the **delta** from standalone — no duplicated content
- [ ] §11 covers per-channel setup, not just the mutation files
- [ ] §13 has at least 3 risks, each with mitigation
- [ ] Cross-references in §14 point to the sister `_FLOW.md`, `_DEPENDENCIES.md`, `_BRAIN_INTEGRATION.md` artefacts if they exist for the variant

---

## 6. Useful references

- **Section template** for the long doc (fill this in): [references/section-template.md](references/section-template.md)
- **Summary CSV template** for the one-pager (fill this in): [references/summary-csv-template.csv](references/summary-csv-template.csv)
- **Methodology** (longer playbook, including grep recipes for each variant): [references/methodology.md](references/methodology.md)
- **Passive Fetch example output** (gold standard — what we want for every other variant):
  - `screenit/HSDEV-44171_STANDALONE_FETCH_PREREQUISITES.md` (the prerequisites checklist — closest to what Confluence wants)
  - `screenit/HSDEV-44171_PASSIVE_FETCH_FLOW.md` (end-to-end flow)
  - `screenit/HSDEV-44171_PASSIVE_FETCH_DEPENDENCIES.md` (exhaustive inventory)
  - `screenit/HSDEV-44171_PASSIVE_FETCH_BRAIN_INTEGRATION.md` (Brain field-origin view)
- **Confluence target style**: [Standalone Fetch (HSCG)](https://confluence.workday.com/display/HSCG/Standalone+Fetch)

---

## 7. Handoff

When done:

1. Write **both** deliverables to the paths agreed in §1.3 (defaults under `~/hiredscore/git/screenit/`):
   - `HSDEV-<ticket>_STANDALONE_<VARIANT>_REQUIREMENTS.md` — the long doc from `references/section-template.md`.
   - `HSDEV-<ticket>_STANDALONE_<VARIANT>_SUMMARY.csv` — the one-pager from `references/summary-csv-template.csv` with placeholders replaced for the variant. **Do not invent rows**; only the categories in the template are required. Add a row only when the variant introduces a category that isn't already there (e.g. a new mode sub-block in `past_candidates.logical_settings.<variant>`).
2. Run the validation checklist (§5) — it covers both files.
3. Tell the user:
   - Both file paths
   - Variant(s) covered
   - Open questions (from §13 of the md doc)
   - Suggested Confluence page title (e.g. *"Standalone Reverse Fetch — Requirements"*) — attach the CSV as a child page or upload it as an attachment to that page
4. If the user wants the Confluence page created, ask whether to upload via the Confluence MCP server or to leave the markdown + CSV for manual paste / upload.
