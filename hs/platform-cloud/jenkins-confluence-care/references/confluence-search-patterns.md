# Confluence search patterns for Jenkins jobs

Use these patterns in **Phase 1** when hunting pages that reference a deprecated Jenkins job.

## MCP setup

1. Call `GetMcpTools` for `user-confluence` → `search_confluence` before each invocation.
2. Default `detail_level: essential` for discovery; use `standard` when inspecting a short candidate list.
3. MCP may return proxy URLs (`http://127.0.0.1:3737/display/...`). Normalize to
   `https://confluence.workday.com/display/<SPACE>/<Title>` for user-facing output.

## Per-job search matrix

For each Jenkins job name (e.g. `shovel_messages`), run **both** text and CQL searches:

| # | Mode | Query / CQL | Purpose |
|---|------|-------------|---------|
| 1 | `text` | `<job_name>` | Title + body mention |
| 2 | `text` | `jenkins-ng.cplane.omcomcom.com/job/<job_name>` | New control-plane host |
| 3 | `text` | `jenkins-hs.prod.omcomcom.com/job/<job_name>` | Legacy HS host |
| 4 | `text` | `jenkins.prod.omcomcom.com` + job name | Oldest prod host |
| 5 | `cql` | `text ~ "<job_name>" AND type = page` | Structured body search |
| 6 | `cql` | `text ~ "jenkins-ng.cplane" AND text ~ "<job_name>"` | Host + job combo |

Optional when jobs live under a Jenkins view folder:

| # | Mode | Query |
|---|------|-------|
| 7 | `text` | `view/integration/job/<job_name>` |
| 8 | `cql` | `text ~ "view/integration/job/<job_name>"` |

## Classify each hit

| Class | Meaning | Update action |
|-------|---------|---------------|
| **exact** | Page contains the target canonical URL (correct host + path) | Usually skip; verify not stale |
| **legacy** | Page links to an old Jenkins host for this job | Candidate for URL swap |
| **conceptual** | Job name or "shovel" concept only; no Jenkins URL | Skip unless user opts in |
| **false_positive** | Unrelated match (e.g. "RabbitMQ Shovel" ≠ `shovel_messages` job) | Exclude |

## Common Integration pages

These often list Jenkins jobs in a table (legacy `jenkins-hs.prod` links are typical):

- [Integration Jenkins jobs](https://confluence.workday.com/display/HSCG/Integration+Jenkins+jobs) (HSCG)
- Runbooks mentioning queue recovery / shovel operations (HSTECHOPS, HSIG, HSDT)

## Output table (required)

Present results before any write:

| Page title | Space | URL | Match class | Job(s) | Notes |
|------------|-------|-----|-------------|--------|-------|

## Update cautions

- Preserve URL path style per job (e.g. `/job/shovel_messages/` vs `/view/integration/job/...`).
- Use `manage_page` `mode: replace` for targeted table rows when safe.
- If the page has `ac:inline-comment-marker` tags, follow **`hs-update-confluence`** instead of blind replace.
- Re-read the page after update; confirm unrelated rows were not changed.
