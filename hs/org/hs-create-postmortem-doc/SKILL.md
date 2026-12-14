---
name: hs-create-postmortem-doc
description: >-
  Generate a HiredScore-format postmortem Confluence page from a Slack incident
  thread and (optionally) the incident Jira ticket. Pulls the Slack thread (URL
  → channel + thread_ts → all replies via slack_archive_search, or parses a
  pasted thread) and the Jira ticket (fields, comments, links, transitions),
  then runs an investigation pass to reconstruct the incident: merged timeline,
  T0/Tack/Trc/Tmitig/Tres milestones, root cause, trigger, contributing
  factors, and gaps. Asks the user once to fill any remaining gaps, fills the
  canonical HSDEV postmortem template (References, KPIs, Incident Overview,
  Technical Deep Dive, Action Items, Timeline, Lessons Learned), then creates
  the page under HSDEV via the Confluence MCP. Use when the user asks to create
  a postmortem, write a postmortem
  doc, post-mortem an incident, draft a postmortem from Slack and a Jira
  ticket, or generate a HSDEV incident retro page.
---

# hs-create-postmortem-doc

Turn a Slack incident thread and the incident Jira ticket into a Confluence postmortem page under the **HSDEV** space, using the canonical template at [`assets/postmortem-template.xhtml`](assets/postmortem-template.xhtml).

## Inputs

| Input | Required | Notes |
|-------|----------|-------|
| **Slack source** | Yes | Slack thread permalink, pasted thread text, or `channel + parent_ts` |
| **Incident Jira ticket** | Strongly recommended | Key (`HSDEV-12345`) or URL. Used as a second (read-only) evidence source. Ask for it if the user does not provide one — only proceed without it if the user explicitly waives it |
| Parent Confluence page | No | **Fixed default:** [`Postmortems`](https://confluence.workday.com/display/HSDEV/Postmortems) (pageId `3806187400`, space `HSDEV`). Do not ask, do not search. Only override if the user explicitly supplies a different `pageUrl` / `pageId` in their request |
| Timezone | No | Default UTC, labelled |
| Title override | No | Default: derived from the alert + Jira summary |

If the user only said "make a postmortem from this Slack thread", explicitly `AskQuestion` for the Jira ticket before Phase 1.

## Required MCPs

| MCP | Used for |
|-----|----------|
| `user-slack` (`slack_archive_search`) | Resolve Slack thread + replies + user names |
| `user-jira` (`getTicketDetails`) | Read the incident ticket as a second evidence source (read-only — this skill makes no Jira writes) |
| `user-confluence` (`manage_page`, `manage_labels`, `get_page_content`) | Create the postmortem page; fetch linked runbooks; add labels. **Not** `search_confluence` — see Guardrails. |

Stop and ask the user to enable any missing MCP.

## Workflow

### Phase 0 — Pre-flight

1. Confirm the **Slack source** and the **Jira incident ticket** key. Use `AskQuestion` if either is ambiguous.
2. **Parent page is fixed:** [`Postmortems`](https://confluence.workday.com/display/HSDEV/Postmortems) — `parentPageId = "3806187400"`, `spaceKey = "HSDEV"`. **Do not ask, do not search, do not list candidates.** Only override if the user **explicitly** supplied a different `pageUrl` / `pageId` in their original request (e.g. a sub-folder for a specific service).
3. Confirm timezone (default UTC).

Persist scope to `/tmp/postmortem_scope.json`:

```json
{
  "slack": { "channel": "C...", "thread_ts": "1714234567.890123", "permalink": "https://..." },
  "jira_key": "HSDEV-12345",
  "parent_page_id": "3806187400",
  "space_key": "HSDEV",
  "tz": "UTC",
  "title_override": null
}
```

### Phase 1 — Gather raw evidence (parallel)

Run 1a and 1b together.

**1a. Slack thread** — follow [references/slack-extraction.md](references/slack-extraction.md):

1. Parse URL → channel + parent `ts`.
2. Fetch the parent message and all replies (sorted ascending).
3. Resolve unique `user` IDs → `display_name`.
4. Write `/tmp/postmortem_thread.json` with the normalised shape.

**1b. Jira ticket** — only if `jira_key` is set:

1. `getTicketDetails(jiraTicket=<JIRA_KEY>)` — capture fields, comments, branches, PRs.
2. From the result, harvest:
   - `summary`, `description`, `priority`, `status`, `created`, `resolved` timestamps
   - All `comments[].created` + `body` + `author`
   - `linked_issues` (caused-by, blocks, relates-to) and any embedded Confluence / Slack URLs
   - Any **status transitions** (Open → Investigating → Resolved) with timestamps — these are first-class timeline events
3. Write `/tmp/postmortem_jira.json`.
4. If the description or comments reference further Confluence runbook pages, fetch them via `user-confluence` `get_page_content` (`detail_level: standard`) and stash short excerpts in `/tmp/postmortem_runbooks.json`.

If `jira_key` is not set and the user has explicitly waived it, write `{"waived": true}` to `/tmp/postmortem_jira.json` so later phases skip Jira cleanly.

### Phase 2 — Investigate and reconstruct the incident

This is the analytical core — **do not skip it**. The output is a structured `findings.json` that Phase 3 mechanically maps into the template. Without this phase the postmortem becomes a transcript dump, not a postmortem.

For threads with more than ~50 cleaned messages, delegate only the **analytical** sub-steps (2.1–2.4) to a `generalPurpose` subagent (read those sections to it as the brief and pass both JSON files). The subagent returns a **draft** `findings.json` with `gaps[]` populated but **unresolved** — it must not attempt to ask the user anything. Step **2.5 (`AskQuestion`) always runs in the parent agent**: subagents run headless with no attached user and cannot open an interactive dialog. The parent then resolves the gaps and writes the final `findings.json` (2.6). For smaller threads, run the whole phase inline.

#### 2.1 Build the merged chronological timeline

Concatenate events from three sources, sort by absolute time:

| Source | Event type |
|--------|------------|
| Slack thread | Alert fires, human messages, decisions, commands run, links posted |
| Jira ticket | Created, status transitions, comment timestamps, resolution time |
| Runbook references | When a runbook was consulted (if a Slack message linked it) |

Each event:

```json
{ "t_utc": "2026-04-27T18:25:00Z", "t_local": "6:25 PM",
  "source": "slack|jira|runbook",
  "actor": "Alertmanager|Daniel S.|jira-status-bot",
  "kind": "alert_fire|message|decision|action|status_change|resolution",
  "text": "...", "ref": "<permalink or ticket transition id>" }
```

Discard chatter (`+1`, emoji-only reacts, channel join/leave). Collapse near-duplicate auto-alert reposts (same alert label firing every 30s) into one event with `count: N`.

#### 2.2 Lock the canonical milestones

Pick exactly one event from the merged timeline for each milestone. **Cite the event ref** for every milestone — if you cannot cite, the milestone is unknown.

| Milestone | Definition |
|-----------|------------|
| **T0** — first symptom | Earliest hard evidence the incident was happening (alert fire, error spike message, user report). |
| **Tack** — first acknowledgment | First human message indicating someone is engaging (e.g. "looking", a status transition to Investigating). |
| **Trc** — root cause confirmed | First message / comment where the root cause is stated **and not later contradicted**. |
| **Tmitig** — mitigation started | First command / action that actually changes system state (resize, restart, rollback, scale, config push). |
| **Tres** — resolved | Explicit "resolved" declaration in Slack **or** Jira status change to Resolved/Done, whichever is earlier and confirmed by recovery signal. |

If two candidates conflict, list both with cites and ask the user once.

#### 2.3 Reconstruct cause-and-effect

Answer each question. **Cite the source event** for every answer.

1. **What triggered it?** The proximate event (load spike, deploy, config change, dependency outage). Time + actor + ref.
2. **Why did the system fail under that trigger?** Root cause class: capacity, code defect, config drift, missing safeguard, schema change, dependency. State the specific defect.
3. **Why did detection take T0→Tack?** Signal gap, paging routing, off-hours, noisy alert, missing alert.
4. **Why did mitigation take Tack→Tres?** Knowledge gap, missing tooling, access friction, decision hesitation, change-control overhead.
5. **Contributing factors.** Anything that made it worse but isn't the root cause (cache warm-up, downstream retries, missing dashboards).
6. **What averted worse impact?** "Got lucky" candidates (low traffic window, fast operator response, redundant path).

#### 2.4 Cross-check Slack ↔ Jira

For each finding, confirm at least one of:

- Slack thread has the citation
- Jira ticket description / comments have the citation
- Both — preferred

If a finding only exists in one source and the other is silent, mark `confidence: "single-source"`.

If the Jira ticket exists and was waived: every finding is `single-source: slack`.

#### 2.5 Enumerate gaps and ask once

Build a single list of open questions, e.g.:

- "What was the actual peak memory? Slack says 2.9G, Jira description says 3.1G."
- "Who triggered the rollback? Thread is silent."
- "Was there an SLA breach? Neither source says explicitly."

Call **`AskQuestion`** **once** with all gaps consolidated into a single dialog (one question per gap) — always run in the **parent agent**, never a subagent. Do **not** chain multiple round-trips.

For gaps the user cannot answer, set the corresponding template field to a visible `TODO: <question>` marker — never blank, never invented.

#### 2.6 Write findings.json

Persist the structured analysis to `/tmp/postmortem_findings.json`:

```json
{
  "milestones": {
    "T0":     { "t_utc": "...", "t_local": "6:25 PM", "ref": "slack:p1714...", "evidence": "DataHighMemoryUsage fired" },
    "Tack":   { "t_utc": "...", "t_local": "6:31 PM", "ref": "slack:p1714...", "evidence": "Daniel: looking" },
    "Trc":    { "t_utc": "...", "t_local": "8:08 PM", "ref": "jira:HSDEV-12345#comment-99", "evidence": "..." },
    "Tmitig": { "t_utc": "...", "t_local": "9:21 PM", "ref": "slack:p1714...", "evidence": "reboot initiated" },
    "Tres":   { "t_utc": "...", "t_local": "9:33 PM", "ref": "slack:p1714...", "evidence": "resolved" }
  },
  "trigger":          { "text": "...", "ref": "..." },
  "root_cause":       { "text": "...", "ref": "...", "class": "capacity|defect|config|..." },
  "detection_gap":    { "text": "...", "ref": "..." },
  "mitigation_gap":   { "text": "...", "ref": "..." },
  "contributing":     [{ "text": "...", "ref": "..." }],
  "got_lucky":        [{ "text": "...", "ref": "..." }],
  "action_items":     [
    { "item": "...", "type": "Prevention|Detection|Mitigation|Process|Doc",
      "date": "", "owner": "", "jira": "" }
  ],
  "timeline":         [ {"time": "6:25 PM", "desc": "<strong>DataHighMemoryUsage</strong> alert fires."} ],
  "kpis": {
    "time_to_detect":     "0 minutes (Alert fired at 6:25 PM)",
    "time_to_root_cause": "~1h 43m",
    "time_to_resolution": "3h 8m",
    "sla_impact":         "None (no downtime or data loss)",
    "repeat_issues":      "Yes (cluster under-provisioned)",
    "outstanding_issues": "...",
    "unmonitored_processes": "..."
  },
  "lessons": { "went_well": "...", "went_wrong": "...", "got_lucky": "..." },
  "gaps": []
}
```

### Phase 3 — Map findings to template fields

Mechanical step — no new analysis. Follow [references/template-mapping.md](references/template-mapping.md):

```python
fields = {
    "TITLE": build_title(findings, jira),
    "JIRA_LINK": format_jira_link(jira_key),  # see §3.1
    "SLACK_LINK": format_slack_link(scope.slack),
    "EXTRA_LINKS": format_extra_links(runbooks),
    "POINTERS_ITEMS": render_pointer_items(
        session_pointers(findings)
    ),  # list[str] → "<li>...</li>" rows; "" if empty
    "TIME_TO_DETECT": findings.kpis.time_to_detect,
    "TIME_TO_ROOT_CAUSE": findings.kpis.time_to_root_cause,
    "TIME_TO_RESOLUTION": findings.kpis.time_to_resolution,
    "SLA_IMPACT": findings.kpis.sla_impact,
    "REPEAT_ISSUES": findings.kpis.repeat_issues,
    "OUTSTANDING_ISSUES": findings.kpis.outstanding_issues,
    "UNMONITORED_PROCESSES": findings.kpis.unmonitored_processes,
    "SUMMARY": compose_summary(findings),  # 1-2 sentences, past tense
    "IMPACT": findings.root_cause.text + impact_clause(findings),
    "DETECTION": "`<alert name>` fired at <T0.t_local>.",
    "ROOT_CAUSES": findings.root_cause.text,
    "TRIGGER": findings.trigger.text,
    "RESOLUTION": compose_resolution(findings),
    "ACTION_ITEMS_ROWS": "".join(row_action(ai) for ai in findings.action_items),
    "TIMELINE_ROWS": "".join(row_timeline(t) for t in findings.timeline),
    "WENT_WELL": findings.lessons.went_well,
    "WENT_WRONG": findings.lessons.went_wrong,
    "GOT_LUCKY": findings.lessons.got_lucky,
}
```

#### 3.1 Reference cell formatting

- `JIRA_LINK`:
  - **HiredScore Cloud (HSDEV, etc.):** `<a href="https://hiredscore.atlassian.net/browse/HSDEV-12345">HSDEV-12345</a> — <em>{jira.summary}</em>`.
  - **Workday on-prem (HSOPS, etc.):** `<a href="https://jira2.workday.com/browse/HSOPS-749">HSOPS-749</a> — <em>{jira.summary}</em>`. Pick the base from the actual ticket URL provided by the user; do not assume.
  - If waived, write `<em>(not provided)</em>`.
- `SLACK_LINK`: `<a href="{scope.slack.permalink}">View thread</a> (#{channel_name})`. If only paste was provided, write `<em>(pasted; no permalink)</em>`.
- `EXTRA_LINKS`: comma-separated `<a>` tags from the runbooks file; empty string if none.

#### 3.2 Confluence URL convention (proxy-aware)

The Confluence MCP runs through a local proxy and returns URLs of the form `http://127.0.0.1:3737/...`. **Never embed that localhost URL in any artifact** (page body or user-facing summary).

The real Confluence base for HiredScore is **`https://confluence.workday.com/`** (Atlassian Server, not Atlassian Cloud — there is no `/wiki/spaces/...` path).

| Source | Pattern |
|--------|---------|
| MCP-returned URL | `http://127.0.0.1:3737/pages/viewpage.action?pageId=<id>` |
| MCP-returned URL (display) | `http://127.0.0.1:3737/display/HSDEV/<URL-encoded-title>` |
| **Canonical for hyperlinks** | `https://confluence.workday.com/pages/viewpage.action?pageId=<id>` |
| Display alternative | `https://confluence.workday.com/display/HSDEV/<URL-encoded-title>` |

**Rule:** when you take a `URL` field from an MCP response (`manage_page` create / `get_page_content` / `get_page_metadata`), strip the `http://127.0.0.1:<port>` prefix and replace it with `https://confluence.workday.com`. Use the resulting URL in:

- the References block (`{{JIRA_LINK}}`-equivalent rows for related Confluence pages)
- the KPI "Repeat issues" cell when it links to a prior postmortem
- the final user-facing summary

Do **not** use `https://hiredscore.atlassian.net/wiki/...` for HiredScore Confluence — that is Atlassian Cloud and HiredScore's Confluence is on Workday-hosted Confluence Server.

### Phase 4 — Render the page body

1. Read [`assets/postmortem-template.xhtml`](assets/postmortem-template.xhtml) once.
2. Substitute every scalar placeholder using the `fields` dict from Phase 3. Token-name = dict-key (e.g. `{{ACTION_ITEMS_ROWS}}` ↔ `fields["ACTION_ITEMS_ROWS"]`).
3. Build `ACTION_ITEMS_ROWS` and `TIMELINE_ROWS` by concatenating per-row HTML:

```python
def row_action(ai):
    return (
        f"<tr><td>{ai['item']}</td><td>{ai['type']}</td>"
        f"<td>{ai['date']}</td><td>{ai['owner']}</td><td>{ai['jira']}</td></tr>"
    )


def row_timeline(t):
    return f"<tr><td>{t['time']}</td><td>{t['desc']}</td></tr>"


def render_pointer_items(items):
    return "".join(f"<li>{p}</li>" for p in items)
```

   If `findings.action_items` is empty, emit one blank action row so the page stays editable.
4. If `POINTERS_ITEMS` is `""` (no session pointers), drop the `<p><strong>[Getting Ready ...]</strong></p>` and its `<ul>` block entirely.
5. Write the rendered body to `/tmp/postmortem_body.xhtml`.
6. **Validate:** scan for residual `{{...}}` and any `TODO:` markers; show their list to the user before creating the page. Never push a page with raw `{{PLACEHOLDER}}` tokens.

### Phase 5 — Create the Confluence page

Show the user:

- **Title** (resolved)
- **Parent** (resolved title + ID)
- **References block** (Jira, Slack, runbooks) — the user must visually confirm the Jira key is correct here
- First ~30 lines of `/tmp/postmortem_body.xhtml`
- List of any `TODO:` markers still in the body

Ask once: *"Create this postmortem under `<Parent Title>` (HSDEV)?"*

Only on `yes`, call the **Confluence MCP** `manage_page` tool. The call itself is a JSON object; **`content` is a plain string** holding the raw Confluence storage XHTML — exactly the bytes from `/tmp/postmortem_body.xhtml`, nothing more.

```json
{
  "action": "create",
  "action_data": {
    "title": "<TITLE>",
    "spaceKey": "HSDEV",
    "parentPageId": "3806187400",
    "content": "<h3>References</h3>\n<table>...</table>\n... full body XHTML as a single JSON string ..."
  }
}
```

**Content formatting rules — do not deviate:**

| Rule | Why |
|------|-----|
| `content` is a **JSON string**, not a nested object | The MCP wraps the storage representation itself; passing an object is rejected by schema validation. |
| Do **not** wrap in `{ "representation": "storage", "value": "..." }` | That's the raw REST API shape. The MCP already adds it server-side. |
| Do **not** base64-encode, gzip, or pre-escape the XHTML | The MCP treats `content` as opaque storage-format text. Standard JSON string escaping (`\"`, `\n`, `\\`) is the only transformation needed and JSON serialisers do it for you. |
| Do **not** convert XHTML to Markdown | The MCP `create` action expects Confluence storage format. Markdown would render literally. |
| Read the rendered body straight from disk (`open('/tmp/postmortem_body.xhtml').read()`) and pass it as the `content` string | Round-tripping through any other format risks corrupting `<ac:*>` macros, `&nbsp;`, or table structures. |

**Sanity check before the call:** the value of `content` must start with `<` and end with `>` (or whitespace), contain `<h3>References</h3>` near the top, and contain no `{{...}}` tokens.

Capture the returned `id` and `URL`. On failure (duplicate title, permissions), report the error verbatim and suggest a fix — do not retry blindly. If the failure is `Invalid arguments` / schema validation, re-check the rules above before retrying — the most common cause is having wrapped `content` in an object.

The MCP returns `URL: http://127.0.0.1:<port>/pages/viewpage.action?pageId=<id>` — that is the **proxy** URL and is not shareable. Build the human-facing URL by substituting `https://confluence.workday.com` for the `http://127.0.0.1:<port>` prefix (see §3.2).

Add the label `postmortem` to the new page via `manage_labels` (best-effort; do not block on failure):

```json
{ "action": "add", "action_data": { "pageId": "<NEW_PAGE_ID>", "labelNames": ["postmortem"] } }
```

### Phase 6 — Confirm back to the user

Print the final result. `<CONFLUENCE_URL>` **must** be the canonical `https://confluence.workday.com/pages/viewpage.action?pageId=<id>` form — never the proxy localhost URL the MCP returned (see §3.2):

```text
Confluence page: <CONFLUENCE_URL>
```

This skill does **not** write back to Jira. If the user wants the ticket cross-linked, suggest they paste the Confluence URL into the ticket manually.

### Phase 7 — Optional follow-ups

Offer (single `AskQuestion`, multi-select, all optional):

- Post the new page URL in the original Slack thread (print suggested message text; user pastes it manually — the Slack MCP is read-only via `slack_archive_search`).
- Add extra Confluence labels: year tag, service tag, severity.

### Phase 8 — Clean up temp artifacts

Once the page is created (and any optional follow-ups are done), delete all intermediate files — they hold confidential Slack/Jira content and must not linger in `/tmp`:

```bash
rm -f /tmp/postmortem_scope.json /tmp/postmortem_thread.json \
      /tmp/postmortem_jira.json /tmp/postmortem_runbooks.json \
      /tmp/postmortem_findings.json /tmp/postmortem_body.xhtml
```

Run this cleanup **best-effort even if an earlier phase failed** (e.g. the page was never created), so confidential content never persists on disk.

## Guardrails

- **Never invent** milestones, KPIs, owners, or Jira keys. Cite or leave `TODO:`.
- **Never overwrite** an existing postmortem page (always `create`, never `replace`).
- **Never push** a page that still contains `{{PLACEHOLDER}}` or empty mandatory sections (`SUMMARY`, `IMPACT`, `DETECTION`, `ROOT_CAUSES`, `RESOLUTION`).
- **Never echo** full Slack/Jira content back to the user beyond the structured summary needed for confirmation — treat content as confidential.
- **Never leave** intermediate `/tmp/postmortem_*` files behind — delete them at the end (Phase 8), best-effort even on failure, since they contain confidential Slack/Jira content.
- **Never write** to Jira. The Jira ticket is a read-only evidence source — do not comment, label, transition, or create sub-tasks on it.
- **Never call** `manage_page` with `action: "delete"` (unsupported) or `mode: "replace"` on an existing postmortem.
- **Never search** Confluence for "related", "similar", or "recurring" postmortems, and never browse the postmortems backlog. This skill writes **one** incident's postmortem; it does not perform pattern analysis across past incidents. The only Confluence reads allowed are: (a) `get_page_content` on runbook URLs that appear in the Slack thread or Jira ticket, and (b) the implicit parent-page lookup when `manage_page` creates the new page. Calling `search_confluence` for any reason in this workflow is a guardrail violation.

## Files

| Path | Purpose |
|------|---------|
| [`assets/postmortem-template.xhtml`](assets/postmortem-template.xhtml) | Canonical Confluence **storage XHTML** template (source of truth for the page body) |
| [`assets/postmortem-template.md`](assets/postmortem-template.md) | Human-readable mirror (keep in sync) |
| [`references/slack-extraction.md`](references/slack-extraction.md) | Slack thread retrieval via `slack_archive_search` ES queries |
| [`references/template-mapping.md`](references/template-mapping.md) | Field-by-field mapping from `findings.json` → template placeholders |
| [`references/example.md`](references/example.md) | Worked example from a real HSDEV postmortem (RabbitMQ memory) |

## Notes on the template

The template is modelled on the live HSDEV postmortem _Postmortem: 2026-04-27 - RabbitMQ High Memory Usage (Production-DE-BG)_ (`pageId=4388018234`). Sections, headings, and table shapes mirror that page exactly so new pages render identically. The **References** block at the top is an addition specific to this skill — it surfaces the Jira ticket and Slack thread permalinks so future readers can audit the source evidence without digging through comments. If HSDEV publishes an official postmortem template page, swap `assets/postmortem-template.xhtml` for a verbatim export and keep the same placeholders.
