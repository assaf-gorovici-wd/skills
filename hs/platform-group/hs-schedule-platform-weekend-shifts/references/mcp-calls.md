# PagerDuty MCP calls

Server: **`user-pagerduty`**. Call `GetMcpTools` before invoking tools.

## Capabilities

| Capability | Tool | Notes |
|---|---|---|
| Find schedules | `list_schedules` | |
| Read schedule structure | `get_schedule` | |
| Read on-call assignments | `list_oncalls` | Primary read path |
| Resolve user names | `list_users` | |
| Write weekend assignments | `create_schedule_override` | One per schedule per weekend |
| Modify base rotation | `update_schedule` | **Do not use** |

## list_oncalls

```json
{
  "query_model": {
    "schedule_ids": ["P6169H0", "P4WWRVB"],
    "since": "2026-08-01T06:00:00Z",
    "until": "2026-09-30T06:00:00Z",
    "earliest": false,
    "limit": 100
  }
}
```

Filter results to `escalation_level: 1` and weekend windows (48h blocks starting Friday 09:00 IL).

**Lookback + target:** PagerDuty limits query range (~90 days). For **last 12 weeks** lookback plus a forward range, run **two** `list_oncalls` calls (e.g. May→Aug, then Aug→Sep) and merge results.

**Avoid truncation:** With `earliest: false`, both schedules return every layer entry in the window — easily exceeding 100 entries. Prefer **split time-window calls** first; use `limit: 100` (PagerDuty max). If the response `total` exceeds `limit`, paginate with `offset` in steps of 100 until all entries are collected.

## create_schedule_override

One override per schedule, same person on both. Repeat for `P4WWRVB`.

```json
{
  "schedule_id": "P6169H0",
  "override_request": {
    "overrides": [{
      "start": "2026-08-21T09:00:00+03:00",
      "end":   "2026-08-23T09:00:00+03:00",
      "user_id": "P8Q6WY8"
    }]
  }
}
```

Expect HTTP 201. Verify with `list_oncalls` after both overrides are created.

**Rebalance:** Creating a new override for the same window supersedes the prior assignee (verified in test run — Aug 21–23 mismatch fix). Use for 🔄 load-balancing swaps on already-synced weekends.

**Wrong override:** MCP has no `delete_schedule_override`. To undo a mistake, remove the override manually in PagerDuty UI: **Schedules → select schedule → Overrides → delete** the errant entry, then re-run the skill if needed.

## Assignment rules

- **Overrides only** — never change base rotation layers via `update_schedule`
- **Same user** on Applicative (`P6169H0`) and Data (`P4WWRVB`) for each weekend
- **Pool only** — user IDs from [pool.md](pool.md)
- **No delete via MCP** — use PagerDuty UI to remove overrides if correction is needed
