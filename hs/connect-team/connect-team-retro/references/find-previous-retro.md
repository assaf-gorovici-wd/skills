# Find the previous retro page (chronological)

The Sprint Retro folder in Confluence lists pages **sorted by the day digits in the title** (01, 03, 04, … 25, 26), **not** by real calendar order. A page titled `15/02/2026` can appear **below** `25/05/2026` in the tree even though February is months earlier than May.

**Never** pick the previous retro from:

- Confluence sidebar / page-tree order
- First row returned by CQL
- A page ID remembered from an earlier chat turn

**Always** collect all candidates, parse each title as a **calendar date**, and rank in memory.

## Title pattern

```
Connect Team - Retro DD/MM/YYYY
```

- `DD` = day of month (01–31)
- `MM` = month (01–12)
- `YYYY` = four-digit year
- Parse as **day/month/year** (European), e.g. `25/05/2026` → 25 May 2026.

Skip any title that does not match exactly (including `Template Connect Team - Retro DD/MM/YYYY`).

## Step 1 — Collect every retro page

Use **one** CQL query (verified against HSCG Sprint Retro). Paginate until exhausted (`action_data.start` = `nextStart` from the prior response):

```
space = HSCG AND parent = 3884810738 AND type = page
```

Do **not** use other queries — they return empty or irrelevant results in this space:

| Do not use | Why |
|------------|-----|
| `ancestor = 3884810738` | Returns 0 pages (broken for this folder) |
| `title ~ "Connect Team - Retro"` without `parent` | Returns unrelated pages (Connect Team, meeting guides, etc.) |

Expect **~25–30** child pages. Filter in memory: keep only titles matching `Connect Team - Retro DD/MM/YYYY`; exclude the template (`pageId 3884450395`).

## Step 2 — Build a candidate table

For each page:

1. Exclude `pageId = 3884450395` (template).
2. Exclude title equal to the **new** retro title being created.
3. Parse date from title; skip if parse fails.
4. Record: `title`, `pageId`, `parsed_date` (ISO `YYYY-MM-DD`), `lastModified`.

## Step 3 — Rank by calendar date

Let `new_date` = parsed date from the new retro title.

```
previous = max(parsed_date) among candidates where parsed_date < new_date
```

- If **no** candidate is strictly before `new_date` (empty candidate list, or every retro is on/after `new_date`), treat as **no previous retro**: set `previous_action_items = ""`, note in chat, and skip to Step 5 (no carry-over).
- **Tie** on `parsed_date`: pick higher `lastModified`.

## Step 4 — Show proof before carry-over

Before creating the new page, print a short table in chat:

| Title | Parsed date | pageId |
|-------|-------------|--------|
| *(top 3 by parsed_date, descending)* | | |

Then state explicitly:

```text
Selected previous retro: Connect Team - Retro <DD/MM/YYYY>
URL: https://confluence.workday.com/pages/viewpage.action?pageId=<id>
Reason: latest calendar date before <new_date>
```

If the user challenges the pick, re-run Step 1 — do not defend a stale choice.

## Worked example

**New page:** `Connect Team - Retro 10/06/2026` → `2026-06-10`

| Title | Parsed date | Before 10 Jun? |
|-------|-------------|----------------|
| Connect Team - Retro 25/05/2026 | 2026-05-25 | yes ← **winner** |
| Connect Team - Retro 11/05/2026 | 2026-05-11 | yes |
| Connect Team - Retro 26/04/2026 | 2026-04-26 | yes |
| Connect Team - Retro 15/02/2026 | 2026-02-15 | yes (but older) |
| Connect Team - Retro 01/02/2026 | 2026-02-01 | yes (but older) |

**Wrong pick:** `15/02/2026` — valid retro, but not the latest before June.

**Correct pick:** `25/05/2026`.

## Step 5 — Extract New Action Items

Only after the correct page is selected:

`get_page_content(pageId=<selected>, detail_level=verbose)` → extract **New Action Items** section. See [section-carryover.md](section-carryover.md).
