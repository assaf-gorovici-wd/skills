---
name: initiative-spec-and-design
description: >-
  Create a Tech Spec or a Design document for a Stream initiative (per the Stream Initiative
  Lifecycle). Asks which document to create, brainstorms and plans the content with the user first,
  then creates the page under the Stream Team Space — a Tech Spec from the Tech Spec Template, a
  Design as a free-form doc — and links it back into that initiative's Initiative Tracker Quick Links.
  Use when the user wants to write/create a tech spec or a design for a Stream initiative.
---

# Initiative Spec & Design

Creates one of the two initiative documents — a **Tech Spec** (lifecycle step 3) or a **Design**
(step 7) — for a Stream initiative, and cross-links it in the initiative's tracker.

Always **brainstorm and plan the content with the user first**, then create the page. Never create
the doc blind.

## Golden rules (read first)

- **Plain text only.** The Confluence MCP converts Markdown → storage and cannot reliably emit
  Confluence macros. Write plain text/tables; never emit status lozenges, checkboxes, or other
  `<ac:...>` macros (they escape to raw tags or break the page). Diagrams/pretty macros are the
  user's job in the editor.
- **Brainstorm before writing.** Iterate the outline and section content with the user; only create
  the page once they're happy.
- **Link into the initiative's tracker, never the template.** After creating the doc, put its URL in
  that specific tracker's Quick Links.

## Constants

- **Space:** `HSINFRA`
- **Parent for all created pages — "Stream Team Space":** page id `4045898149`.
- **Tech Spec Template:** page id `3806576099`
  (`https://confluence.workday.com/display/HSINFRA/Tech+Spec+Template`). Tech specs are created from this.
- **Design:** no template — it is intentionally free-form (the author designs the structure).

## Required inputs

1. **Which document** — `tech-spec` or `design`. Ask if not stated.
2. **Initiative / project name** — for the page title and to find its tracker for linking.

## Tooling

- **Confluence MCP** — `get_page_content` (read the Tech Spec Template + the tracker),
  `search_confluence` (find the tracker), `manage_page` (`action: create` to make the doc,
  `action: update` `mode: replace` to add the link to the tracker). (Older skills call these
  `confluence_create_page` / `confluence_update_page`.)

## Step 1 — Check the tracker, then brainstorm & plan (before any write)

**First, locate the initiative's tracker** — `search_confluence` in `HSINFRA` for
`title ~ "<Initiative> - Initiative Tracker"`:
- **Design + no tracker:** **stop.** A design comes after the tracker in the lifecycle — tell the
  user to create the tracker first (`initiative-tracker-manager`), then re-run this skill.
- **Tech spec + no tracker:** fine to proceed — the tracker link will be deferred (Step 3). A tech
  spec may legitimately be written before the tracker exists.
- **Tracker exists:** note its page for linking in Step 3.

Then brainstorm and plan the content (before any page is created):

- **Tech spec:** `get_page_content` on the Tech Spec Template (id `3806576099`) to get its current
  section structure. Walk the user through each section, drafting content together. Keep the
  template's structure.
- **Design:** free-form. Propose an outline (a reasonable default: Summary & Scope, Key Decisions,
  How It Works, What We Validate / Scenarios, Open Questions — adapt to the initiative) and iterate
  with the user. Do not force a template.
- Converge on the full content with the user before creating the page.

## Step 2 — Create the page

- `manage_page` `action: create`, space `HSINFRA`, `parentPageId: 4045898149` (under "Stream Team Space").
- **Title:** `Tech Spec - <Initiative>` or `Design - <Initiative>`.
- Body = the agreed content, **plain Markdown only** (headings, bullets, tables). No macros.
- After creating, re-read the page and confirm no `<ac:...>` tags leaked and formatting is intact.

## Step 3 — Link it into the initiative's tracker

- **If a tracker exists** (found in Step 1): `get_page_content` (verbose) on it, set the matching
  **Quick Links** line to the new page — **Tech Spec:** for a tech spec, **Design Doc:** for a
  design (replace a `TBD` or an old link) — then write it back with `manage_page` `action: update`,
  `mode: replace`, reconstructing the **full** page (all sections) so nothing else changes. Plain
  text only.
- **Tech spec with no tracker yet:** the link is deferred. Tell the user, and offer to run
  `initiative-tracker-manager` now — **passing the new doc URL** so the tracker's Quick Links is
  pre-filled (not `TBD`). Do not create a tracker from this skill.
- (Design always has a tracker here — Step 1 stops otherwise.)

## After

Return the new doc URL and confirm the tracker's Quick Links now points to it.
