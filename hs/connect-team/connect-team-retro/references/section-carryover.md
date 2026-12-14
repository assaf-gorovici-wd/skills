# Section carryover — New Action Items → Previous Action Items

When creating a new retro page, copy the **New Action Items** block from the most recent prior retro into **Previous Action Items** on the new page. Do this inline from Confluence MCP results — no helper scripts.

## Finding the previous retro

Follow **[find-previous-retro.md](find-previous-retro.md)** end-to-end. Summary:

1. List children: `space = HSCG AND parent = 3884810738 AND type = page` (paginate) — never trust sidebar sort order.
2. Parse each title as **DD/MM/YYYY** calendar date; rank in memory.
3. Pick `max(date)` where `date < new_retro_date` (tie-break: `lastModified`).
4. Show a proof table + selected page URL **before** carry-over.

Example: for new retro `10/06/2026`, the previous doc is **`25/05/2026`**, not `15/02/2026`.

## Extracting New Action Items

From `get_page_content(..., detail_level=verbose)` on the prior page:

- **Start** at heading `New Action Items` (`## New Action Items` in markdown, or `<h2>New Action Items</h2>` in storage).
- **End** at the next same-level heading (`Estimations Retro`, etc.).
- **Include** task-list lines (`complete` / `incomplete`), Jira macros, and free text in that range.
- **Exclude** the `New Action Items` heading itself — the target section already has **Previous Action Items** + its status macro.

Example excerpt to copy (from markdown view):

```text
26
incomplete
 move all backlog tickets to backlog...
27
incomplete
 clean open tickets...
```

## Injecting into the new page

Target structure:

```text
## Previous Action Items
[status macro: 10 minutes]
<injected content from prior New Action Items>
```

Steps:

1. Fetch template body (`pageId=3884450395`, verbose).
2. Locate **Previous Action Items** — keep the heading and status macro.
3. Replace placeholder/empty content after the status macro with the extracted block.
4. Preserve task status (`complete` / `incomplete`) from the prior retro.

When using [`assets/retro-template.xhtml`](../assets/retro-template.xhtml) as fallback, replace `{{PREVIOUS_ACTION_ITEMS}}` with the extracted storage-format content.

## Empty carry-over

Leave the section empty (only the status macro) when:

- No prior retro exists
- Prior retro has no **New Action Items** section
- The section is empty

Note in chat which case applied.
