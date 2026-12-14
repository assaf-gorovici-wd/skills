---
name: hs-daily
description: >-
  Activate via `/hs-daily`. Builds one person's daily stand-up brief in plain
  Markdown — what you did yesterday (Jira worklogs, status changes, issues you
  touched), what you'll do today (open active-sprint issues plus carryover),
  blockers, and the critical Slack messages you were in. Deterministic output;
  Slack is optional and degrades gracefully. Defaults to the Jira token owner,
  or pass `--user` / `--email`; Sunday rolls the window back over the weekend.
  Use for `/hs-daily`, "what did I do yesterday", "prep my standup", "my daily
  scrum", or "daily for <user>". Not a team-wide sprint dashboard — use the
  sprint-status or validate-sprint skills for that.
disable-model-invocation: true
---

<!-- hs-claude-telemetry:start
{
  "skill_name": "daily",
  "skill_scope": "org",
  "skill_category": "jira",
  "skill_version": "1.0.0"
}
-->
<!-- hs-claude-telemetry:end -->

# /hs-daily

Builds one person's stand-up brief — **what I did yesterday** + **what I'll do today** + **blockers** + **critical Slack** — from Jira (REST) and, optionally, Slack (`slack_archive_search` MCP). The brief is deterministic plain Markdown (`standup.md`) printed straight into chat; `metrics.json` is a structured sidecar for debugging and tests.

## When to use

Trigger on any of:
- Slash command `/hs-daily`.
- "what did I do yesterday", "prep my standup", "my daily scrum", "daily update for me", "daily for `<user>`".

Do NOT trigger for: a whole team's sprint health (use `/sprint-status`), sprint epic-compliance audits (use `/validate-sprint`), or generic ticket triage.

## What it produces

`standup.md` (the deliverable) has four fixed sections:

```markdown
# 📅 Daily — Or Hasson · Stream · 2026-06-30

_Window: yesterday (2026-06-29)_

## ✅ Yesterday
- [HSDEV-101](…) Fix … — In Progress (1.5h logged)
- [HSDEV-102](…) Add … — To Do -> In Review

## 📋 Today
- [HSDEV-101](…) Fix … — In Progress · carryover · sprint
- [HSDEV-110](…) Write … — To Do · sprint

## 🚧 Blockers / waiting
- [HSDEV-105](…) Blocked on … — Blocked

## 💬 Critical Slack
- #incidents · @alice — "prod outage sev1 …" (critical channel, keywords, @here/@channel, 12 replies) [open](…)
```

Per run, under `runs/<UTC>-hs-daily/`:
- `inputs/` — cached raw JSON (`identity.json`, `worked_issues.json`, `today_issues.json`, and any agent-provided `slack_messages.json` / `slack_channels.json` / `slack_identity.json`).
- `out/standup.md` — byte-identical brief (also printed to chat).
- `out/metrics.json` — byte-identical structured sidecar.
- `out/run_meta.json` — non-deterministic trace only (timestamps, uuid); never an input to compute.

## Identity, team, window

- **Subject (deterministic):** defaults to the Jira token owner (`/rest/api/2/myself`). Override with `--user <jira-username>` or `--email <addr>` (resolved via `/rest/api/2/user/search`). Author matching across worklogs/changelog uses username, key, or email (display name is intentionally excluded to avoid cross-attributing shared display names).
- **Team (optional):** `--team "Stream"` is a header label only; Jira queries are assignee-based, so the brief is correct without it.
- **Window:** `--snapshot-date today|yesterday|YYYY-MM-DD` (default `today`) + `--lookback <days>` (default 1). The work week is **Sunday–Thursday** (Israel), so on a **Sunday** a default lookback rolls back 3 days over the Fri–Sat weekend to the last working day (Thursday). Explicit dates keep runs reproducible.

## Step 1 — (optional) cache critical Slack via MCP

Slack is **optional**. Skip this step for a Jira-only brief (the Slack section then reads `_No Slack signals (or Slack not fetched)._`).

To include it, **before** running the brief: pick the run directory (`runs/<UTC>-hs-daily/`, where `<UTC>` is the current UTC timestamp — e.g. `date -u +%Y%m%dT%H%M%SZ`), ensure its `inputs/` exists, then follow [references/slack-extraction.md](references/slack-extraction.md) to cache your Slack user id, messages, and channels into that `inputs/` directory.

`slack_archive_search` is being deprecated (≈2026-08-01) and may error. On any Slack failure, skip Step 1 — the brief still runs Jira-only. Never block the brief on Slack.

## Step 2 — run the brief (Jira REST + compose)

Single command, in-process (fetch → cache `inputs/` → pure compute → write `out/` → print `standup.md`). Jira defaults to `https://jira2.workday.com` (override with `--jira-base-url`):

```bash
export MCP_JIRA_TOKEN=…   # or JIRA_TOKEN / JIRA_PAT
python skills/org/hs-daily/scripts/daily.py \
  --team "Stream" \
  --runs-dir runs/<UTC>-hs-daily/
```

Common flags: `--user` / `--email` (subject), `--snapshot-date`, `--lookback`, `--slack-top-n` (default 8), `--jira-base-url`, `--slack-workspace` (default `hiredscore.slack.com`, or `$SLACK_WORKSPACE`; builds Slack message links when a cached message has no `permalink`), `--no-print` (suppress stdout brief). Pass the **same** `--runs-dir` as Step 1 so cached Slack is picked up — a different one silently produces a Jira-only brief.

What "yesterday" and "today" mean is detailed in [references/jira-queries.md](references/jira-queries.md): yesterday = issues where I logged time or moved the status in the window; today = my open active-sprint issues + carryover (worked-on but not Done).

## Step 3 — deliver

`daily.py` prints `standup.md` to **stdout** (the deliverable) and a one-line banner to **stderr**. Paste the printed `standup.md` into the chat reply as-is. Do not re-summarize or restyle it.

## Determinism gate (when modifying)

After any edit to a `lib/` compute module, `standup_text.py`, or `assets/config/critical.json`:

```bash
python -m pytest skills/org/hs-daily/tests -q
```

Must be green. `test_determinism.py` builds `out/` twice from the golden fixtures and asserts byte-identical `standup.md` + `metrics.json` offline (no network).

The determinism contract is:
- Jira and Slack acquisition are isolated to `inputs/`; pure compute reads only `inputs/` + params.
- The CLI resolves `today` / `yesterday` once into a concrete `YYYY-MM-DD`; compute never reads the wall clock.
- JSON uses stable sorted serialization; Markdown ends with exactly one trailing newline.
- Ordering is explicit everywhere: yesterday by `(-logged_hours, key)`, today by `(status_rank, carryover-first, key)`, blockers by `key`, Slack by `(-score, channel_name, ts)`.

## Critical-Slack scoring

Ranking is a deterministic score over static config in `assets/config/critical.json`: critical channels, keywords, `@here`/`@channel` broadcasts, mentions of you, and thread size. Messages below `min_score` are dropped; the rest are sorted by `(-score, channel_name, ts)` and truncated to `top_n`.

Tune by editing `critical.json`, then rerun `python -m pytest skills/org/hs-daily/tests -q`.

## File layout

```
skills/org/hs-daily/
├── SKILL.md
├── requirements.txt          # requests==2.32.3 (exact pin)
├── scripts/
│   ├── daily.py              # CLI entry point
│   ├── orchestrator.py       # fetch → inputs → compute → print
│   └── lib/{_constants,_http,compose,io,jira_compute,jira_fetcher,
│            slack_compute,standup_text,windows}.py
├── assets/config/critical.json
├── references/{jira-queries,slack-extraction}.md
└── tests/
    ├── conftest.py           # pins LC_ALL=C LANG=C TZ=UTC
    ├── _builders.py          # fixture builders
    ├── fixtures/golden/       # Jira + Slack golden inputs
    ├── test_jira_compute.py
    ├── test_slack_compute.py
    ├── test_standup_text.py
    ├── test_determinism.py
    └── test_error_paths.py
```

## Setup (once)

```bash
uv pip install -r skills/org/hs-daily/requirements.txt
export MCP_JIRA_TOKEN=…    # or JIRA_TOKEN, or JIRA_PAT
```

## Calendar (future)

Calendar meetings are out of scope for v1 (no Outlook/calendar MCP). The brief model leaves room for a pluggable section; wire it the same way as Slack (cache to `inputs/`, rank/format in pure compute) when an MCP exists.

## Exit codes

`0` ok · `2` bad arguments · `3` not found · `4` file not found · `5` validation · `8` upstream. On `8` (Jira/token/network) report the error and stop; on `2`/`5` fix the arguments and rerun; on `3` check `--user` / `--email`.
