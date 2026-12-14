# Jira queries and the "worked / today" model

All Jira data is fetched over REST (`/rest/api/2`) against `https://jira2.workday.com` (override with `--jira-base-url`). The token comes from `MCP_JIRA_TOKEN` / `JIRA_TOKEN` / `JIRA_PAT`. Workday Jira is Server/Data Center, so identity is the **username** (`name`), not a Cloud `accountId`.

## Subject resolution

- No `--user` / `--email`: the searches use JQL `currentUser()`, and `GET /rest/api/2/myself` (needed for the display name and author matching) runs **concurrently** with them, so the identity lookup is off the critical path.
- `--user` / `--email`: `GET /rest/api/2/user/search?username=<q>` → first exact match on `name`/`emailAddress`, else the first result in a stable (name-sorted) order; the searches then filter by that quoted name.

Normalized subject (`inputs/identity.json`): `name`, `key`, `display_name`, `email`, `slack_user_id`, `team`.

## "Yesterday" — issues I worked on in the window

Two searches (`/rest/api/2/search`, `expand=changelog`, `fields=summary,status,issuetype,assignee,updated,labels,worklog`) are merged and de-duped by key. Each clause is wrapped in try/except so one unsupported clause never fails the run:

| Signal | JQL |
|---|---|
| Logged work | `worklogAuthor = "<name>" AND worklogDate >= "<start>" AND worklogDate <= "<end>"` |
| Status transitions | `status CHANGED BY "<name>" DURING ("<start>", "<snapshot>")` |

`<start>` = window start date, `<end>` = day before snapshot, `<snapshot>` = the snapshot date. `<name>` is `currentUser()` for the token owner (default) or the quoted resolved username for `--user` / `--email`.

Pure compute (`lib/jira_compute.py`) then keeps an issue **only if I logged time or moved its status in the window**:
- worklog entries authored by me (summed → `logged_hours`), OR
- my `status` changelog transitions (collapsed to a net `from -> to`).

Issues I only touched (a field edit with no logged time or status change), or that changed only by other people, are dropped as noise. Worklog hours outside the window are ignored; worklogs come from the `/search` response (up to ~20 per issue), so an issue with more may undercount — rare for a 1–3 day window. Author matching compares username/key/email (case-insensitive); display name is excluded so two people who share one are never conflated.

## "Today" — what I'll work on

Two searches (`fields=summary,status,issuetype,assignee,updated,labels`). The recent query is **only a fallback**: when the active sprint returns issues, only those are used; the recent query fills in only for teams that don't use sprints (so "today" reflects the sprint, not every recently-touched open ticket). De-duped by key:

| Source | JQL | `in_active_sprint` |
|---|---|---|
| Active sprint | `assignee = "<name>" AND sprint IN openSprints() AND statusCategory != Done` | `true` |
| Recent fallback | `assignee = "<name>" AND statusCategory != Done AND updated >= "<snapshot - 14d>"` | `false` |

Pure compute (`lib/jira_compute.py`):
- Drops anything in the **Done** status category.
- Adds **carryover**: worked-on issues that are not Done and not already present (tagged `is_carryover`).
- Sorts by `(status_rank, carryover-first, key)` where rank is In Progress → To Do → other.
- **Blockers** = today items whose status name contains `block`/`wait`/`hold`/`impedi`/`stuck` or that carry a blocker label.

## Status normalization

`status` is `{name, category}` where `category` is the Jira `statusCategory.key` (`new`, `indeterminate`, `done`, or `undefined`). Category — not the display name — drives Done detection and ordering, so custom workflow names still classify correctly.
