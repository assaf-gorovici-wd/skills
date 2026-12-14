# Triage and report

## Incident grouping (mandatory)

**One incident per client/account** for the same alert family. Never collapse different accounts into one incident.

Derive **incident key** from alert type + account:

| Alert family | Key |
|--------------|-----|
| Pod OOM | `(OOM, account, env)` — account from pod prefix (`anglicare-hs-export…` → `anglicare`) or namespace `integration-{account}-preprod` |
| Success rate | `(Success Rate, account_id, env, task_prefix)` |
| Queue high load | `(Queue load, account, env)` — account from alert name suffix `… for {account}` |
| Other VM alerts | `(alertname, account, env)` |

`#not_live_clients_errors`: group by exception type + account when extractable from text; each distinct error line may be its own incident if account differs.

## Jira category (`jira_category`)

Assign each incident a **`jira_category`** for post-report multi-select filtering:

| Condition | `jira_category` | Jira option label |
|-----------|-----------------|-------------------|
| Pod OOM / memory alert | `oom` | OOM |
| Success rate / error_spike / long_error_interval | `rate` | Success rate |
| High load on queue / backlog | `queue` | Queue load |
| Sync delay, export/sync failure in alert name or task | `sync` | Sync / export |
| `#not_live_clients_errors` or plain-text API/auth/config errors | `client_error` | Client errors |
| Else | `other` | Other |

Store `jira_category` on each incident during triage. Phase 4a Jira options = unique **Jira ticket keys** among unresolved incidents only (deduplicated within the run and extracted directly from **Open now** after the report is printed as specified in [jira-create.md](references/jira-create.md)).

## Jira ticket keys (Phase 4 create — dedupe within run)

| `jira_category` | One Jira ticket per |
|-----------------|---------------------|
| `oom` | **`(OOM, account)`** — merge all open OOM for that account (all envs/pods) |
| Other types | **Triage incident key** — e.g. `(Sync / export, account, env)`; four sync messages for same client+family → **one** ticket |

See [jira-create.md](jira-create.md).

## FIRING / RESOLVED

- Track events chronologically per incident key.
- **Open** = last event is `FIRING` with no later `RESOLVED`.
- **Resolved** = last event is `RESOLVED`.
- **Flapping** = 2+ `FIRING` events in window (note in Watch even if currently resolved).
- **Duration open:** first `FIRING` → now (or last event) if open.
- **Time to resolve:** first `FIRING` → last `RESOLVED`.

Parse state from `attachments.fallback`: `[FIRING:N]` or `[RESOLVED]`.

## Priority (for ordering open items and Watch)

1. **OOM** (customer-facing — pod killed)
2. **Customer-facing** — success rate, queue load, export/sync failures
3. **Other** warnings

Within tier: **production** before **preprod**; still list all.

## Checkpoint report sections

```markdown
# psdev-oncall — checkpoint

**Window:** {local start}–{local end} · checked {local now}
**Channels:** {selected list}
**OnCall:** {roster line}

## Verdict
{one line — All clear / N open}

## Open now
{table or (none) — links only here}

## Watch
{flapping or recently resolved worth noting}

## Channels
| Channel | Open | Resolved | Notable |
(unselected channels: "—" / "not selected")

## Handoff
{one short paragraph}
```

## Full picture additions

After Handoff, add:

```markdown
## Resolved (full picture)
| Incident | Type | Account | Env | First seen | Resolved in | Flaps | Summary |
```

Apply compact cap if Q4 = yes.

## Report rules

- **Print order (strict):** (1) Setup before report. (2) Fetch/triage silent. (3) **Full report**. (4) Jira guard + questions + create + links ([jira-create.md](jira-create.md)). (5) Investigate `AskQuestion`. (6) Copy-paste if picked. Never Jira/Investigate before (3). Do **not** run `hs-investigate-alert` in this chat.
- Do **not** mention internal flow (Q4 skipped, post-report skipped, etc.).
- **Open** / **Resolved** = **incident** counts (per client/account), not Slack message counts.
- If any channel hit the internal fetch cap ([fetch-queries.md](fetch-queries.md)), say so in **Handoff** only (which channels; suggest shorter window or higher Q5 cap) — do **not** show raw message fetch counts in the report.
- Unresolved rows include Slack permalink + Alertmanager/Groundcover/Grafana links.

