---
name: retro-document
description: >-
  Create a Sprint Retro document on Confluence for the Stream Team.
  Use when the user asks to create a retro doc, retro page, or sprint retrospective.
---

# Sprint Retro Document Creator

Creates a "Stream Team Retro" page on Confluence following the team's standard format.

## Required Inputs

Ask the user for:
1. **Retro date** -- the date of the retro meeting (e.g., "27/04/26")
2. **Sprint goals** -- list of goals with their owners (e.g., "Bump Celery Version - Or, Taleo cleanup - Chen")
3. **Previous retro doc** -- a link to the previous retro page (or explicit confirmation to use the latest one found) so the New Action Items can be copied into Previous Action Items.

## Previous Action Items

The "Previous Action Items" section must be populated from the **New Action Items** table of the most recent retro doc.

To find it:
1. Search Confluence for pages matching `title ~ "Stream Team Retro"` in space `HSINFRA`, sorted by most recent.
2. Present the found page title and URL to the user and ask: **"Is this the correct previous retro?"**
3. Only after confirmation, fetch that page and extract the **New Action Items** table values.
4. If the user provides a link directly, use that instead of searching.

## Page Creation

- **Space**: `HSINFRA`
- **Title**: `Stream Team Retro DD/MM/YY` (using the provided date)
- **Parent**: Same parent as the previous retro page (to keep all retros as siblings)
- **Format**: `markdown`
- Use `confluence_create_page` MCP tool to create the page.

## Page Template

Fill in `{GOALS_TABLE_ROWS}` and `{PREVIOUS_ACTION_ITEMS_ROWS}` from the inputs above. All other tables get exactly **one empty row**.

```markdown
## ⭐ Sprint Characteristics

## ⭐ Sprint Goals (5 minutes)

| **Goal** | **Owner** | **Status** | **Comment / Note** |
| --- | --- | --- | --- |
{GOALS_TABLE_ROWS}

## ⭐ Previous Action Items (5 minutes)

| **Action** | **Owner** | **Status** | **Comment / Note** | **Jira Ticket** |
| --- | --- | --- | --- | --- |
{PREVIOUS_ACTION_ITEMS_ROWS}

## ⭐ Burndown Chart (10 minutes) - need to revisit on Tuesday

**Note for AI:**

## ⭐ What did we learn this sprint? (25 minutes)

| **Stream Member** | **Went well / We should keep** | **Didn't go well / Could be improved** | **Notes / Ideas / Actions / Conclusions** |
| --- | --- | --- | --- |
| @Noam Elyashiv |  |  |  |
| @Or Hasson |  |  |  |
| @Ofir Reuven |  |  |  |

## ⭐ Notes From The Meeting

## ⭐ AI Updates (5 minutes)

## ⭐ New Action Items (5 minutes)

| **Action** | **Owner** | **Status** | **Comment / Note** | **Jira Ticket** |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |
```

### Goals table rows format

Each goal becomes a row with Status and Comment empty. Owner must be an @mention:

```
| <goal> | @<owner full name> | | |
```

### Previous Action Items rows format

Copy each row from the previous retro's "New Action Items" table as-is, preserving all columns (Action, Owner, Status, Comment, Jira Ticket). Owners should remain as @mentions.

### Empty sections

Leave one blank line between sections for visual separation. Every section heading should be prefixed with the ⭐ emoji.

## After Creation

Return the new page URL to the user.
