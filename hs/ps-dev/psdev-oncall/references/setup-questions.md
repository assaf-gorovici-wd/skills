# Setup questions

Ask in **one** `AskQuestion` titled **`psdev-oncall`**.

## Q1 — Report format (single)

| id | label |
|----|--------|
| `checkpoint` | Checkpoint — verdict, open, watch, channel summary **(recommended for quick triage)** |
| `full` | Full picture — + resolved details, durations, flapping, handoff |

## Q2 — Channels (multi)

| id | label |
|----|--------|
| `ps_dev_errors` | `#ps_dev_errors` — warnings (OOM, success rate, infra) |
| `ps_dev_critical` | `#ps_dev_critical` — critical alerts |
| `not_live_clients_errors` | `#not_live_clients_errors` — non-live client errors |

**Prompt suffix:** `(recommended: select all three)`

## Q3 — Time window (single)

| id | ES range | label |
|----|----------|--------|
| `30m` | `now-30m` | Last 30 minutes |
| `1h` | `now-1h` | Last 1 hour **(recommended)** |
| `2h` | `now-2h` | Last 2 hours |
| `4h` | `now-4h` | Last 4 hours |
| `8h` | `now-8h` | Last 8 hours |
| `12h` | `now-12h` | Last 12 hours **(can be noisy — handoff/audit only)** |

## Q4 — Compact summary? (single)

**Show when:** Q1 = `full` **OR** Q3 is ≥ 8 hours (e.g., `8h`, `12h`, or a custom user value ≥ 8h).

Separate `AskQuestion` titled **`psdev-oncall`**.

| id | label |
|----|--------|
| `yes` | Yes — cap resolved detail (top items + "+X more") |
| `no` | No — show full detail for the whole window |

If Q4 = `yes` in Full picture, cap resolved rows (e.g. top 5 per channel + count of remainder).

## Q5 — Fetch cap per channel (single)

**Show when:** Q3 is ≥ 8 hours.

Separate `AskQuestion` titled **`psdev-oncall`**.

**Prompt:**

> Max Slack messages to fetch per channel (archive pagination stops at this limit)?

| id | cap | label |
|----|-----|--------|
| `cap_1k` | 1000 | 1,000 messages per channel **(recommended)** |
| `cap_2k` | 2000 | 2,000 messages per channel |
| `cap_5k` | 5000 | 5,000 messages per channel |
| `cap_10k` | 10000 | 10,000 messages per channel |

**When Q5 is not shown** (Q3 < 8 hours): use **1000** per channel automatically — do not ask.

See [fetch-queries.md](fetch-queries.md) for pagination.
