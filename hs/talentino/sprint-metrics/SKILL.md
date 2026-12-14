---
name: sprint-metrics
description: >-
  Generate a single-file HTML sprint metrics report from Jira — breakdown meter,
  cycle time (time-in-status per issue plus a bug vs task split), velocity, and
  sprint goal completion, each with a green/red verdict against the team's
  targets and an arrow comparing it to the previous sprint. Team defaults
  (board, placeholder label, sprint-goal label, targets, done and tracked
  statuses, issue types) live in config/teams.json, so a configured team such as
  Talentino runs with just --team and answers nothing; a team with no entry gets
  a short guided intake and a ready-to-commit config block. A closed sprint is
  reported as of its close date, rebuilt from the Jira changelog, so it reproduces
  the report generated on closing day instead of drifting as tickets keep moving.
  Use when the user
  asks for sprint metrics, a sprint metrics report, sprint KPIs, cycle time,
  lead time, velocity, breakdown meter, or sprint goal completion for a Jira
  sprint. Not for epic/investment hierarchy audits — use hs-validate-sprint.
---

# Sprint Metrics

Builds the HTML sprint report: four headline metrics, per-issue time-in-status,
committed-but-incomplete work, sprint goal tracking, comment boxes, and markdown
/ Confluence export buttons. One file, no server, safe to share over Slack.

## Metrics

| Metric | Meaning | Default target |
|---|---|---|
| Breakdown meter | Mean original estimate per committed ticket | `<16h` |
| Cycle time | Median days from the first cycle-start status to done | `<3d` |
| Velocity | Completed estimate as a percentage of committed estimate | `90-100%` |
| Sprint goal | Share of goal-labelled issues that are done | `100%` |

Lead time (creation to done) is reported alongside cycle time but is not
targeted. Issues carrying a placeholder label are excluded from both medians —
placeholders open at sprint start and close at the end, which would otherwise
swamp them.

## Closed sprints are frozen at their close date

A sprint that has already closed is reported **as it stood the day it closed**,
not as Jira looks now. Status, resolution date, original estimate, logged time
and labels are each replayed backwards through the changelog to that instant, and
tickets created after it are dropped.

This matters because tickets keep moving after a sprint ends. Work finished the
week after would otherwise be credited to the sprint, and the older sprint in the
comparison has had longer to drift — so it always flatters itself and the arrows
point the wrong way. Talentino's Jul/2 reads 79.2% frozen against 81.4% live, and
its Jul/1 comparison 77.7% frozen against 94.9% live: live data turns a flat
sprint into a 16% collapse.

An active sprint has no close date, so it is always reported live. Re-running a
closed sprint reproduces the report generated on closing day.

Pass `--live` to read current state for a closed sprint instead — the right
choice when the question is "where does that work stand today?" rather than "how
did the sprint go?". The report header and the banner both name which basis they
used, so never state a number without it.

If Jira returns a truncated changelog for an issue, the banner names the issue and
its frozen state may be wrong; mention that rather than quietly reporting it.

## Step 1 — Resolve the team

Ask for the team **only if you cannot tell from the request**. Team names, keys
and aliases live in `config/teams.json`:

```bash
python scripts/sprint_metrics.py --list-teams
```

- **Configured team** (`talentino`, or anything else already in the file) — pass
  `--team <key>` and change nothing else. Do not ask about labels, targets or
  statuses; they are committed.
- **Team not in the file** — run the intake in Step 4.

## Step 2 — Resolve the sprint

If the user named a sprint, pass it through (`--sprint-name "Core-Talentino/26/Aug/1"`
or `--sprint-id 12345`) and go straight to Step 3.

Otherwise the current active sprint on the team's board is used automatically.
When the user's intent is ambiguous — "last sprint", "the one that just
finished" — list the options and confirm with `AskQuestion`:

```bash
python scripts/list_team_sprints.py --team talentino --json
```

The row with `"is_current": true` is what a no-flag run would pick. Pass the
chosen `sprint_id` as `--sprint-id`.

The previous sprint for the comparison arrows is resolved from the board too —
the closed sprint that ended most recently before the selected one started. No
sprint-name parsing, so any naming scheme works. Override with
`--previous-sprint-id` / `--previous-sprint-name`, or skip it with `--no-previous`.

## Step 3 — Generate

```bash
python scripts/sprint_metrics.py --team talentino
```

The report is written to a temp directory and opened in the browser. Paste the
banner the script prints into your reply — it carries the four verdicts, the basis
(frozen or live) and the report path. Add `--output-dir <dir>` to keep the file
somewhere specific, `--json` to also write the metrics payload, `--no-open` in a
non-interactive run, `--live` to skip freezing a closed sprint.

## Step 4 — Intake for a team with no entry

Collect these with `AskQuestion` (one question at a time, offering the default):

| Question | Flag | Default |
|---|---|---|
| Team name as it should appear in the report header | `--display-name` | — |
| Jira board (name to search, or id) | `--board-query` / `--board-id` | — |
| Label marking placeholder tickets, if any | `--placeholder-label` | `placeholder` |
| Label marking sprint-goal tickets | `--goal-label` | any label containing "sprint" and "goal" |
| Targets: hours per ticket, cycle days, velocity band, goal percentage | `--target-*` | `16h`, `3d`, `90-100%`, `100%` |
| Statuses counted as done | `--done-status` | `Done`, `Closed`, `Resolved` |
| Statuses to time per issue, in board order | `--tracked-status` | `Open`, `In Progress`, `In Review`, `QA` |

Anything the user does not care about keeps its default — do not force a decision
on all seven. Then run with the flags, and once the numbers look right offer to
persist them:

```bash
python scripts/sprint_metrics.py --team stream --display-name "HS - Platform - Stream" \
  --board-query "Stream" --print-team-entry
```

That prints the exact `config/teams.json` block. Add it under `teams` and the
team is a one-flag run from then on. Committing it is a skills-only PR.

## Configuration reference

`config/teams.json` has a `defaults` object and a `teams` map. A team entry only
lists what differs from the defaults. Every key is also a CLI flag, and
resolution is `defaults` -> team entry -> CLI.

| Key | Purpose |
|---|---|
| `display_name` | Header line and markdown export team name |
| `aliases` | Extra spellings `--team` accepts |
| `board_id` / `board_query` | Board to resolve sprints from; `board_query` is matched exactly first, then as a substring |
| `sprint_name_prefix` | Ignore sprints from other teams sharing the board |
| `project_key`, `jira_base_url` | Jira project and instance |
| `placeholder_labels` | Excluded from cycle and lead time |
| `goal_labels` | Exact goal label names |
| `goal_label_all_tokens` | Any label containing all these tokens is a goal label |
| `done_statuses` | Counted as complete for velocity and goals |
| `initial_status`, `tracked_statuses` | Starting status, and the status columns timed per issue |
| `cycle_start_statuses` | First entry into any of these starts the cycle clock |
| `active_status_keywords`, `blocked_statuses` | Drive the status breakdown panel |
| `bug_types`, `story_types`, `task_types` | Issue-type icons and the bug vs task cycle time split |
| `targets` | `breakdown_hours`, `cycle_time_days`, `velocity_pct` as `[min, max]`, `sprint_goal_pct` |

## Setup (once)

```bash
uv pip install -r requirements.txt
export MCP_JIRA_TOKEN=...    # or JIRA_TOKEN, or JIRA_PAT
```

The token is a Workday Jira Bearer PAT: jira2.workday.com -> My Account ->
Personal Access Tokens. Never pass it on the command line or paste it into a
config file.

## File layout

```
skills/talentino/sprint-metrics/
├── SKILL.md
├── requirements.txt            # requests==2.32.3
├── config/teams.json           # defaults + per-team entries
├── scripts/
│   ├── sprint_metrics.py       # main entry point
│   ├── list_team_sprints.py    # sprint picker feed for AskQuestion
│   └── lib/{_http,jira_fetcher,team_config,metrics,html_report,exit_codes}.py
└── tests/
```

After changing anything under `scripts/`:

```bash
uv run --no-project --python 3.13 --with requests==2.32.3 --with pytest \
  python -m pytest skills/talentino/sprint-metrics/tests -q
```

## Exit codes

`0` ok · `3` sprint, board or team not found · `4` config file missing ·
`5` bad arguments or missing token · `8` Jira error
