---
name: hs-switch-groundcover-backend
description: "Select and set Groundcover MCP X-Backend-Id using bundled scripts (never hand-edit MCP config): check state lock, AskQuestion/AskUserQuestion for backend and switch approval, run switch script, post-switch integrity verify, analysis, then release lock (MCP config unchanged). Patches ~/.cursor/mcp.json (Cursor) and ~/.claude.json (Claude Code). State lock under ~/.config/hs-ai-knowledge/.groundcover-backend-state.json (auto-expires after 1 hour). Concurrent sessions and subagents coordinate via the lock. Use before any Groundcover MCP tools when the backend must be explicit."
---

# Groundcover MCP backend

Use this procedure **before** any Groundcover MCP queries when you need a specific **backend** (`X-Backend-Id`) or must confirm which backend applies for this run.

**Do not** manually edit `~/.cursor/mcp.json` or `~/.claude.json` for backend changes. Use the bundled scripts so coordination across sessions is maintained consistently.

**The backend is sticky** — `release-groundcover-backend.sh` removes the state lock but does **not** revert MCP config. The next session will ask which backend to use via `AskQuestion` (Cursor) / `AskUserQuestion` (Claude Code) and set it explicitly.

> **Script paths** are relative to this skill's install dir — use **`~/.cursor/skills/hs-switch-groundcover-backend/`** (Cursor) or **`~/.claude/skills/hs-switch-groundcover-backend/`** (Claude Code). Prefix with that absolute path when invoking scripts.

| Action | Command |
|--------|---------|
| Switch to target backend | `scripts/switch-groundcover-backend.sh <backend-id>` |
| Release state lock | `scripts/release-groundcover-backend.sh` |
| Check state lock | `python3 scripts/check_state.py` |

**MCP configs patched:** `~/.cursor/mcp.json` (Cursor) and/or `~/.claude.json` (Claude Code) — whichever exists. Both are updated when both are present.

**State lock file**: `~/.config/hs-ai-knowledge/.groundcover-backend-state.json`. Created by `switch_backend.py`, removed by `release_state.py`. Auto-expired by `check_state.py` if older than **1 hour** (`GROUNDCOVER_STATE_TTL_SECONDS`, default `3600`).

## User choices: AskQuestion (Cursor) / AskUserQuestion (Claude Code)

- **Cursor**: use the **`AskQuestion`** tool. Do not use plain-chat choice lists when it is available.
- **Claude Code**: use the **`AskUserQuestion`** tool (max 4 options per question; "Other" is added automatically for manual/custom input). Do not fall back to plain-chat lists.

## Backend integrity rules

**Never infer, assume, or remember the active backend.** Do not derive it from context, prior tool output, state lock, or memory. The only valid source of truth is a **fresh execution** of `switch_backend.py verify`. A result from a previous step is always stale — re-run it.

**Stop immediately** if any verify call returns `MISMATCH` or `FAIL`. Do not run any Groundcover MCP queries. Run release, report to the user, and ask whether to retry.

Verify command (call at every checkpoint — each call must be a fresh execution):
```
python3 scripts/switch_backend.py verify <target-backend>
```
Output: `OK\t<actual>` = safe to proceed · `MISMATCH\t<actual>` = backend changed, abort · `FAIL\t<reason>` = file missing or unreadable, abort.

## Subagent rules

**If you are a subagent** (spawned by a parent agent that already ran this skill):

- Run `check_state.py`. If `ACTIVE\t<backend>` → use `<backend>` as the target, skip `AskQuestion` and the switch step entirely. Proceed directly to step 6 (checkpoint A verify).
- **Do not switch the backend.** If your task requires a different backend than what the lock shows, **abort and report to the parent agent** — do not proceed and do not override.
- The parent agent owns the lock for this session.

**If you are a parent agent spawning subagents:**

- Be aware that subagents inherit the global MCP backend — they will use whatever backend the lock specifies.
- Do **not** spawn subagents with different backend requirements simultaneously; they share one global MCP config.
- The lock prevents subagents from switching the backend, but it does not prevent concurrent parent sessions from overriding each other — run only one parent Groundcover session at a time.

## Operational flow

1. **Check state lock.** Run `python3 scripts/check_state.py`.
   - `NONE` or `EXPIRED` → proceed to step 2.
   - `ACTIVE\t<current_backend>`:
     - If **you are a subagent** → use `<current_backend>` as target, skip to step 6.
     - If **you are a parent agent**: ask which backend is needed (`AskQuestion` / `AskUserQuestion`).
       - Same as `<current_backend>` → skip switch, go to step 6.
       - Different → warn: *"Active session on `<current_backend>`. Override to `<requested>`?"* (**Override** / **Use current** / **Cancel**). If Override → continue to step 3. If Use current → skip to step 6. If Cancel → stop.

2. **Ask** which backend to use (`AskQuestion` / `AskUserQuestion`): `prod-us-east-1` | `preprod-us-east-1` | `prod-eu-central-1` | `preprod-eu-central-1` | `None of these / I will provide manually`.

3. **Run `switch_backend.py verify <selected-backend>` now.** Do not read MCP config yourself or infer the current backend from any other source. If `OK` → already on target, skip to step 6. If `MISMATCH` or `FAIL` → proceed to switch.

4. **Require explicit approval** before switching (`AskQuestion` / `AskUserQuestion`: **Approve temporary switch** / **Cancel**). Do not run the switch script without approval.

5. Run **`switch-groundcover-backend.sh <backend-id>`**. Exit codes: **0** = OK + `VERIFY: OK`, **1** = config error, **2** = external reset + `VERIFY: FAIL` + `ABORT` message.

6. **HARD STOP on `VERIFY: FAIL` or `ABORT` in output.** Run release (step 11) immediately, inform the user, and ask whether to retry. Do not run any MCP queries.

7. **Mandatory re-verify (checkpoint A).** Run `switch_backend.py verify <target>` as a fresh call — do not reuse the switch script's verify result. If not `OK` → abort per step 6.

8. Run **lightweight health checks** using the Groundcover MCP (e.g. `query_metrics` `get_names` with low `limit`) up to **3 attempts** with short backoff. If any call fails with a connection or auth error, run `switch_backend.py verify` before retrying — do not assume the backend is still correct.

9. **Mandatory re-verify (checkpoint B).** Run `switch_backend.py verify <target>` as a fresh call before starting any analysis query. If not `OK` → abort per step 6.

10. Run analysis queries. If any MCP call returns unexpected errors (wrong tenant, auth failure, empty results where data is expected), run `switch_backend.py verify` immediately and abort if not `OK`.

11. **Always** run **`release-groundcover-backend.sh`** when finished (including on errors — best-effort). This removes the state lock; MCP config is **not** reverted.

If the user declines a switch and data is missing, say what is blocked and output partial findings only if still valuable.

## Tool invocation patterns

### Cursor — AskQuestion
- **Backend:** `prod-us-east-1` | `preprod-us-east-1` | `prod-eu-central-1` | `preprod-eu-central-1` | `None of these / I will provide manually`
- **Backend switch approval:** **Approve temporary switch** | **Cancel**
- **Override active session:** **Override** | **Use current** | **Cancel**

### Claude Code — AskUserQuestion
Max 4 options; "Other" is appended automatically for free-text input.

- **Backend** (`header: "Backend"`): `prod-us-east-1` | `preprod-us-east-1` | `prod-eu-central-1` | `preprod-eu-central-1`
- **Backend switch approval** (`header: "Switch"`): **Approve temporary switch** | **Cancel**
- **Override active session** (`header: "Conflict"`): **Override** | **Use current** | **Cancel**
