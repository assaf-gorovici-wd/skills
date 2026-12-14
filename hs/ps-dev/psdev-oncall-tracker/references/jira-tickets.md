# Jira tickets (on-demand, deduplicated)

**Never** create Jira tickets during the scan. The user chooses which rows to ticket via the canvas **Create ticket** button (or an explicit chat request for that fingerprint).

## Fixed targets

| Target | Value | How to set |
|--------|-------|------------|
| **Project** | `HSDLV` | `createNewJiraTicket` `projectKey` |
| **Board** | `15094` | Agile REST after create (if needed) |
| **Sprint** | `LaunchCraft implementation` | `setJiraTicketField` → `sprint` |
| **Scrum team** | `HS - PS - Dev` | `setJiraTicketField` → `scrumTeam` |
| **Epic** | `HSDLV-55705` (PSDEV On-call) | `setJiraTicketField` → `epicLink`; **verify** with `getTicketDetails` |
| **Browse URL** | `https://jira2.workday.com/browse/{KEY}` | — |

**Epic, sprint, and scrum team are Jira fields — not description text.** Set all three with `setJiraTicketField` after creation. **Ticket creation is incomplete until epic is verified** (see **Epic verification** below). Do not put epic, sprint, or team in the Summary, Related context, or any description section.

**Epic Link (`epicLink`):** Jira MCP alias for the **Epic Link** field on `HSDLV` Task/Bug tickets. Value is the epic issue key (`HSDLV-55705`), not the epic display name. After setting, always read back `epicLink` via `getTicketDetails` — do not assume the set call succeeded.

## Issue fingerprint (required for dedup)

Each tracked issue gets a stable **fingerprint** so future runs can find an existing open ticket.

**Format:**

```
oncall-integration:{account}:{env}:{region}:{service}:{categorySlug}:{errorSlug}
```

| Segment | Rules |
|---------|--------|
| `account` | Account id (lowercase, as in namespace) |
| `env` | `production` or `preprod` |
| `region` | `us` or `eu` |
| `service` | `hs_export` \| `squid` \| `hs_workflows` \| `ats_actions` |
| `categorySlug` | Category lowercased, spaces → hyphens |
| `errorSlug` | Primary exception, lowercased, max 40 chars, `[a-z0-9-]` only |

**Example:** `oncall-integration:utah:production:us:ats_actions:connector-error:unsafe-score-update`

## Ticket description (investigation-ready, readable)

The **description** is markdown for investigators only. Keep it scannable: short paragraphs, tables, bullet lists. Fill every section from scan data.

**Do not include in the description:**

- “User confirmed …” / canvas / copy-paste workflow
- Epic link, sprint name, or scrum team (those are Jira attributes)
- Board id or project key (obvious from the ticket)

**Use this structure** (markdown for `createNewJiraTicket`):

```markdown
## PS Dev oncall tracker

**Fingerprint:** `oncall-integration:account:env:region:service:category:error`

### Summary

{One short paragraph: what fails, which account/env, and impact.}

### Evidence

| Field | Value |
|-------|-------|
| Account | {account} |
| Environment | {production \| preprod} |
| Region | {us \| eu} |
| Groundcover backend | {backend id} |
| Service | {service} |
| Category | {category} |
| Severity | {severity} |
| Error count (24h) | {count} |
| Scan window | Last 24h |
| Persistent | {Yes \| No} |
| Live client | {Yes \| No} |
| Investigate | {Yes \| Monitor \| No} |

### Error detail

- **Symptom:** {error summary}
- **Exception:** {class or event type}
- **Sample message:** `{one log line}`
- **Pattern:** {24h continuous \| sporadic \| …}

### Where to look

- **Namespace:** `integration-{account}-{env}`
- **Workload:** `{account}-{service}-*`
- **Groundcover:** `namespace:… workload:… level:error`
- **Pipeline stage:** {which stage fails; note upstream/downstream}

### Investigation steps

1. Confirm volume in Groundcover for the scan window.
2. Pull 3–5 sample logs (`external_id`, `task_id`, `hs_correlation_id` if present).
3. Check account settings, adaptation config, and recent deploys.
4. Classify: transient vs persistent; config vs data vs infrastructure.
5. For production live clients, assess customer impact and backlog.

### Related context

- {Cross-cutting pattern from scan, if any}
- {Related fingerprints on other services for same account, if any}
- {Existing ticket link only if dedup matched}
```

**Summary** (ticket title only):

```
[{account}] {service} - {category}: {brief_description}
```

## Before building the canvas — find existing tickets

When **Jira MCP** is available, run **one** search per scan **before** writing the canvas:

```jql
project = HSDLV AND description ~ "oncall-integration:" ORDER BY updated DESC
```

Prefer the **most recently updated** ticket whose description contains the **exact** fingerprint. Include closed tickets so the canvas can show link + status (e.g. `Done`) and avoid duplicate creates.

For each row’s exact fingerprint in the description:

1. Set `jiraKey` to the ticket key (e.g. `HSDLV-55711`).
2. Set `jiraStatus` to the ticket **status** from Jira (e.g. `Open`, `In Progress`, `Done`) — use the `Status` field from `searchJiraTickets` results, or `getTicketDetails` if needed.

Canvas **Jira** column shows the link and status (no create button). If status is closed (`Done`, `Resolved`, `Closed`, `Cancelled`), still show link + status so the oncaller sees the ticket is not active.

## Creating a ticket (user-initiated only)

Create **only** when the user pastes the create phrase or asks for a specific fingerprint. **Do not** bulk-create for every “Investigate: Yes” row.

### Steps

1. **`searchJiraTickets`** — same fingerprint (include closed tickets in search if no open match); if found, record `jiraKey` + `jiraStatus` and stop.

2. **`createNewJiraTicket`**
   - `projectKey`: `HSDLV`
   - `summary`: per template above
   - `description`: per **Ticket description** (no epic/sprint/team, no user-confirmed line)
   - `issueType`: `Bug` for production failures; `Task` for preprod/ops (use judgment)
   - `components`: ask if unknown — do not guess

3. **`setJiraTicketField`** on the new key (required — all three):
   - `epicLink` → `HSDLV-55705`
   - `sprint` → `LaunchCraft implementation`
   - `scrumTeam` → `HS - PS - Dev`

4. **Epic verification (blocking)** — do **not** return success or update the canvas until epic is confirmed:
   1. **`getTicketDetails`** on the new key; confirm `epicLink` is `HSDLV-55705`.
   2. If missing: **`setJiraTicketField`** → `epicLink` → `HSDLV-55705`, then **`getTicketDetails`** again.
   3. If still missing after retry: tell the user epic assignment failed; do **not** mark the row as created. Include the ticket link so they can set epic manually.

5. **Board 15094** — add via Agile REST if the issue is not on the board.

6. Return `[KEY](https://jira2.workday.com/browse/KEY)` and note metadata applied (epic, sprint, scrum team).

7. **Update canvas** — set `jiraKey` and `jiraStatus` on the matching row in `psdev-oncall-tracker.canvas.tsx` (only after step 4 passes).

## Canvas — Issue Tracker

| `jiraKey` | `jiraStatus` | UI |
|-----------|--------------|-----|
| Set | Set | Link + status text (e.g. `HSDLV-55711` · Open) |
| `null` | `null` | **Create ticket** → copy popup |

### Copy popup flow

1. **Create ticket** → modal with agent instructions + **Copy to clipboard**
2. User pastes in chat (or says “create ticket” with `lastPromptedFingerprint` in sidecar)
3. Agent creates ticket per steps above

**Prompt template** (clipboard / chat — keep minimal):

```
Create psdev oncall Jira ticket for fingerprint: {fingerprint}
Epic HSDLV-55705 (PSDEV On-call) must be set and verified before reporting success.
```

Do **not** add sprint, board, or formatting instructions beyond the epic line above. The agent follows **this skill** (`references/jira-tickets.md`) for description layout, Jira fields, epic verification, and canvas `jiraKey` update.

### Agent behavior (when user pastes the line above)

1. Parse fingerprint from the message or `lastPromptedFingerprint` in the canvas sidecar.
2. Read **this file** for fixed targets, description template, and creation steps.
3. Load row data from `psdev-oncall-tracker.canvas.tsx` `issues` (or scan context).
4. `searchJiraTickets` → dedup; then `createNewJiraTicket` + `setJiraTicketField` (epic, sprint, scrum team) + **epic verification** + board **15094** if needed.
5. Update canvas `jiraKey` and `jiraStatus` for that fingerprint only after epic verification passes (status from `getTicketDetails`).
