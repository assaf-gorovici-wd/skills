# Extracting an Incident Thread from Slack

The Slack MCP exposes a single tool: **`slack_archive_search`** (Elasticsearch Query DSL over archived Slack). There is no native "get thread" call — you build it via ES queries.

## 1. Parse the Slack URL

A Slack permalink looks like:

```
https://workdayworld.slack.com/archives/C0ABCDEF12/p1714234567890123
```

- **Channel ID:** segment after `/archives/` (e.g. `C0ABCDEF12`).
- **Message `ts`:** segment after `/p`, with a `.` inserted before the last 6 digits → `1714234567.890123`.
- **Thread links** include `?thread_ts=1714234567.890123&cid=...` — that `thread_ts` is the **parent** message ts.

If the user pasted the thread text instead of a URL, skip steps 2–3 and parse the pasted block (see §4).

## 2. Resolve the parent message

```json
{
  "documentType": "message",
  "query": {
    "size": 1,
    "query": {
      "bool": {
        "filter": [
          { "term": { "channel": "<CHANNEL_ID>" } },
          { "term": { "ts": "<PARENT_TS>" } }
        ]
      }
    },
    "_source": ["ts", "user", "text", "channel", "thread_ts", "blocks"]
  }
}
```

Use the URL `ts` as `<PARENT_TS>`. If the URL was a reply, set `<PARENT_TS>` to the `thread_ts` query param (or the `thread_ts` field returned by the message lookup above).

## 3. Fetch all thread replies

```json
{
  "documentType": "message",
  "query": {
    "size": 500,
    "sort": [{ "ts": { "order": "asc" } }],
    "query": {
      "bool": {
        "filter": [
          { "term": { "channel": "<CHANNEL_ID>" } },
          { "term": { "thread_ts": "<PARENT_TS>" } }
        ]
      }
    },
    "_source": ["ts", "user", "text", "thread_ts", "parent_user_id", "edited"]
  }
}
```

The parent message itself has `ts == thread_ts`; replies have a later `ts`. ES returns both when filtered on `thread_ts`. If you only get replies, prepend the parent fetched in step 2.

## 4. Resolve user IDs to names (optional but recommended)

For each unique `user` in the messages:

```json
{
  "documentType": "user",
  "query": {
    "size": 50,
    "query": {
      "bool": {
        "filter": [
          { "terms": { "id": ["U01...", "U02...", "U03..."] } }
        ]
      }
    },
    "_source": ["id", "real_name", "profile.display_name", "profile.email", "is_bot"]
  }
}
```

Build a `{user_id: display_name}` map. Skip bots from human-actor counts but keep their messages for the timeline (alerts are usually bots).

## 5. Pasted-thread fallback

If the user pasted the thread, treat each "Name HH:MM" / "Name [date at time]" block as a message. Normalise into the same shape:

```
[
  { "ts_human": "6:25 PM", "user": "Alertmanager", "text": "DataHighMemoryUsage fired..." },
  { "ts_human": "6:39 PM", "user": "Daniel S.",    "text": "Looking — memory at 2.9G/3G" },
  ...
]
```

Then proceed to the extraction pass in `template-mapping.md`.

## 6. Normalise timestamps

- Convert epoch `ts` (e.g. `1714234567.890123`) to incident-local time. Default to the timezone the user specified; if none, use UTC and label it.
- Build a sorted `events` list: `[{time_local, time_utc, actor, text, is_bot}, ...]`.
- The Timeline column in the template uses **short local time** (e.g. `6:25 PM`). The bracketed timezone only appears in the page footer if non-obvious.

## 6b. Cross-reference the Jira ticket

When SKILL.md Phase 1 also ran `getTicketDetails` on the incident ticket, merge those events into the same chronological stream **before** Phase 2 runs:

| Jira event | Treat as | Notes |
|------------|----------|-------|
| `created` | candidate **T0** (only if earlier than first Slack signal) | Ticket may be opened proactively before any alert fires. |
| Status transition `Open → Investigating` | candidate **Tack** | Usually the cleanest signal that someone owns the response. |
| Comment containing "root cause" / "RCA" / "found it" | candidate **Trc** | Cite the comment id. |
| Status transition `→ In Progress` after a mitigation message | candidate **Tmitig** | Confirm by matching the comment text to a Slack action. |
| Status transition `→ Resolved` / `→ Done` | candidate **Tres** | Prefer earlier of (Jira resolved, Slack "resolved" message). |

Conflicts: if Slack and Jira disagree by more than 15 minutes on the same milestone, flag both in `findings.gaps` for Phase 2.5 `AskQuestion`.

## 7. What to keep, what to drop

| Keep | Drop |
|------|------|
| Alert fires, state changes, decisions, commands run, results, resolution declaration | Emoji-only reactions, "thanks", channel join/leave |
| Links to dashboards, runbooks, Jira tickets | Bot heartbeats unrelated to the incident |
| Quoted error snippets (1–3 lines) | Long stack traces — link instead |

Persist the cleaned thread to `/tmp/postmortem_thread.json` so the extraction pass and later steps can re-read it without re-querying.
