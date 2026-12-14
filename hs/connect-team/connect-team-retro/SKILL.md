---
name: connect-team-retro
description: >-
  Facilitate HS Core Connect team sprint retros: create the next Confluence page
  under HSCG Sprint Retro from the team template, carry forward New Action Items
  from the previous retro into Previous Action Items, guide the facilitator
  section-by-section via AskQuestion, and publish updates via Confluence MCP.
  Jira-dependent sections stay empty for manual fill (v1). Use when the user
  invokes /connect-team-retro, asks to start a sprint retro, or prepare the
  Connect team retro doc.
---

# connect-team-retro

Automate Connect team sprint retro prep and facilitation. Creates a new page under [Sprint Retro](https://confluence.workday.com/display/HSCG/Sprint+Retro) from the [team template](https://confluence.workday.com/pages/viewpage.action?pageId=3884450395), rolls **New Action Items** from the latest prior retro into **Previous Action Items**, then walks the facilitator through each section.

Scope: **HS Core Connect** / **HSCG** only (v1). Opt in via `connect-team` in `~/.config/hs-ai-knowledge/hs_skill_scopes`.

## Inputs

| Input | Required | Notes |
|-------|----------|-------|
| Retro date | No | **Default:** today as `DD/MM/YYYY` for the page title `Connect Team - Retro DD/MM/YYYY`. Override only if the user supplies a date |
| Title override | No | Default: `Connect Team - Retro <DD/MM/YYYY>` |
| Parent page | No | **Fixed default:** [Sprint Retro](https://confluence.workday.com/display/HSCG/Sprint+Retro) — `parentPageId = "3884810738"`, `spaceKey = "HSCG"`. Do not ask unless the user explicitly overrides |
| Template page | No | **Fixed default:** [Template Connect Team - Retro DD/MM/YYYY](https://confluence.workday.com/pages/viewpage.action?pageId=3884450395) — `templatePageId = "3884450395"`. Do not ask unless the user explicitly overrides |
| Facilitation mode | No | `create-only` (default) creates the page and stops; `facilitate` continues through all sections with `AskQuestion` |

If the user only said `/connect-team-retro`, run **create-only** first, show the new page URL, then offer facilitation.

## Required MCPs

| MCP | Used for |
|-----|----------|
| `user-confluence` (`get_page_content`, `manage_page`, `search_confluence`) | Read template + prior retro; list child pages; create and update the retro page |

Stop and ask the user to enable Confluence MCP if missing. **No Jira MCP in v1.**

## Fixed defaults (do not prompt)

| Constant | Value |
|----------|-------|
| `spaceKey` | `HSCG` |
| `parentPageId` | `3884810738` ([Sprint Retro](https://confluence.workday.com/display/HSCG/Sprint+Retro)) |
| `templatePageId` | `3884450395` |
| Title prefix | `Connect Team - Retro` |
| Title date format | `DD/MM/YYYY` |
| Exclude from “previous retro” lookup | Template page `3884450395` |

Canonical Confluence base: `https://confluence.workday.com/` — never embed MCP proxy URLs (`http://127.0.0.1:...`) in user-facing output. See [references/confluence-urls.md](references/confluence-urls.md).

## Workflow

### Phase 0 — Pre-flight

1. Confirm mode: `create-only` or `facilitate` (default `create-only` unless user asked to run the meeting).
2. Resolve retro date → `title = "Connect Team - Retro {DD/MM/YYYY}"`.
3. Persist scope to `/tmp/connect_retro_scope.json`:

```json
{
  "space_key": "HSCG",
  "parent_page_id": "3884810738",
  "template_page_id": "3884450395",
  "title": "Connect Team - Retro 10/06/2026",
  "mode": "create-only"
}
```

### Phase 1 — Duplicate check

One CQL call — same `parent` filter as Phase 2:

```
search_confluence action=cql
cql: space = HSCG AND parent = 3884810738 AND title = "<title>" AND type = page
```

If found → warn, print the canonical URL, and **AskQuestion**: open/update existing page or abort. Do not create a duplicate unless the user explicitly chooses to create anyway with a different title.

### Phase 2 — Find previous retro and extract action items

Follow **[references/find-previous-retro.md](references/find-previous-retro.md)** — mandatory, do not skip steps.

**Critical:** The Sprint Retro page tree is **not** chronological (it groups by day-of-month: 01, 03, … 25, 26). `15/02/2026` can appear near `25/05/2026` in the sidebar but is **months earlier**. Never pick by list position, first CQL hit, or a page ID from an earlier turn.

1. **Collect all** child pages — single CQL: `space = HSCG AND parent = 3884810738 AND type = page` (paginate). Filter to `Connect Team - Retro DD/MM/YYYY` titles in memory. Do **not** use `ancestor` or space-wide `title ~` queries — see [find-previous-retro.md](references/find-previous-retro.md).
2. **Parse** every title as `Connect Team - Retro DD/MM/YYYY` → calendar date (day/month/year).
3. **Rank** in memory: latest `parsed_date` strictly **before** the new retro date; tie-break `lastModified`.
4. **Prove the pick** in chat — table of top 3 candidates by date + explicit line: `Selected previous retro: …` with canonical URL. Example: new `10/06/2026` → previous **`25/05/2026`**, not `15/02/2026`.
5. `get_page_content(pageId=<selected>, detail_level=verbose)` → extract **New Action Items** (see [references/section-carryover.md](references/section-carryover.md)).
6. If no previous retro → `previous_action_items = ""` and note in chat.

Record in `/tmp/connect_retro_carryover.json`:

```json
{
  "previous_page_id": "<id>",
  "previous_title": "Connect Team - Retro 25/05/2026",
  "previous_parsed_date": "2026-05-25",
  "new_parsed_date": "2026-06-10",
  "selection_reason": "latest calendar date before new retro",
  "previous_action_items_excerpt": "..."
}
```

### Phase 3 — Build page body from template

1. `get_page_content(pageId=3884450395, detail_level=verbose)` — primary source for body structure (status macros, tables, task lists).
2. If Confluence read fails, fall back to [`assets/retro-template.xhtml`](assets/retro-template.xhtml).
3. Clear Jira-dependent / manual-fill sections (leave structure, empty cells):
   - **Sprint Goals** table — empty Goal/Status/Comment cells
   - **Logging hours per team member** / **Burndown Chart** — leave placeholder only
   - **Tickets Added Mid Sprint** — empty rows
4. Inject `previous_action_items` into **Previous Action Items** immediately after the section’s status macro (replace any placeholder task items from the template).
5. Reset **New Action Items** to two empty incomplete tasks (match template shape).
6. Write rendered body to `/tmp/connect_retro_body.xhtml` (or storage-format string).

### Phase 4 — Create the Confluence page

Show the user: title, parent, whether carry-over was applied (prior retro title + item count), and first ~30 lines of body.

Ask once: *"Create this retro page under Sprint Retro (HSCG)?"*

On yes, call `manage_page`:

```json
{
  "action": "create",
  "action_data": {
    "title": "<title>",
    "spaceKey": "HSCG",
    "parentPageId": "3884810738",
    "content": "<full storage body>"
  }
}
```

Capture `id`; build canonical URL: `https://confluence.workday.com/pages/viewpage.action?pageId=<id>`.

If `mode` is `create-only`, print the URL and offer facilitation → stop unless user accepts.

### Phase 5 — Facilitate (optional)

Walk sections **in order**. For each, briefly explain the purpose, use `AskQuestion` to collect input, then `manage_page` `update` with `mode: append_after_heading` or `replace` for that section only:

| # | Section | Notes |
|---|---------|-------|
| 1 | Sprint Characteristics | Bullet list of sprint themes |
| 2 | Sprint Goals | Fill Goal/Status/Comment table — **manual** (no Jira) |
| 3 | Previous Action Items | Review carried-over items; mark done / still open |
| 4 | Logging hours / Burndown | **Manual** — user pastes or describes |
| 5 | What did we learn | Went well / Didn't go well / Actions table |
| 6 | New Action Items | Task list for next sprint |
| 7 | Estimations Retro | Free text |
| 8 | Manual Investigations | Table rows |
| 9 | Tickets Added Mid Sprint | **Manual** table fill |

After each update, confirm success before the next section.

### Phase 6 — Confirm

```text
Retro page: https://confluence.workday.com/pages/viewpage.action?pageId=<id>
Previous action items copied from: <previous_title or "(none)">
```

### Phase 7 — Clean up

```bash
rm -f /tmp/connect_retro_scope.json /tmp/connect_retro_carryover.json /tmp/connect_retro_body.xhtml
```

Best-effort even on failure.

## Guardrails

- **Never** overwrite an existing retro page (`create` only; use `update` on the page created in this session).
- **Never** push a page that still contains unfilled Sprint Characteristics (live Confluence template placeholders `a`/`b`/`c`, or empty `<li></li>` bullets in the fallback XHTML) unless the user explicitly skipped that section.
- **Never** use Jira MCP in v1 — sprint-data sections stay manual.
- **Never** embed `127.0.0.1` Confluence proxy URLs in output.
- **Never** call `search_confluence` except for Sprint Retro listing/duplicate check — and only with `parent = 3884810738` (never `ancestor`, never space-wide `title ~`).
- **Never** select the previous retro from Confluence tree order, first CQL row, or cached page IDs — always run the full chronological ranking in [references/find-previous-retro.md](references/find-previous-retro.md).

## Files

| Path | Purpose |
|------|---------|
| [`assets/retro-template.xhtml`](assets/retro-template.xhtml) | Fallback Confluence storage body when template fetch fails |
| [`references/confluence-urls.md`](references/confluence-urls.md) | Canonical URL rules |
| [`references/find-previous-retro.md`](references/find-previous-retro.md) | Chronological ranking to pick the correct prior retro (not tree order) |
| [`references/section-carryover.md`](references/section-carryover.md) | Extract/inject Previous ← New Action Items (inline, no scripts) |

## Related skills

- `hs-create-postmortem-doc` — incident postmortems (HSDEV), not sprint retros
- `hs-validate-sprint` — sprint compliance audit (optional manual cross-check, not invoked by this skill)
