# Caching critical Slack for the daily brief

Slack is **optional**. The orchestrator never calls Slack itself — the agent runs `slack_archive_search` (Elasticsearch Query DSL over archived Slack) and caches the results to the run's `inputs/` directory **before** running `daily.py`. If anything fails, skip Slack; the brief still runs Jira-only.

`slack_archive_search` is deprecating (≈2026-08-01) and may error — treat every Slack step as best-effort.

## 0. Window → epoch range

The daily window is dates (`start_date` inclusive … `snapshot_date` exclusive). Convert to epoch seconds at UTC midnight:
- `START_EPOCH` = midnight UTC of `start_date`.
- `END_EPOCH` = midnight UTC of `snapshot_date`.

Slack `ts` is an epoch-seconds string (e.g. `1719640000.000100`), so a `range` on `ts` with `gte: "<START_EPOCH>"` / `lt: "<END_EPOCH>"` selects the window.

## 1. Resolve your Slack user id (once)

```json
{
  "documentType": "user",
  "query": {
    "size": 1,
    "query": { "bool": { "filter": [
      { "term": { "profile.email": "or.hasson@workday.com" } }
    ] } },
    "_source": ["id", "real_name", "profile.display_name", "profile.email"]
  }
}
```

Write `inputs/slack_identity.json` = `{"user_id": "<id>"}`. This powers "mentions you" scoring; without it, mentions simply do not add score.

## 2. Messages you authored in the window

```json
{
  "documentType": "message",
  "query": {
    "size": 200,
    "sort": [{ "ts": { "order": "desc" } }],
    "query": { "bool": { "filter": [
      { "term": { "user": "<U_ME>" } },
      { "range": { "ts": { "gte": "<START_EPOCH>", "lt": "<END_EPOCH>" } } }
    ] } },
    "_source": ["ts","user","user_name","text","channel","channel_name","thread_ts","reply_count","permalink"]
  }
}
```

## 3. Mentions of you in the window

```json
{
  "documentType": "message",
  "query": {
    "size": 200,
    "sort": [{ "ts": { "order": "desc" } }],
    "query": { "bool": { "filter": [
      { "match_phrase": { "text": "<@U_ME>" } },
      { "range": { "ts": { "gte": "<START_EPOCH>", "lt": "<END_EPOCH>" } } }
    ] } },
    "_source": ["ts","user","user_name","text","channel","channel_name","thread_ts","reply_count","permalink"]
  }
}
```

Threads you replied in are approximated by queries 2–3; to expand a specific thread, filter `thread_ts` to the parent `ts` (same pattern as the postmortem skill).

## 4. Save the cache

- Combine the hits from queries 2 and 3 and write them to `inputs/slack_messages.json`. Accepted shapes (the ingester coerces all three):
  - raw ES response `{"hits":{"hits":[{"_source":{…}}]}}`,
  - a list of `_source` objects,
  - a list of already-normalized messages.
- Duplicates (same `channel` + `ts`) are de-duped automatically.
- Optionally resolve channel id→name (`documentType=channel`, `terms` on `id`) and save `inputs/slack_channels.json` (a list of `{"id","name"}`) so channel names render when `channel_name` is absent on a message.

## 5. Fields the ingester reads

`lib/slack_compute.py` normalizes each message to: `ts`, `channel_id` (from `channel`/`channel_id`), `channel_name` (message field or channel map), `sender` (from `user_name`/`user`), `text`, `reply_count`, `permalink`. Unknown fields are ignored. Messages without a `ts` are dropped. Output is sorted by `(ts, channel_id)` for stable, deterministic ranking downstream.
