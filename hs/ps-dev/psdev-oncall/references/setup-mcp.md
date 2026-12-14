# Phase 0 — Slack MCP (required before questions)

Run **before** Phase 1 (`AskQuestion` setup). Do **not** ask format/channel/window questions until Slack MCP passes.

## What is required

| MCP server (Cursor) | Tool | Purpose |
|---------------------|------|---------|
| **`user-slack`** (registry id: `slack`) | **`slack_archive_search`** | Query archived Slack messages and channels |

A server listed in settings is **not** enough — confirm the tool is callable in **this** session.

## Verification steps

1. **Tool present** — In the session MCP tool list / descriptor folder, confirm **`user-slack`** exposes **`slack_archive_search`**. Read the tool schema before calling.
2. **Live probe** — Run a minimal archive search (do not skip):

```json
{
  "documentType": "channel",
  "query": { "query": { "term": { "id": "C091KJXRAQM" } }, "size": 1 }
}
```

Server: **`user-slack`**, tool: **`slack_archive_search`**.

3. **Pass** — Probe returns a valid Elasticsearch response (`hits` object, no auth/connection error).
4. **Fail** — Tool missing, MCP not enabled, probe errors, or timeout.

## On failure — stop immediately

Do **not** continue to setup questions or triage. Output **only**:

```markdown
**psdev-oncall cancelled** — Slack MCP is not available in this session.

This skill needs the **Slack** MCP (`slack_archive_search` on `user-slack`).

1. Open the **AI tools browser**: `cd ~/hiredscore/git/hs-ai-knowledge && make sync && make browse`
2. Enable **Slack**, set **`MCP_SLACK_API_KEY`** if prompted, and ensure the server is on in Cursor MCP settings.
3. Return here and run **`psdev-oncall`** again.
```

Same guidance as **`hs-investigate-alert`** setup ([`references/setup.md`](../../../org/hs-investigate-alert/references/setup.md)): AI Hub / `make browse`, not hand-editing `~/.cursor/mcp.json` for Slack credentials.

## On success

Proceed silently to **Phase 1** (setup questions). Do not print MCP status in the user report unless the user asked for diagnostics.
