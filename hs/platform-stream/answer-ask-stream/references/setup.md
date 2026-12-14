# Setup — stop if any required step fails

## 1. Verify MCPs

| MCP server | Purpose | Required |
|------------|---------|----------|
| `slack` (archive) | Fetch the message and its thread by permalink | **Yes** — the `slack_archive_search` tool |
| `groundcover` | Read logs / traces referenced in the thread; **required** if Phase 2 classifies the thread as an integration incident (Phase 3b) | Optional for long-running-workflow questions; **required** on the `integration-investigate` path |
| `jira` | Fetch ticket summaries referenced in the thread. On Phase 3b, if the thread has a Jira key and `user-jira` is missing, skip ticket linkage (do not pass the key) rather than hard-stopping | Optional for long-running-workflow questions; conditionally required on the `integration-investigate` path when the thread has a Jira key |
| `circleci` | Inspect failing builds referenced in the thread | Optional |
| `cursor-ide-browser` | Open Argo/Groundcover/CircleCI URLs when no direct MCP is available | Optional (strongly recommended) |

Record which optional MCPs are **present** vs **missing** and surface that list in the final draft's "Open questions / info gaps" section if any piece of evidence was skipped because the MCP was unavailable.

**Hard stop** if `slack_archive_search` is not available — this skill's entire input contract is a Slack permalink, and we cannot fetch the thread without it.

## 2. Collect the Slack permalink from the user

Use `AskQuestion` (or ask directly if the permalink was already pasted) to get the permalink. **Do not** proceed with a bare question text, "latest message", or a channel name.

Accepted shapes (examples):

- `https://hiredscore.slack.com/archives/C09B2FBB3AA/p1776334532388099`
- `https://hiredscore.slack.com/archives/C09B2FBB3AA/p1776351258752559?thread_ts=1775023025.359469&cid=C09B2FBB3AA`
- `https://workday-dev.slack.com/archives/C08L3G54QBC/p1786896921910489` (same `/archives/<channel>/p<ts>` shape on the Workday Slack host)

## 3. Parse the permalink

From the URL:

- `channel_id` — the path segment after `/archives/` (e.g. `C09B2FBB3AA`).
- `ts` — the numeric tail of the last `pXXXXXXXXXXXXXXXXX` segment, with a decimal point inserted **10 characters from the left**.
  Example: `p1776334532388099` → `1776334532.388099`.
- If the URL has `?thread_ts=...`, treat the permalink as pointing at a reply inside a thread. You still fetch the thread root (that `thread_ts` value), not only the reply — the user almost always wants the whole question context.

## 4. Fetch the root message

Call `slack_archive_search` with:

```json
{
  "documentType": "message",
  "query": {
    "query": {"term": {"uid": "<channel_id>:<ts>"}},
    "size": 1
  }
}
```

If `hits.total.value == 0`:

- Retry once with `ts` swapped for the original `thread_ts` (in case the permalink pointed at a reply and the archive indexed only the root).
- If still zero hits, **stop** and tell the user: "The message isn't in the Slack archive yet (archive has some lag). Please retry in a minute, or paste the message text and any linked URLs directly and I will continue from there." Offer `AskQuestion` options: retry / paste text / abort.

If hits, record the `thread_ts` from the returned document (falls back to `ts` when the message has no replies).

## 5. Fetch the full thread

If the root message has `reply_count > 0` (or is itself a reply), pull the whole thread — the question is usually refined in replies and often contains the evidence links:

```json
{
  "documentType": "message",
  "query": {
    "query": {"term": {"thread_ts": "<thread_ts>"}},
    "sort": [{"ts": {"order": "asc"}}],
    "size": 50
  }
}
```

Collect the `text` and `blocks` of every message for evidence extraction in Phase 3. Preserve the order.

## 6. Resolve the author's identity (optional but helpful)

If the user asks "who is asking?" or the draft benefits from naming the asker, look up the `user` id against `documentType: "user"` with `query.term.id.keyword = "<user_id>"` and pull `real_name` / `profile.title`. Skip this step otherwise — it is not required for correctness.
