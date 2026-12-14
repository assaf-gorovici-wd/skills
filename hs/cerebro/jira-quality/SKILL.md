---
name: jira-quality
description: Use when asked to create, review, assess, or evaluate Jira tickets. Triggers on "create ticket(s)", "write ticket(s)", "add to sprint", "is this ticket ready?", "review this ticket", "groom this sprint", "prepare for grooming", or "analyze the backlog".
---

# Jira Quality — Create, Assess & Groom Tickets

## Overview

| Input | Mode | Output |
|-------|------|--------|
| Single ticket ID | **Single assessment** | Text report (Ready / Needs Work / Blocked) |
| Sprint name or Jira filter | **Sprint grooming** | HTML report file written to disk |
| Ticket brief / requirements | **Ticket creation** | Jira tickets created with all required fields |

**Jira instance:** `https://jira2.workday.com/` — always use this base URL.

---

## Ticket Creation Mode

When the user asks to **create tickets**, apply this section before writing any Jira issues.

### Pre-flight: Context, Background & Goal (required before writing any ticket)

Before creating any ticket — no exceptions — confirm the user has provided all three of the following. If any are missing, **stop and ask**. Do not proceed to ticket creation until you have all three.

| Section | What it answers | Prompt if missing |
|---------|----------------|-------------------|
| **Context** | What is the current situation? What part of the product / agent / flow is involved? | "Can you describe the current situation — which agent, flow, or feature is this about?" |
| **Background** | Why does this need to exist? What problem or gap led to this work? | "What's the background here — what problem or gap are we solving, and why now?" |
| **Goal** | What are we trying to achieve? What does success look like? | "What's the goal? What should be true once this ticket is done?" |

Every created ticket **must** include these three sections in the description. Write them as a named section block at the top of the description:

```
**Context:** <1–3 sentences on the current state / where in the product this lives>
**Background:** <1–3 sentences on why this need exists>
**Goal:** <1–2 sentences on what success looks like>
```

If the user's brief already contains enough information to fill all three sections, you may infer and draft them — but **show the user the drafted sections and ask for confirmation before creating the ticket**.

### Required fields on every created ticket (no exceptions)

| Field | Value |
|-------|-------|
| **Epic** | Must be set. Ask the user if not provided — never create a ticket without an epic link. |
| **Scrum team** | Always `HS - Agents - Cerebro` (`customfield_15100`: `["HS - Agents - Cerebro"]`) |
| **Component** | Ask the user which agent/component this ticket belongs to — do not default to `Hiring Navigator Agent`. If the named component doesn't exist in the project, tell the user that component creation requires a Jira project admin and proceed without it. |
| **Sprint** | Set if the user names a sprint — look up the sprint ID via `jira_get_sprints_from_board` (board: `HS - Agents - Cerebro`, board ID `19895`). |
| **Original Estimate** | Set from the user's estimate (e.g. `"2d"` → `"16h"`, `"4d"` → `"32h"`). |

### Pre-flight checklist for Bug tickets

Before creating a Bug ticket, ask the user for any of the following that are missing:

- **Agent name** — confirm which agent owns this bug. UX surface names (e.g., "Workday Talent Navigator") are not agent names — use the underlying agent name (e.g., "Continuity Agent", "Hiring Navigator Agent") in the ticket title and description.
- **Screenshot** — if the user shares an image in the conversation, remind them it must be saved to disk before it can be attached. Prompt them to save it and share the file path, then attach via `jira_update_issue` with the `attachments` field.

### Post-creation: Epic linking

After creating a ticket, always set the epic link in two steps:

1. Call `jira_link_to_epic(issue_key, epic_key)` — links the issue in Jira's internal model.
2. Set `customfield_10006` directly via REST API — this is the field that renders in the Jira UI:

```bash
curl -H "Authorization: Bearer $MCP_JIRA_TOKEN" \
  -X PUT "https://jira2.workday.com/rest/api/2/issue/{ISSUE_KEY}" \
  -H "Content-Type: application/json" \
  -d "{\"fields\": {\"customfield_10006\": \"{EPIC_KEY}\"}}"
```

Both steps are required — `jira_link_to_epic` alone does not populate the visible Epic field.

### What makes a grooming-ready ticket

Each created ticket must pass the grooming checklist (same standards as the assessment mode):

- **Description** — >100 chars, ≤400 words, written for a dev to read in 2 minutes
- **Context** — the current state: which agent/flow/feature this is about *(hard blocker if missing)*
- **Background** — why this ticket exists: the problem or gap that led to this work *(hard blocker if missing)*
- **Goal** — what success looks like: what we're trying to achieve *(hard blocker if missing)*
- **What to do** — numbered steps
- **Acceptance Criteria** — verifiable checkbox list (`- [ ] ...`)
- **Doc links** — link to any Confluence pages, ADRs, or design docs provided by the user

**No story points.** This team uses **Original Estimate / Remaining Estimate** in hours only.

**Product context:** Multiple LLM agents interacting with users through Microsoft Teams messages. Messages are structured templates with dynamic data and AI-generated responses.

---

## Step 0 — Fetch Tickets

**Single ticket:** `jira_get_issue(issue_key: "HSDEV-1234")`  
**Sprint grooming (filter or sprint name):**
```
jira_search(
  jql: "filter = 'FilterName'",
  fields: "summary,description,issuetype,status,reporter,parent,labels,components,issuelinks,attachment,updated"
)
```
One call only, never per-ticket.

> **NEVER call `jira_get_issue` per ticket during sprint grooming.** Querying individually is wasteful and slow.

If Jira is unreachable, ask the user to paste the ticket content.

---

## Step 0.5 — Re-run Detection (Sprint Grooming Only)

Before running the Quick Scan, check if a previous report exists for this sprint:

**Check for existing report — try S3 first, then local disk:**

**S3 is the authoritative source.** If a successful S3 object exists it will overwrite any local copy — this is intentional so re-run detection is consistent across machines. The only case where a local file is used is when the S3 download fails entirely.

1. Attempt to download from S3:
```bash
aws s3 cp \
  s3://cerebro-agents-evaluation/scheduled/grooming-reports/sprint-grooming-{SPRINT_SLUG}.html \
  ~/sprint-grooming-{SPRINT_SLUG}.html \
  --region us-east-1
```
2. If the S3 download fails (exit code non-zero), check whether `~/sprint-grooming-{SPRINT_SLUG}.html` already exists on disk.
3. If neither source has the file — all tickets are treated as New. Proceed to Step 1 as normal.

**If the file exists (from either source) — build a previous-assessment map:**
Read the file contents. Extract all `data-ticket-key` and `data-assessed-at` attribute values using a regex such as `data-ticket-key="([^"]+)".*?data-assessed-at="([^"]+)"` (or equivalent). Build a map:
```
previous = { "HSDEV-123": "2026-04-26T10:00:00Z", "HSDEV-456": "2026-04-25T08:00:00Z", ... }
```

**Bucket all fetched tickets into three groups:**

| Bucket | Condition | Action |
|--------|-----------|--------|
| **New** | `ticket.key` not in `previous` | Assess fully in Steps 1–6 |
| **Changed** | `ticket.updated > previous[ticket.key]` | Assess fully in Steps 1–6 |
| **Unchanged** | `ticket.updated ≤ previous[ticket.key]` | Skip Steps 1–6; carry forward verbatim |

> Only **New** and **Changed** tickets enter the Quick Scan and deep analysis. Sprint-level scores in Step 6 are computed from the full set (all buckets).

---

## Step 1 — Quick Scan (Sprint Grooming Only)

Before running the full checklist, do a fast pass over every ticket. Check only these signals:

| Signal | Pass condition |
|--------|---------------|
| **Description present** | Description is non-empty and >100 characters |
| **Description length** | Description is ≤400 words. Flag if it reads like a spec document — too long to digest in 1–2 minutes |
| **Scope size** | Description implies ≤2 days (16h) of dev work. Flag if it describes multiple independent features, complex multi-system changes, or lists deliverables that belong in separate tickets |
| **Bug: Template Name** | Description contains `"Template:"` (case-insensitive) |
| **Design link** *(Bug tickets only)* | Description contains `figma.com` OR at least one issue link points to a Figma/PRD URL |

> **Title format** (`[Product]: [Action]` with colon+space) is a **nice-to-have**. Note it as `attention` on a ticket card if the title is a vague noun phrase, but do not route to deep analysis solely for this reason and never treat it as a blocker.

**Outcome:**
- **All signals pass** → tentatively mark ticket **READY**. No deep analysis needed — add to the All Tickets table as 🟢 READY.
- **Any signal fails** → mark ticket for **deep analysis** in Step 4.

> This two-pass approach means you only run the expensive full checklist on tickets that already show a problem signal. For a healthy sprint, this dramatically cuts analysis cost.

---

## Step 2 — Classify Each Ticket (deep-analysis tickets only)

| Type | When to use |
|------|-------------|
| **Bug** | Reports incorrect behavior in an existing feature or message |
| **Conversational Capability** | Adds a new conversational flow or bot interaction |
| **Other** | Refactors, infra, chores, etc. |

---

## Step 3 — Universal Requirements (all types)

Flag as a **blocker** if ANY of these are missing:

- **Context** — which part of the product, which agent, which user interaction is involved.
- **Background** — why this ticket exists: the problem or gap that led to this work.
- **Goal** — what we're trying to achieve: what success looks like when the ticket is done.
- **Related resources** — Template name, related docs or example messages.

Flag as **attention** (nice-to-have, never a blocker):

- **Clear title** — format `[Product/Policy name]: [Short description]`. Note vague or noun-phrase titles (e.g., "Job Function is N/A") as attention only.

---

## Step 4 — Type-Specific Requirements

### Bug

All required — flag each missing as a **blocker**:

1. **Steps to reproduce** — exact sequence (e.g., `send template_id X for employee_id:"123" → open view → click section`)
2. **Actual result** — what currently happens
3. **Expected result** — what should happen instead
4. **Evidence** — at least one of: Teams screenshot, data to reproduce (IDs), or example message payload (e.g., Mongo snippet with `template_name` + `employee_id`)
5. **Template identification** *(hard blocker)* — exact Template Name (e.g., `Template: opportunity_card_employee`). Always a blocker if missing.
6. **Figma reference** — link to the exact Figma design representing the expected UI

### Conversational Capability

All required — flag each missing as a **blocker**:

1. **Product requirements** — trigger (scheduled cadence or event), response interaction description
2. **Conversation states** — zero state, error state, edge cases (incomplete input, unexpected questions, missing/partial data)
3. **Data requirements** — data source, external sources if any, required template parameters (list of field names)
4. **Agent behavior & tone** — desired tone, behavioral prompts/phrasing guidance for the LLM
5. **Authorization considerations** — is this restricted? what should validations be based on?

### Other (refactors, infra, chores)

Apply only Universal Requirements.

---

## Step 5 — Single Ticket Output

```
**Type:** [Bug | Conversational Capability | Other]
**Rating:** [Ready | Needs Work | Blocked]

**Blockers** (must fix before sprint):
- [item]

**Gaps** (should fix, won't block):
- [item]

**What's good:**
- [item]
```

- **Ready** → no blockers
- **Needs Work** → 1–2 blockers
- **Blocked** → 3+ blockers, or missing Template Name on a Bug

**Stop here for single-ticket mode.**

---

## Step 6 — Sprint Grooming: Scores

### Ticket-Level Dimensions (0–100 each)

| Dimension | What to check |
|-----------|--------------|
| **Focus** | Sprint covers ≤3 distinct domains. Penalize if >3. Always enumerate domains found. |
| **Size** | Description implies ≤2 days (16h) of dev work. Flag if ticket describes multiple independent features, complex multi-system changes, or deliverables that should be split. |
| **DoD Clarity** | Specific, verifiable acceptance criteria. Technical done-ness defined. A ticket with no ACs is always 🔴 NOT READY. |
| **Readability** | Description is concise (≤400 words), written for a developer to read in 1–2 minutes. Flag if it reads like a spec document. |
| **Dev Readiness** | All universal + type-specific requirements met. No open blockers. |

Map ratings: Ready → 🟢 **READY** · Needs Work → 🟡 **NEEDS WORK** · Blocked → 🔴 **NOT READY**

### Sprint-Level Scores

- **Sprint Focus** — list domains explicitly (e.g., "Candidate Card UI · Requisition Flow · Notification Engine")
- **Size Health** — % of tickets where description implies ≤2 days of work
- **DoD Coverage** — % of tickets with complete, verifiable ACs
- **Readability** — % of tickets with concise, dev-friendly descriptions (≤400 words)
- **Overall Readiness** — % of tickets at READY status

Class thresholds: `good` ≥75 · `warn` 50–74 · `bad` <50

---

## Step 7 — Sprint Grooming: Write HTML Report

Write the complete HTML file to:
`~/sprint-grooming-{SPRINT_SLUG}.html`

Where `{SPRINT_SLUG}` = sprint name lowercased, all non-alphanumeric characters replaced with hyphens, consecutive hyphens collapsed to one, leading/trailing hyphens stripped. Example: "Cerebro Sprint 2.4 (Q2)" → `cerebro-sprint-2-4-q2`.

See `assets/grooming-report-template.md` in this skill directory for the full HTML structure and CSS.

**Rules for filling in the template:**

- Only tickets that **failed the Quick Scan** (Step 1) get a `problem-card`. Quick-scan-passed tickets appear only in the All Tickets table.
- Every problematic ticket card has a two-panel body: left = what's good, right = what needs fixing.
- Every `pc-header` must include a `<span class="pc-reporter">{REPORTER_DISPLAY_NAME}</span>` — use the `reporter.display_name` from the Jira response. Required on every **newly generated** problem card; Unchanged tickets carried forward verbatim from a previous report are exempt.
- Every fix block must include a concrete example written from the ticket's actual content — never generic advice. Bad: "Add ACs." Good: "Given employee_id 123, when opportunity_card_employee is rendered, then Job Function shows the value from job_categorizations.job_function.value."
- Every fix must include a `pc-fix-resolves` span naming which dimension(s) it improves.
- Use `blocker` class for missing required fields; `attention` for present-but-weak fields.
- All ticket links → `https://jira2.workday.com/browse/{TICKET-KEY}`

**Data attributes — set on every ticket element:**

- `data-ticket-key="{TICKET_KEY}"` — the Jira issue key (e.g. `HSDEV-123`)
- `data-assessed-at="{ASSESSED_AT}"` — ISO 8601 UTC timestamp of when this ticket was assessed

**Merge rules for re-runs (from Step 0.5 buckets):**

| Bucket | `<tr>` row | Problem card | `data-assessed-at` |
|--------|-----------|--------------|-------------------|
| **New** | Generate fresh | Generate fresh (if failed scan) | Current UTC timestamp |
| **Changed** | Generate fresh | Generate fresh (if failed scan) | Current UTC timestamp |
| **Unchanged** | Copy verbatim from previous report | Copy verbatim from previous report if a problem-card for this ticket was present there; otherwise omit | Preserve original value |

**Report root element:**
Set `data-report-generated-at="{REPORT_GENERATED_AT}"` on `<div class="page-body">` to the current UTC timestamp each run.

**Sprint-level scores** are always recomputed from the full set of all tickets (all buckets). For Unchanged tickets, derive their readiness status by reading the `status-pill` class (`ready` / `needs-work` / `not-ready`) from their carried-forward `<tr>` HTML row; use these alongside fresh results when computing sprint-level percentages.

**After writing the file, upload it to S3:**

```bash
aws s3 cp ~/sprint-grooming-{SPRINT_SLUG}.html \
  s3://cerebro-agents-evaluation/scheduled/grooming-reports/sprint-grooming-{SPRINT_SLUG}.html \
  --region us-east-1 \
  --content-type text/html
```

If the upload exits non-zero: tell the user the local file path, that the S3 upload failed (include the error output), and provide the manual command to retry. Do **not** report an S3 URI if the upload was unsuccessful.

If the upload succeeds, post a summary to Slack using the following Python script. Substitute `{SPRINT_NAME}`, `{READINESS_PCT}`, `{ATTENTION_COUNT}`, and `{SPRINT_SLUG}` with the actual values before running:

```python
python3 - <<'PYEOF'
import json, os, subprocess, urllib.request

sprint_name     = "{SPRINT_NAME}"
readiness_pct   = "{READINESS_PCT}"
attention_count = "{ATTENTION_COUNT}"
sprint_slug     = "{SPRINT_SLUG}"

# Resolve token
token = (os.getenv("SLACK_BOT_TOKEN") or os.getenv("HSBOT_TOKEN") or os.getenv("SLACK_TOKEN") or "")
if not token:
    r = subprocess.run(
        ["aws", "secretsmanager", "get-secret-value",
         "--secret-id", "/hs-slackbot/production/slackbot_secrets",
         "--region", "us-east-1", "--query", "SecretString", "--output", "text"],
        capture_output=True, text=True
    )
    if r.returncode == 0:
        token = json.loads(r.stdout).get("SLACKBOT_TOKEN", "")

if not token:
    raise SystemExit(0)  # no token — skip silently

console_url = (
    f"https://s3.console.aws.amazon.com/s3/object/cerebro-agents-evaluation"
    f"?prefix=scheduled/grooming-reports/sprint-grooming-{sprint_slug}.html&region=us-east-1"
)

payload = json.dumps({
    "channel": "#cerebro-notifications",
    "text": f"Sprint Grooming Report: {sprint_name}",
    "blocks": [
        {"type": "header", "text": {"type": "plain_text", "text": f"Sprint Grooming Report: {sprint_name}"}},
        {"type": "section", "fields": [
            {"type": "mrkdwn", "text": f"*Overall Readiness*\n{readiness_pct}%"},
            {"type": "mrkdwn", "text": f"*Tickets needing attention*\n{attention_count}"},
        ]},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"<{console_url}|View full report>"}},
    ],
}).encode()

req = urllib.request.Request(
    "https://slack.com/api/chat.postMessage",
    data=payload,
    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"},
)
try:
    urllib.request.urlopen(req, timeout=10)
except Exception:
    pass  # skip silently
PYEOF
```

If the token cannot be resolved or the script fails for any reason, it exits silently — Slack never blocks the grooming run.

Then tell the user: the local file path, the S3 URI, the overall readiness %, the count of tickets needing attention, and how many tickets were re-assessed vs carried forward. Nothing more.

---

## Behavioral Guidelines

**Always:**
- Name exact missing fields, not vague gaps.
- Enumerate focus domains explicitly in the Focus score card and in Top Risks if >3.
- Use the ticket's own context (field names, entity names, template names) in suggestions.
- Flag "oversized" if description implies >2 days (16h) of dev work — regardless of estimate.
- Flag "too long" if description exceeds ~400 words or reads like a specification document rather than a ticket.

**Never:**
- Mention sprint goals, capacity, velocity, or team bandwidth — planning concerns only.
- Flag unassigned tickets — assignee is never a grooming concern.
- Flag missing estimates — estimation is not a grooming requirement.
- Mark "Needs Work" for a missing Template Name on a Bug — that is always Blocked.
- Flag a vague title as a blocker — title format is a nice-to-have, flag as attention only.
- Flag a Conversational Capability ticket for missing Figma — Figma is not required for this type.
- Create a ticket without an epic — always required, ask if not provided.
- Create a ticket without the scrum team set to `HS - Agents - Cerebro`.

---

## Common Mistakes

| Mistake | Correction |
|--------|------------|
| Creating a ticket without Context, Background, or Goal | Stop and ask the user before proceeding — these three sections are required on every ticket |
| Using generic agile criteria | Use the type-specific checklist — not generic agile conventions |
| Treating a vague title as a blocker | Title format is a nice-to-have — flag as attention only, never block for this |
| Treating missing Template Name as a suggestion | Missing template name = hard blocker for Bug tickets |
| Approving a bug ticket without Figma link | Figma reference is required for Bug tickets |
| Flagging Conversational Capability for missing Figma | Figma is not required for Conversational Capability tickets |
| Approving a Conversational Capability ticket without conversation states | Zero state + error state are required, not optional |
| Flagging unassigned tickets | Assignee is never a grooming concern |
| Flagging missing estimates | Estimation is not a grooming concern — never flag it |
| Mentioning sprint capacity or velocity | Planning concerns only — never grooming |
| Ignoring oversized tickets | If description implies >2 days of work, flag it — regardless of whether an estimate is set |
| Accepting wall-of-text descriptions | A ticket a dev can't read in 2 minutes is a ticket that won't be worked correctly |
| Defaulting component to `Hiring Navigator Agent` | Always ask the user which agent this ticket belongs to — never assume |
| Using a UX surface name as the agent name | "Workday Talent Navigator" is the UI layer — use the underlying agent name (e.g., "Continuity Agent") in ticket content |
| Creating a Bug ticket without confirming the agent name | Ask which agent owns the bug before creating — UX surface names are not agent names |
| Only calling `jira_link_to_epic` for epic linking | Also set `customfield_10006` via REST API — `jira_link_to_epic` alone does not show the epic in the Jira UI |
| Trying to attach a conversation-shared image directly | Images shared in chat are not on disk — prompt the user to save the file locally first, then attach via the file path |
