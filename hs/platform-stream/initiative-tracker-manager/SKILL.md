---
name: initiative-tracker-manager
description: >-
  Create and maintain a Stream initiative's Confluence Initiative Tracker (per the Stream Initiative
  Lifecycle). On first run it creates the tracker from the Initiative Tracker Template and fills the
  Initiative Details, Quick Links and Project Content (milestones/KPIs). On later runs it syncs the
  tracker's Tasks List from the initiative's Jira epic — adds new tickets and refreshes statuses.
  Use when the user wants to start tracking a Stream initiative, or update/sync an existing
  initiative tracker's tickets and statuses.
---

# Initiative Tracker Manager

Owns a single Stream initiative's **Initiative Tracker** Confluence page end to end: creates it from
the template on first run, then keeps its **Tasks List** in sync with the initiative's Jira epic.

This skill is **create-or-update**: it detects whether the tracker already exists and does the right
thing. It only ever writes **one** page — the initiative's own tracker. It never edits the template.

## Golden rules (read first)

- **Plain text only.** The Confluence MCP converts Markdown → storage and **cannot reliably emit
  Confluence macros**. Never write status "lozenges", task-list checkboxes, or other `<ac:...>`
  macros — they escape to raw tags or break the page. Statuses go in as the plain words
  `Done` / `In-Progress` / `To-Do`. Colored pills and checkboxes are the user's job in the editor.
- **Confirm before writing.** Show the user the diff (new rows, status changes) and get a yes before
  updating the page.
- **Never touch the template.** Only write the initiative's tracker page.
- **Read the live template.** Fetch the Initiative Tracker Template each run rather than hardcoding
  its body, so structure changes are picked up automatically.

## Constants

- **Space:** `HSINFRA`
- **Parent for all created pages — "Stream Team Space":** page id `4045898149`
  (`https://confluence.workday.com/display/HSINFRA/Stream+Team+Space`). Every initiative page
  (tracker, tech spec, design) lives under this page.
- **Initiative Tracker Template:** page id `4451461326`
  (`https://confluence.workday.com/display/HSINFRA/Initiative+Tracker+Template`)
- **Stream Initiative Lifecycle:** page id `4451753941` (the 12 lifecycle steps)

## Required inputs

- **Initiative / project name** — always required; used for the tracker title
  (`<Initiative> - Initiative Tracker`) and to find the page.
- **Jira epic URL** — required **only on the create path** (first run). Ask for the **full epic URL**
  and **validate** it (must be a Jira epic URL, e.g. `https://jira2.workday.com/browse/HSDEV-12345`);
  store it in Quick Links → Jira Epic. On the update path, do **not** ask — derive it from the
  existing tracker's **Quick Links → Jira Epic** (see Step 3).
- On the create path only, also ask for **Champion**, **Slack channel** link, and any existing
  **Tech Spec / Design** links (else leave `TBD`).

## Tooling

- **Confluence MCP** — `search_confluence` / `get_page_content` to find & read, `manage_page`
  (`action: create` / `action: update`, `mode: replace`) to write. (Older skills call these
  `confluence_create_page` / `confluence_update_page` — use whichever your runtime exposes.)
- **Jira MCP** — `searchJiraTickets` with JQL `"Epic Link" = <EPIC> ORDER BY created ASC` (or
  `summarizeJiraEpic`) to list child tickets with `key`, `summary`, `status`, `priority`.

## Step 1 — Locate the tracker (decide create vs update)

1. Search Confluence in `HSINFRA` for `title ~ "<Initiative> - Initiative Tracker"`.
2. If a match is found, present its title + URL and confirm it's the right one → **update path** (Step 3).
3. If none is found, confirm with the user, then → **create path** (Step 2).

## Step 2 — Create path (first run)

1. `get_page_content` on the template (id `4451461326`) to read its current structure.
2. Create the initiative's tracker (`manage_page` `action: create`, space `HSINFRA`,
   `parentPageId: 4045898149` — under "Stream Team Space") titled
   `<Initiative> - Initiative Tracker`, replicating the template's sections:
   - **Initiative Details** — Champion, Status (`Active`).
   - **Quick Links** — Tech Spec, Design Doc, Slack Channel, Jira Epic (fill known links; else `TBD`).
   - **Project Content** — Milestones and KPIs (Before State / Goals / After State) as placeholders
     for the user to fill, or filled if the user provides them.
   - **Lifecycle Progress** — leave the template's checkbox section **as-is from the template**; do
     not regenerate it (checkboxes are editor-managed). If the template's checkboxes don't survive
     the copy, fall back to a plain `Step | Status` table and tell the user to restore checkboxes in
     the editor if they want them.
   - **Tasks List** — an empty table with header `| Link to Jira | Description | Priority | Status |`.
3. Then run Step 3 to populate the Tasks List from the epic.

## Step 3 — Update path (sync the Tasks List from the epic)

1. Read the **Jira Epic value from the tracker's Quick Links** and **extract the epic key**
   (`HSDEV-<n>`) from it — it is stored as a URL/link, so pull the key out of the URL. Guard first:
   - If the value is missing, `TBD`, or not a valid Jira epic URL/key: **search Jira for the
     initiative's epic by name**, confirm the match with the user; if none is found, **ask the user
     for the epic URL**. Never proceed with an empty/invalid epic (do not silently no-op).
   Then read the epic's child tickets from Jira (JQL above, using the extracted key). For each:
   `key`, `summary`, `priority.name`, `status` (map via Step 4).
2. `get_page_content` (verbose) on the tracker; parse the existing Tasks List rows (by ticket key).
3. Build the diff:
   - **New tickets** in the epic but not the table → new rows (Description = a concise phrasing of
     the summary; keep it short. Priority = the Jira priority. Status = mapped).
   - **Status/priority changes** for existing rows → update in place.
   - Preserve the existing **row order** and any hand-curated descriptions unless they're clearly stale.
   - Closed/duplicate tickets: flag to the user; drop only with confirmation.
4. Show the user the diff (added rows + changed statuses) and confirm.
5. Write the whole page back with `manage_page` `action: update`, `mode: replace` — plain-text
   statuses only. Preserve every other section unchanged.

## Step 4 — Status mapping (Jira → tracker)

Map by Jira `statusCategory` (robust to workflow renames):

| Jira status category | Example statuses | Tracker status |
|---|---|---|
| `done` | Resolved, Closed, Done | `Done` |
| `indeterminate` | In Progress, In Review | `In-Progress` |
| `new` | Open, To Do | `To-Do` |

Priority is passed through as-is (`Major` / `Minor` / `Trivial` / …).

## Writing safely

- `manage_page` `mode: replace` overwrites the whole page — always reconstruct the **full** page
  content (all sections), not just the Tasks List, so nothing is lost.
- After writing, re-read the page and confirm the Tasks List rows/statuses are correct and no
  `<ac:...>` tags leaked into the output.

## After

Return the tracker URL and a short summary (rows added, statuses changed, current tally of
Done / In-Progress / To-Do).
