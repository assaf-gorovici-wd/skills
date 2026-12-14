# Mapping `findings.json` to the Postmortem Template

This document is mechanical. **All analysis happens in SKILL.md Phase 2** and lands in `/tmp/postmortem_findings.json`. This file only specifies how those findings populate the placeholders in [`../assets/postmortem-template.xhtml`](../assets/postmortem-template.xhtml).

## Title

`Postmortem: YYYY-MM-DD - <Short Title> (<Service / Env>)`

- **Date:** UTC date of `findings.milestones.T0`.
- **Short Title:** prefer `jira.summary` if it's already a clean incident headline; else 3–8 words from the alert name. Strip noise like `[ALERT]` prefixes.
- **Service / Env:** environment + cluster / namespace from the alert (`Production-DE-BG`, `Preprod-US-East`).

## References block (top of page)

| Placeholder | Value |
|-------------|-------|
| `{{JIRA_LINK}}` | `<a href="<JIRA_BASE>/browse/<KEY>">KEY</a> — <em>{jira.summary}</em>`. Pick `<JIRA_BASE>` from the actual ticket URL: `https://hiredscore.atlassian.net` for HSDEV/Atlassian Cloud projects; `https://jira2.workday.com` for HSOPS/Workday on-prem. If Jira was waived: `<em>(not provided)</em>`. |
| `{{SLACK_LINK}}` | `<a href="{scope.slack.permalink}">View thread</a> (#{channel_name})`. If only a paste was provided: `<em>(pasted thread; no permalink)</em>`. |
| `{{EXTRA_LINKS}}` | Comma-separated `<a>` tags built from `/tmp/postmortem_runbooks.json` (runbooks and dashboards that are explicitly referenced in the Jira ticket or Slack thread). Empty string if none. Do **not** add links to prior or related postmortems — that would require a Confluence search, which the SKILL.md guardrails forbid. **Confluence links must use the canonical base** — see *Confluence URL convention* below. |

## Confluence URL convention

The Confluence MCP runs through a local proxy and returns URLs of the form `http://127.0.0.1:<port>/pages/viewpage.action?pageId=<id>`. **Never embed that localhost URL in any artifact** — page bodies, KPI cells, Jira comments, or the final user-facing summary.

The real Confluence base for HiredScore is **`https://confluence.workday.com/`** (Atlassian Server, not Cloud — there is no `/wiki/spaces/...` path).

| Source | Pattern |
|--------|---------|
| MCP-returned URL | `http://127.0.0.1:<port>/pages/viewpage.action?pageId=<id>` |
| MCP-returned URL (display) | `http://127.0.0.1:<port>/display/HSDEV/<URL-encoded-title>` |
| **Canonical for hyperlinks** | `https://confluence.workday.com/pages/viewpage.action?pageId=<id>` |
| Display alternative | `https://confluence.workday.com/display/HSDEV/<URL-encoded-title>` |

**Rule:** when you take a `URL` field from an MCP response (`manage_page` create / `get_page_content` / `get_page_metadata`), strip the `http://127.0.0.1:<port>` prefix and replace it with `https://confluence.workday.com`. Use the resulting URL in:

- the References block (related Confluence pages)
- the KPI "Repeat issues" cell when it links to a prior postmortem
- the final user-facing summary

Do **not** use `https://hiredscore.atlassian.net/wiki/...` for HiredScore Confluence — that path is Atlassian Cloud and HiredScore's Confluence runs on Workday-hosted Confluence Server.

## KPI placeholders

All KPIs are derived from `findings.milestones`. Do **not** re-derive from the raw thread — Phase 2 already did that.

| Placeholder | Source |
|-------------|--------|
| `{{TIME_TO_DETECT}}` | `(T0 − first_symptom_t)` from `findings.kpis.time_to_detect`. If the alert is the first signal, write `0 minutes (Alert fired at <T0.t_local>)`. |
| `{{TIME_TO_ROOT_CAUSE}}` | `findings.kpis.time_to_root_cause` (rounded to 5 min, format `~Hh MMm`). |
| `{{TIME_TO_RESOLUTION}}` | `findings.kpis.time_to_resolution`. |
| `{{SLA_IMPACT}}` | `findings.kpis.sla_impact`. |
| `{{REPEAT_ISSUES}}` | `findings.kpis.repeat_issues`. |
| `{{OUTSTANDING_ISSUES}}` | `findings.kpis.outstanding_issues`. |
| `{{UNMONITORED_PROCESSES}}` | `findings.kpis.unmonitored_processes`. |

If any KPI is the literal string `"TODO: <question>"`, leave it intact — the user has been asked and accepted the gap.

## Narrative placeholders

| Placeholder | Composition |
|-------------|-------------|
| `{{SUMMARY}}` | 1–2 past-tense sentences: what service / cluster, what fired, what was the root cause. Cite numbers from `findings.root_cause.text`. |
| `{{IMPACT}}` | Concrete user / SLA impact. If averted: `Potential for <X>. Resolved before impact occurred.` Pull from `findings.contributing` and `findings.root_cause.text`. |
| `{{DETECTION}}` | `<alert name>` fired at `<T0.t_local>`. If T0 was a user report, write `Reported by <actor> at <T0.t_local>.` |
| `{{ROOT_CAUSES}}` | `findings.root_cause.text`. Inline `<code>` for service / cluster / metric names. |
| `{{TRIGGER}}` | `findings.trigger.text`. |
| `{{RESOLUTION}}` | Past tense, action verbs, naming the operator: `Resized <cluster> from large to xlarge (Daniel S.) at <Tmitig.t_local>; instance back at <Tres.t_local>.` |

## Action Items table

For every entry in `findings.action_items`, emit one row:

```html
<tr><td>{item}</td><td>{type}</td><td>{date}</td><td>{owner}</td><td>{jira}</td></tr>
```

- **Type:** one of `Prevention | Detection | Mitigation | Process | Doc`.
- **Commit Date:** empty if not agreed.
- **Owner:** Slack `display_name` or Jira assignee.
- **JIRA:** linked ticket key (`HSDEV-67890`) — wrap in `<a href="...">key</a>`.

Always emit at least **one** empty row so the page is still editable in Confluence's table editor:

```html
<tr><td></td><td></td><td></td><td></td><td></td></tr>
```

## Timeline table

One row per event in `findings.timeline` (already filtered and ordered by Phase 2). Use **`<strong>` for the leading event** in each row when it is an alert state change or a resolution declaration:

```html
<tr><td>6:25 PM</td><td><strong>DataHighMemoryUsage</strong> alert fires on <code>rabbitmq_production_de_bg</code>.</td></tr>
<tr><td>6:39 PM</td><td>Analysis shows used memory at 2.9GB vs 3.0GB limit.</td></tr>
<tr><td>9:33 PM</td><td><strong>Resolved:</strong> Instance back with 6GB memory.</td></tr>
```

Rules:

- Inline `<code>` for service / cluster / metric names.
- Each row ≤ ~25 words; link to dashboards / threads with `<a href="...">label</a>` instead of inlining long quotes.
- Always include rows for the five milestones (`T0`, `Tack`, `Trc`, `Tmitig`, `Tres`) — even if Phase 2 marked them with `confidence: "single-source"`.

## Lessons Learned

| Placeholder | Source |
|-------------|--------|
| `{{WENT_WELL}}` | `findings.lessons.went_well` — fast detection, clean rollback, good comms. |
| `{{WENT_WRONG}}` | `findings.lessons.went_wrong` — hesitation, missing info, process gap. |
| `{{GOT_LUCKY}}` | `findings.lessons.got_lucky` — what could have been worse but wasn't. |

If a bucket is empty in `findings`, write the literal prompt: `Discuss in session.` — never leave a blank bullet.

## Session Pointers

Top of page (between References and KPIs). Derive 1–3 bullets from `findings` — typically the highest-priority `action_items` framed as "review X before the session". If `findings` carries no obvious pointers, **drop the pointers block entirely** (see SKILL.md Phase 4 step 4) rather than emit a placeholder.

## Final sanity check

After substitution, scan the rendered body for:

1. Any remaining `{{...}}` token — **fail**, return to Phase 3.
2. Any mandatory narrative field that is empty (`SUMMARY`, `IMPACT`, `DETECTION`, `ROOT_CAUSES`, `RESOLUTION`) — **fail**.
3. Visible `TODO:` markers — list them to the user before pushing.
4. Confidence < 2 sources on the root cause when both Slack and Jira were available — surface a warning, not a hard block.
