---
name: hs-schedule-platform-weekend-shifts
description: >-
  Assign and sync weekend on-call for Platform Applicative and Platform Data
  PagerDuty schedules — same person covers both schedules each weekend,
  14-person fixed rotation, per-weekend approval before creating overrides,
  and Slack-ready summary. Activate via `/hs-schedule-platform-weekend-shifts`.
  Use when scheduling platform weekend shifts, fixing Applicative/Data on-call
  mismatches, or planning Friday–Sunday platform group coverage.
disable-model-invocation: true
---

# PagerDuty Platform Weekend Shifts

Assign weekend on-call for **Platform Applicative** and **Platform Data** PagerDuty schedules. The same person covers both schedules for each weekend. Output includes a Slack-ready summary.

## Triggers

Invoke explicitly — `disable-model-invocation: true` means only the slash command loads this skill:

- `/hs-schedule-platform-weekend-shifts`

After invoking, the user may phrase the task naturally (e.g. "schedule platform weekend shifts", "fix applicative/data mismatch", "who is on call this weekend for platform", or a date range).

## Agent / model

- Run **inline in the parent agent** — do not delegate to subagents.
- Use the **session default agent model**; avoid fast-only models.
- **`AskQuestion` and all `create_schedule_override` calls run in the parent** — no headless delegation.

## Prerequisites

- **PagerDuty MCP** (`user-pagerduty`) authenticated
- Call `GetMcpTools` for `user-pagerduty` before any MCP call
- Read [references/pool.md](references/pool.md), [references/schedules.md](references/schedules.md), and [references/mcp-calls.md](references/mcp-calls.md) before Phase 1

## Input

Weekend date range (e.g. "August 2026", "next 4 weekends"). Parse into Friday start dates in `Asia/Jerusalem`.

## Workflow

```mermaid
flowchart TD
    A[Input: weekend date range] --> B[Phase 1: READ]
    B --> C[Enumerate Fridays in range]
    C --> D[Query list_oncalls — history + target range]
    D --> E[For each weekend: check Applicative vs Data]
    E --> F[Build load plan — 12-week history + target range]
    F --> G[Phase 2: PROPOSE — read-only table]
    G --> H{Per weekend}
    H -->|Synced and balanced| I[Skip — mark ✅]
    H -->|Mismatch, gap, or rebalance| J[Propose assignee — mark ⚠️ / 🆕 / 🔄]
    J --> K[AskQuestion: approve this weekend?]
    K -->|Yes| L[create_schedule_override × 2]
    L --> M[Verify via list_oncalls]
    M --> H
    K -->|Skip| H
    I --> H
    H --> N[Phase 4: Slack summary]
```

### Phase 1 — Read (no writes)

1. Parse input range → list of Friday dates (default target: **next 6 weekends** if user gives no range).
2. `list_oncalls` on both schedules for:
   - **Lookback:** the **last 12 weeks** before the target range (split queries if the API rejects long ranges — max ~90 days per call; see [references/mcp-calls.md](references/mcp-calls.md)).
   - **Target:** every weekend in the requested range.
3. For each weekend, extract on-call person on Applicative and Data (Fri 09:00 → Sun 09:00 IL, escalation level 1).
4. Classify each weekend:

| State | Condition | Override suggestion |
|---|---|---|
| ✅ **Synced** | Same pool person on both schedules for the full weekend window | **Skip** only if load is already fair (see rebalance below) |
| ⚠️ **Mismatch** | Different people on the two schedules | **Required** — propose assignee |
| 🆕 **Gap** | No one / unclear on one or both | **Required** — propose assignee |
| 🔄 **Rebalance** | Synced, but assignee is over-loaded vs lookback + plan | **Optional** — propose a swap (see below) |

5. Build a **load-balanced plan** for the full target range using lookback counts (see [Load planning](#load-planning)).

**Rotation baseline:** Use [pool order](references/pool.md) and history counts — not a blind “next name” for every mismatch.

### Load planning

Before Phase 2, produce an internal plan for **all weekends in the target range** (chronological):

1. **Count history** — for each pool member, count **synced** weekends in the **12-week lookback** (same person on Applicative + Data). Note anyone at **0** and anyone at **3+**.
2. **Draft the target range** — assign one pool member per weekend who:
   - Is **not** on the immediately adjacent weekend (previous or next in the combined timeline) — **no back-to-back weekends**
   - Respects user-stated **leave / unavailable** (ask via `AskQuestion` if not provided)
   - **Spreads load** — prefer people with fewer total weekends in *lookback + target*; fair share ≈ `total_weekends ÷ 14`
   - Uses pool order only to **break ties**
3. **Compare to PagerDuty state** — for each weekend in range:

| PD state | Plan vs PD | Action |
|---|---|---|
| Mismatch / gap | Plan ≠ current | **Required override** — propose plan assignee |
| Synced | Plan = current, counts fair | **No override** — mark ✅ |
| Synced | Plan ≠ current (swap for balance) | **Rebalance override** — mark 🔄, explain (e.g. “Or ×3 in 18w → Maayan ×0”) |
| Synced | Current assignee on leave | **Required override** — replace with plan pick |

4. **Rebalance rule:** If someone has **≥3** weekends in lookback+target while another pool member has **0**, prefer swapping a **future** synced weekend to the under-loaded person — even when both schedules already match. New overrides supersede prior ones for the same window.
5. **Show counts** in Phase 2 — include a short **load summary** (per-person totals for lookback + planned range) so the user can sanity-check before approving.

**Do not** propose the naive “next rotator” if that person is already on the previous or next weekend, or already over-loaded in the lookback window.

### Phase 2 — Propose (no writes)

Present:

**A. Load summary** (lookback + target range):

```
Lookback 12w: Or×2, Shai×1, …  |  Maayan×0
Planned next 6w: Ofir, Shai, Lena, Maayan, Heelee, Liran
Combined 18w: Or×2, Maayan×1, …  (target ~1–2 each)
```

**B. Full-range table:**

| Weekend (Fri→Sun) | Applicative | Data | Status | Proposed | Rationale |
|---|---|---|---|---|---|
| Aug 14–16 | Leon | Tom | ⚠️ mismatch | Lena | Tom on leave; Lena ×0 in lookback |
| Aug 21–23 | Or | Or | 🔄 rebalance | Maayan | Or ×3 in 18w → give Maayan first weekend |
| Aug 28–30 | Heelee | Heelee | ✅ synced | — skip | balanced |

- **✅ rows:** no `AskQuestion` unless user asked to review everything.
- **⚠️ / 🆕 / 🔄 rows:** show proposed assignee + one-line rationale; use `AskQuestion` per weekend.
- **Rebalance (🔄):** explicitly say you are replacing an already-synced assignee for fairness — not fixing a mismatch.

Use `AskQuestion` for each **actionable** weekend (required fix or rebalance). **Never batch-apply.**

Ask about **leave / unavailable** for the range if the user has not already said so.

### Phase 3 — Apply (per approved weekend)

1. `create_schedule_override` on Platform Applicative (`P6169H0`)
2. `create_schedule_override` on Platform Data (`P4WWRVB`) — **same user**
3. Verify both schedules via `list_oncalls`

### Phase 4 — Slack summary (always runs last)

Emit a copy-paste block:

```
📅 *Platform Weekend On-Call* (Fri 09:00 → Sun 09:00 IL)

• *Aug 7 – Aug 9* → Shai ⚠️ (replaced Tom — on leave)
• *Aug 21 – Aug 23* → Maayan 🔄 (rebalanced: was Or — Or ×3 in 18w)
• *Aug 28 – Aug 30* → Heelee ✅

_Applicative + Data — same person each weekend_
```

**Slack format rules:**

- One bullet per weekend in the processed range
- Date range as `Mon D – Mon D` (Fri→Sun window)
- Person's display name from pool
- Status suffix: `✅` = synced, no change; `⚠️` = fixed mismatch/gap/replacement; `🔄` = rebalanced swap on synced weekend; `⏭️` = skipped by user; none = newly applied
- Plain Slack markdown (`*bold*`, bullets, `_italic_` footer)
- Reflects **final state** after all approvals, not just the proposal

## Hard rules

1. **Never write** before Phase 2 proposal is shown (table + load summary)
2. **Never batch-apply** — one weekend, one approval, two overrides, one verify
3. **Synced ≠ sacred** — if load is unfair, propose a **🔄 rebalance** override even when both schedules already match; skip ✅ only when counts are fair
4. **12-week lookback** — always count synced weekends in the **last 12 weeks** before the target range when planning
5. **No consecutive weekends** — same person must not cover two adjacent Fri→Sun blocks
6. **Load-balanced plan** — optimize the full target range against lookback counts; show per-person totals before asking for approval
7. **Same person on both** — every override goes to Applicative + Data together
8. **Pool only** — never assign someone outside the 11-person list ([references/pool.md](references/pool.md))
9. **No rotation edits** — `create_schedule_override` only; never `update_schedule`
10. **Timezone** — always `Asia/Jerusalem` with correct offset ([references/schedules.md](references/schedules.md))
11. **Leave / unavailable** — ask before proposing; never assign someone the user flagged as on leave

## Out of scope (v1)

- Weekday shift management (`Layer 1`)
- Ron's special layer
- Auto-commit / batch apply without per-weekend approval
- People outside the 11-person pool
- Deleting existing overrides (MCP has no `delete_schedule_override`)

## Background

Design decisions and test-run notes: [PLAN.md](PLAN.md).
