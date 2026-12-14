# Fetch queries — archive pagination

Read this in **Phase 2** before any `slack_archive_search` for alert channels. Do **not** invent query shapes.

**Server:** `user-slack` · **Tool:** `slack_archive_search` · **documentType:** `message`

## Fetch cap per channel

| Source | Cap (messages) |
|--------|----------------|
| **Default** — Q3 < 8 hours | **1000** |
| **Q5** — Q3 ≥ 8 hours | User choice: **1K / 2K / 5K / 10K** |

Map Q5 ids: `cap_1k` → 1000, `cap_2k` → 2000, `cap_5k` → 5000, `cap_10k` → 10000.

Apply the **same cap to each selected alert channel** in Q2. OnCall roster fetch is **excluded** (always `size: 1`, no cap).

## Per-channel pagination (mandatory)

For each selected channel id from [channels.md](channels.md):

1. Set `range` from Q3 (`now-30m` … `now-12h` per [setup-questions.md](setup-questions.md)).
2. Paginate until **no more hits in range** OR **`fetched_count >= cap`**.
3. Record **`fetched_count`** and whether **`cap_hit`** (`fetched_count >= cap` after the loop).

**Page size:** 500 per request (last page may be smaller).

**Sort:** `ts` **desc** (newest first). When the cap stops the loop, triage uses the **newest N messages** in the window.

**Pagination:** use `search_after` from the last hit on each page (preferred). Do not rely on a single `size` without paging.

### Query template (page 1)

Replace `{CHANNEL_ID}` and `{RANGE}` (`now-1h`, etc.):

```json
{
  "documentType": "message",
  "query": {
    "query": {
      "bool": {
        "must": [
          { "term": { "channel": "{CHANNEL_ID}" } },
          { "range": { "@timestamp": { "gte": "{RANGE}" } } }
        ]
      }
    },
    "sort": [{ "ts": "desc" }],
    "size": 500,
    "_source": ["ts", "channel", "text", "user", "attachments", "thread_ts"]
  }
}
```

### Page 2+

Repeat the same body; add `"search_after": [<ts from last hit>]` (and include the same `sort`). If `search_after` fails in this archive, retry with `"from": <fetched_so_far>` for that channel only.

### Loop stop

| Condition                      | Meaning |
|--------------------------------|---------|
| Page returns **0** hits        | All messages in range fetched |
| Page returns **&lt; 500** hits | Last page — all in range fetched |
| **`fetched_count >= cap`**     | **cap_hit** — may be more messages in range beyond the cap |

**If only 1000 messages exist and cap is 5000:** loop ends after ~5 pages when hits exhaust → **`fetched_count = 1000`**, **`cap_hit = false`**.

**If 8000 messages exist and cap is 5000:** stop at 5000 → **`fetched_count = 5000`**, **`cap_hit = true`**.

## OnCall roster (no cap)

Separate one-off query per [channels.md](channels.md) — `#psdev_support` `C08CJH4S9JS`, `size: 1`, `sort ts desc`, no time range required (or `now-7d` if needed).

## Cap hit (Handoff only — do not show fetch counts)

Track **`fetched_count`** and **`cap_hit`** internally per channel. **Do not** add a Fetched column or message counts to the Channels table.

If any channel **`cap_hit`**, add one sentence in **Handoff**: which channels hit the cap and that open/resolved counts may be incomplete — suggest a shorter window or a higher Q5 cap on the next run.

## Archive notes

- **Lag:** newest messages may appear in Slack before the archive.
- **Public channels only** — see [setup-mcp.md](setup-mcp.md).
