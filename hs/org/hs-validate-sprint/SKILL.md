---
name: hs-validate-sprint
description: >-
  Activate via `/validate-sprint`. HTML audit of HSDEV teams' current
  sprint + N previous (max 12). Strict Compliant = Epic linked to
  Investment + New Feature, ticket has real assignee + non-zero
  estimate. Buckets: Compliant, missing Epic, Epic missing Investment,
  Epic missing New Feature, DNU initiative ("DNU" in Investment
  summary, case-sensitive); plus No-assignee / No-estimate pills.
  Chained Group → Team → Sprint → Assignee dropdowns + multi-select
  bucket chips + hygiene toggles, all AND-combined;
  `svc-hs-defassignee` = unassigned. Sticky capacity alert
  flags humans over 55h of remaining work (Done/bot excluded).
  Unscoped invocations auto-detect the caller's team from Jira and
  confirm the sprint via `AskQuestion`; passing any scope flag stays
  fully non-interactive. Scope via `--group` / `--team` /
  `--board-id`; depth via `--previous-sprints`. Use for sprint
  compliance audits, epic hierarchy checks, per-assignee workload
  reviews, or hunting orphan / DNU-initiative tickets. Don't use for
  non-HSDEV projects.
---

<!-- hs-claude-telemetry:start
{
  "skill_name": "validate-sprint",
  "skill_scope": "org",
  "skill_category": "jira",
  "skill_version": "1.0.0"
}
-->
<!-- hs-claude-telemetry:end -->

# /validate-sprint

Validates every HSDEV team's current sprint plus the 3 most-recent closed sprints (or a chosen subset/depth) against the new-feature/investment hierarchy. Emits a deterministic single-file HTML report with three chained dropdowns — Group (defaults to **All groups**), Team, Sprint — for in-place slicing.

## When to use

Trigger on any of:
- Slash command `/validate-sprint`
- "validate sprint X for team Y", "audit sprint epic compliance", "find epics missing parent link", "check new-feature/investment hierarchy", "epic parent link audit", "sprint compliance report".

Do NOT trigger for: cross-sprint trends (use `/sprint-status`), generic Jira quality (use `cerebro/jira-quality`), individual ticket triage (use `oncall-copilot`).

## Compliance contract

A ticket in the chosen sprint is COMPLIANT iff its associated Epic has ALL of:
1. **Parent Link** (`customfield_13300`) pointing to a ticket whose `issuetype.name == "Investment"` (typically `POI-*`).
2. **Inward `Contains` link** (`issuelinks[].type.name == "Contains"` with `inwardIssue` set) to a ticket whose `issuetype.name == "New Feature"`.
3. **No DNU initiative** — when the Parent Link is a valid Investment, its summary must NOT contain the phrase `DNU` (**case-sensitive**; lowercase "dnu" does not match). A DNU ("Do Not Use") initiative is the wrong initiative — nothing should be reported against it. (A non-Investment parent is `missing_parent` only; the DNU check applies solely to confirmed Investments.)

Any other state lands in one or more of: `orphan` (no Epic Link), `missing_parent` (Epic missing Investment), `missing_contained` (Epic missing New Feature), `dnu_initiative` (Epic's Investment is a DNU initiative). Tickets failing multiple checks carry every applicable bucket simultaneously, so they appear under each single-deficiency filter.

## Link contract (every key is clickable)

Every ticket / epic / parent-link / contained-in reference in the report links directly to its Jira page (`https://jira2.workday.com/browse/<KEY>` by default). URL building lives only in `lib/jira_fetcher.jira_url`; override the base via `--jira-base-url`. The HTML opens links in new tabs with `rel="noopener noreferrer"`.

## Step 1 — Resolve team (interactive when unscoped)

**Always pass the narrowest scope the user named.** The CLI flag determines what gets fetched; HTML refinement happens inside the rendered report via four chained `<select>`s (Group → Team → Sprint → Assignee).

If the user supplied a scope flag, use it directly and **skip every prompt** (CI / scripted invocations stay non-interactive):

| User said | Run with |
|---|---|
| "for the Platform group" / "in Platform" | `--group "Platform"` (locked) |
| "for Stream and Octopus" | `--team "Stream" --team "Octopus"` (locked) |
| "for Stream" / "Stream's current sprint" | `--team "Stream"` (locked) |
| "for board id 143459" | `--board-id 143459` (locked) |
| "for all HSDEV teams" / explicitly unscoped | `--all-teams` (default, capped at `--max-teams 50`) |

Otherwise (the user just said `/validate-sprint` with no scope hint), auto-detect their team from Jira:

1. Run `python skills/org/hs-validate-sprint/scripts/whoami_team.py --json`. It calls `/rest/api/2/myself` + a JQL search of the caller's recent active-sprint assignments, then maps sprints back to boards via `rapidViewId` / `originBoardId`. Output schema:

    ```json
    {
      "user": {"name": "doron.brand", "display_name": "Doron Brand"},
      "confidence": "high|medium|low",
      "top": [{"team_id": "143459", "team_name": "Platform-Cloud", "group": "Platform", "votes": 12}, ...]
    }
    ```

2. If `confidence == "high"` **and `top` is non-empty**, pass `--team <top[0].team_name>` to the orchestrator and tell the user: *"Auto-detected your team: `<group> / <team>` (override with `--team`)."* (Confidence is computed from the raw vote tally while `top` only contains boards whose detail page actually resolved, so they can diverge — always guard the `top[0]` access.)
3. Otherwise (low/medium confidence, OR high confidence with empty `top`) call `AskQuestion` with the prompt **"Which Scrum Team are you auditing?"** and options = the top 3 candidates (label them `<group> / <team> · N tickets`) plus an escape hatch *"Pick from full HSDEV list"*. If the user picks the escape hatch, run `python skills/org/hs-validate-sprint/scripts/list_teams.py --json` and call `AskQuestion` again with the grouped roster.
4. If `top` is empty (no recent HSDEV assignments, or every candidate board was inaccessible), skip step 3's auto-options and go straight to the full-list flow.

Never invent a team. If both auto-detect and the full-list prompt fail to produce a choice, abort with a clear message rather than silently falling back to `--all-teams`.

## Step 2 — Confirm sprint (interactive when single-team and unscoped)

If the user supplied `--sprint-id` / `--sprint-name`, use it as-is. Else, behaviour depends on resolved scope:

- **Multi-team scope** (`--group`, `--all-teams`, multiple `--team`): no prompt — each team's current active sprint is used as today.
- **Single-team scope** (one `--team` / `--board-id` / auto-detected team): call `AskQuestion` **"Use current active sprint?"** with options:
    1. *"Yes — current active sprint"* → proceed with no `--sprint-id`.
    2. *"Pick a specific sprint"* → run `python skills/org/hs-validate-sprint/scripts/list_team_sprints.py --board-id <id> --json`, then `AskQuestion` with current + N previous sprints (current marked, e.g. `S42 (current)`). Pass the chosen id as `--sprint-id`.

`--sprint-id` / `--sprint-name` imply `--previous-sprints 0` and require single-team scope.

## Step 3 — Resolve sprints per team (current + N previous)

For each team in scope, the fetcher resolves:
1. Current sprint = active sprint (or most-recent closed if none active).
2. Previous sprints = the next N closed sprints (default N=3, override with `--previous-sprints <N>`, max 12). Sorted by `end_date` desc, with `int(id)` desc as tiebreaker. Active non-current sprints are NEVER included as previous.
3. If a team has fewer than N closed sprints, the previous list is truncated and a stderr warning logged. No crash.

## Step 4 — Compose + compute

Single command, in-process:

```bash
python skills/org/hs-validate-sprint/scripts/validate_sprint.py \
  --runs-dir runs/<UTC>-validate-sprint/
```

This calls `orchestrator.py` which: fetches every team in scope sequentially → normalizes → writes `inputs/`, classifies → writes `out/violations.json` + `out/run.json` + `out/audit.json` (one consolidated audit file holding `inputs_sha256`, `tools_sha256`, `params_sha256`), renders → `out/report.html` (four chained dropdowns: Group → Team → Sprint → Assignee), opens in browser unless `--no-open`.

## Step 5 — Determinism gate (when modifying)

After any edit to `compliance.py`, `html_render.py`, `report.html.j2`, `_filters.js.j2`, or the helper scripts (`whoami_team.py`, `list_team_sprints.py`):

```bash
python -m pytest skills/org/hs-validate-sprint/tests -q
```

Must be green. The byte-identical HTML/JSON test runs offline by building inputs in `tmp_path`.

## Step 6 — Deliver

Paste the orchestrator's banner verbatim into the chat reply. Do NOT summarize or restyle — the banner is a contract (file links, KPI line, reopen block).

## File layout

```
skills/org/hs-validate-sprint/
├── SKILL.md
├── requirements.txt          # requests==2.32.3, Jinja2==3.1.4 (exact pins)
├── scripts/
│   ├── validate_sprint.py
│   ├── orchestrator.py
│   ├── list_teams.py
│   ├── list_team_sprints.py  # called by the agent when "Pick a specific sprint"
│   ├── whoami_team.py        # called by the agent when no scope flag is supplied
│   └── lib/{_constants,atomic_write,stable_json,exit_codes,jira_fetcher,compliance,aggregator,audit,html_render}.py
├── assets/{report.html.j2,_styles.css.j2,_filters.js.j2,_sort.js.j2}
└── tests/
    ├── conftest.py           # pins LC_ALL=C LANG=C TZ=UTC PYTHONHASHSEED=0
    ├── test_compliance.py
    ├── test_determinism.py
    ├── test_error_paths.py
    └── test_whoami_team.py
```

## Setup (once)

```bash
uv pip install -r skills/org/validate-sprint/requirements.txt
export MCP_JIRA_TOKEN=...    # or JIRA_TOKEN, or JIRA_PAT
```

## Exit codes

`0` ok · `3` not found · `4` file not found · `5` validation · `8` upstream
