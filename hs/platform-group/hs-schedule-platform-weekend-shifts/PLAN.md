# PagerDuty Platform Weekend Shifts — Skill Plan

> Status: **Skill written.** Test run complete (Aug 21–23 → Or).

## Purpose

Assign weekend on-call shifts for **Platform Applicative** and **Platform Data** PagerDuty schedules. The same person covers both schedules for each weekend. Output includes a Slack-ready summary.

## Confirmed decisions

| Decision | Answer |
|---|---|
| **Noam E** | Noam Elyashiv (`P7TR0AA`) |
| **Noam B** ("Noma B") | Noam Ben Yechiel (`P2M0TQC`) |
| **Rotation default** | Continue from history |
| **Existing assignments** | Check both schedules; skip if already synced (same person on both) |
| **Mismatch handling** | Build a load-balanced plan (12-week lookback + target range); required fixes + optional 🔄 rebalance swaps |
| **Synced weekends** | Skip ✅ only when fair; propose 🔄 rebalance override when someone is over/under-loaded (e.g. Or ×3 → Maayan ×0) |
| **Consecutive weekends** | Same person must not cover two weekends in a row |
| **Lookback** | **Last 12 weeks** before target range when counting load |
| **Write gate** | Never apply without explicit per-weekend approval |
| **Storage** | `hs-ai-knowledge` → `skills/platform-group/hs-schedule-platform-weekend-shifts/` |
| **Shared skill** | `SKILL.md` + `references/` in repo |
| **Agent / model** | Parent agent inline (session default model); no subagents; `disable-model-invocation: true` |

---

## Schedules

| Schedule | ID | Timezone | URL |
|---|---|---|---|
| Platform Applicative | `P6169H0` | `Asia/Jerusalem` | https://hiredscore.pagerduty.com/schedules/P6169H0 |
| Platform Data | `P4WWRVB` | `Asia/Jerusalem` | https://hiredscore.pagerduty.com/schedules/P4WWRVB |

### Weekend window

- **Start:** Friday 09:00 (Israel time)
- **End:** Sunday 09:00 (Israel time)
- **Duration:** 48 hours (`duration_seconds: 172800`)

Both schedules have a **Weekends** layer with `start_day_of_week: 5` (Friday), `start_time_of_day: "09:00:00"`. Weekday coverage comes from separate layers (`Layer 1`) and must not be modified.

### Timezone notes

- Always use `Asia/Jerusalem` in ISO 8601 with correct offset
- IDT (summer, ~Mar–Oct): `+03:00` → 06:00 UTC
- IST (winter): `+02:00` → 07:00 UTC

---

## On-call pool (fixed rotation order)

| # | Display | PagerDuty name | User ID |
|---|---|---|---|
| 1 | Leon | Leon Lantsman | `PD39MUA` |
| 2 | Shai | Shai Katzir | `P3NSO24` |
| 3 | Noam E | Noam Elyashiv | `P7TR0AA` |
| 4 | Lena | Lena Carny | `PSOJB0X` |
| 5 | Heelee | Heelee Amitai | `PQJIQHJ` |
| 6 | Tom | Tom Sender | `PNC9ZXC` |
| 7 | Or | Or Hasson | `P8Q6WY8` |
| 8 | Noam B | Noam Ben Yechiel | `P2M0TQC` |
| 9 | Liran | liran cohen | `PSAJO8F` |
| 10 | Ofir | ofir.reuven@workday.com | `PWS2ERE` |
| 11 | Maayan | Maayan Cohen | `PZ5VCVC` |

### Rotation logic

Load-balanced planning — see [SKILL.md](SKILL.md) **Load planning** and **Hard rules**. Summary:

1. Query `list_oncalls` for both schedules — **last 12 weeks** lookback plus target range ([mcp-calls.md](references/mcp-calls.md))
2. Count **synced** weekends per pool member (same person on Applicative + Data)
3. Draft target range: no back-to-back weekends, fair load, pool order breaks ties
4. Required overrides for mismatch/gap/on-leave; optional 🔄 rebalance when synced but unfair

---

## MCP capabilities (verified)

| Capability | Tool | Status |
|---|---|---|
| Find schedules | `list_schedules` | ✅ |
| Read schedule structure | `get_schedule` | ✅ |
| Read on-call assignments | `list_oncalls` | ✅ |
| Resolve user names | `list_users` | ✅ |
| Write weekend assignments | `create_schedule_override` | ✅ (tested, 201) |
| Modify base rotation | `update_schedule` | ⚠️ Do not use |

Query patterns and pagination: [references/mcp-calls.md](references/mcp-calls.md).

---

## Skill workflow

Authoritative workflow, phases, and hard rules: **[SKILL.md](SKILL.md)**.

| Phase | Summary |
|---|---|
| 1 — Read | Parse range, `list_oncalls`, classify weekends, build load plan |
| 2 — Propose | Load summary + table; `AskQuestion` per actionable weekend |
| 3 — Apply | `create_schedule_override` × 2 per approval; verify |
| 4 — Slack | Copy-paste block with final schedule list |

**Hard rules (summary):** never write before proposal; per-weekend approval; synced ≠ sacred (rebalance when unfair); same person on both schedules; pool only; overrides only.

---

## Test run (completed 2026-07-28)

### Weekend: Aug 21–23, 2026

| Schedule | Before | After |
|---|---|---|
| Platform Applicative | Noam Ben Yechiel | **Or Hasson** |
| Platform Data | Liran | **Or Hasson** |

**Override IDs:** `Q38LGOKURP30D0` (Applicative), `Q0EZI6CGMOWPZR` (Data)

**Result:** Both overrides returned HTTP 201. Verified via `list_oncalls` — Or on both schedules for Fri Aug 21 09:00 → Sun Aug 23 09:00 IL.

**Next rotator after Or:** Noam B (`P2M0TQC`)

### Observed history (Jul–Aug 2026)

| Weekend | Applicative | Data | Synced? |
|---|---|---|---|
| Jul 31 – Aug 2 | Ofir | Ofir | ✅ |
| Aug 7 – Aug 9 | Tom | Tom | ✅ |
| Aug 14 – Aug 16 | Leon (weekday layer) | Tom | ❌ |
| Aug 21 – Aug 23 | Noam B → **Or** | Liran → **Or** | ✅ (after test) |

---

## Skill file structure

```
skills/platform-group/hs-schedule-platform-weekend-shifts/
├── PLAN.md              # This file
├── SKILL.md             # Main skill
└── references/
    ├── pool.md          # 11-person pool + PagerDuty IDs
    ├── schedules.md     # Schedule IDs, layers, timezone rules
    └── mcp-calls.md     # list_oncalls / create_schedule_override examples
```

### Registry entry (`skills/skills.json`)

- **scope:** `platform-group`
- **name:** `hs-schedule-platform-weekend-shifts`
- **keywords:** pagerduty, on-call, weekend, platform applicative, platform data

---

## Out of scope (v1)

- Weekday shift management (`Layer 1`)
- Ron's special layer
- Auto-commit / batch apply without per-weekend approval
- People outside the 11-person pool
- Deleting existing overrides (MCP has no `delete_schedule_override`)

---

## Next steps

1. ~~Test run~~ ✅ Done (Aug 21–23 → Or)
2. ~~Write `SKILL.md` + `references/`~~ ✅ Done
3. ~~Add entry to `skills/skills.json`~~ ✅ Done
4. ~~Run `standard_validator.py`~~ ✅ Done
5. PR for shared skill
