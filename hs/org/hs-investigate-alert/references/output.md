# Output

**Style:** simple and precise — prefer **markdown tables** over long prose. Every claim must link to its source with a clickable URL. Do not repeat the full alert payload as narrative when a table suffices.

**Timezones:** all times shown to the user must be in the user's **local timezone**. Detect it by running:
```bash
readlink /etc/localtime | sed 's#.*/zoneinfo/##'
```
Once known, convert every timestamp in the report to that timezone and include the timezone abbreviation on each time value (e.g. `08:45 IDT`, `14:32 EDT`). Internal evidence URLs (Groundcover, Grafana) always use UTC or epoch — do not convert those.

**What not to include (unless explicitly requested):**
If it's the output to the reviewer agent, feel free to add those, but if it's to the final output written to the user, don't add those:

- Do not mention hypotheses that were considered and ruled out. The user wants the answer, not the investigation log.
- Do not explain what paths, repos, or metrics you checked and found nothing in. Absence of findings is not a finding worth reporting.
- Do not include events in the causal chain or timeline that are not part of the final root cause — irrelevant commits, unrelated metric spikes, and dead ends belong in the investigator's scratch space, not in the report.

## Root cause confidence gate

Before writing the report, verify:

- Symptom appears in metrics/logs/traces (or Sentry) for the window.
- If relevant: Signature maps to a **specific** code path (and cross-repo handoff if relevant).
- Alternatives were considered.

If after exhausting all investigation steps you still cannot name the failure mechanism: state **root cause inconclusive** — do **not** invent one. Do **not** tell the user to "query Groundcover more" as remediation; optional non-Groundcover follow-ups (partner ticket, product owner, reproduce in lower env) are allowed.

**Status:** `confirmed` | `likely` | `inconclusive`
**Confidence:** always written as `X out of 5 — <meaning>` using the Reviewer's score and its corresponding label:

| Score | Meaning |
|-------|---------|
| 5 out of 5 | Direct evidence; tight timeline; alternatives ruled out |
| 4 out of 5 | Good evidence; minor gaps; alternatives unlikely |
| 3 out of 5 | Plausible but circumstantial; one or two gaps remain |
| 2 out of 5 | Weak evidence; significant gaps or a credible competing hypothesis |
| 1 out of 5 | Speculative; evidence is absent or contradicts the proposed cause |

## Report sections

### 1) Alert context (table)

Single summary table. Include only fields that add context **beyond what the alert message already states** — do not repeat information the user can already read in the alert. Always include the alert name as the first row.

The **second row must always be Confidence** — the value must be **bold**.

Fill **Total failures** from logs/patterns/counts in the analysis window (or state `unknown` if not derivable). **Task IDs** = one or two representative IDs for follow-up.

Example:

| Field | Value |
|-------|-------|
| Alert | Low Success Rate on hs_export - long_error_interval - critical |
| **Confidence** | **5 out of 5 — Direct evidence; tight timeline; alternatives ruled out** |
| Account | ramla |
| Task | ramla_hs_export_worker.vms.req.export_entities_by_id |
| Window | 2026-03-23 08:30–10:30 UTC |
| Workload / namespace | ramla-hs-export-vms-vndly-default · integration-ramla-production-bg |
| Total failures | *xx* |
| Task IDs | `33211e1b-…`, parent `39a348cd-…` |

Omit any column whose value is already visible in the alert message the user shared. Adjust columns as needed for the incident.

### 2) Root cause

**Status:** `confirmed` | `likely` | `inconclusive` — one or two sentences + **confidence** written as `X out of 5 — <meaning>` (from the Reviewer Subagent, using the same label from the table above).

The root cause **must** answer both "what broke" and "why now" (see the [Root cause depth check](../SKILL.md#phase-4--synthesis) in Phase 4). Include the **complete causal chain** — from trigger → mechanism → alert. If a pre-existing misconfiguration was exposed by a recent change, explain both.

### 3) Proof of root cause

Write this section as a **short, flowing narrative** — two to four paragraphs that walk the reader through the evidence and leave them convinced. Do not use bullet points or numbered lists here. Write as if you are explaining this to a senior engineer who is sceptical and needs to be persuaded, not just informed.

Every factual claim must carry an inline hyperlink so the reader can verify it without leaving the report. Weave the links naturally into the prose — `[23 timeout errors starting at 08:41 UTC](https://app.groundcover.com/...)` — rather than appending them as footnotes.

**The evidence must be causative, not correlative.** Timing overlap alone is not proof. Each link must show *how* the failure mechanism produces the symptom — a log line at the exact onset, a code diff that removed the safety net, a metric that crossed its threshold because of a specific state change. If the connection requires the reader to make an inference you cannot confirm, do not include it.

**Link formats to use** — see the full reference and filter-encoding guide in [Evidence URL patterns](#evidence-url-patterns) below. Quick reference:

- **Groundcover logs:** `https://app.groundcover.com/logs?backendId={id}&src_cluster={cluster}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&start={ISO_Z}&end={ISO_Z}&filters={double_encoded_json_array}`
- **Groundcover traces:** same base with `/traces` path; append `&selectedSpanId=…` for a specific span.
- **Groundcover workload:** `/workloads/workload-status?…&selectedTab=Infrastructure` or `Resources`
- **GitHub commit:** `https://github.com/HiredScore/{repo}/commit/{sha}`
- **GitHub file+line:** `https://github.com/HiredScore/{repo}/blob/{sha}/{path}#L{line}`
- **Grafana Explore:** `https://grafana.cplane.omcomcom.com/explore?schemaVersion=1&panes={url_encoded_panes_json}&orgId=1` — encode the full panes JSON (datasource uid, PromQL expr, `range.from`/`range.to` as epoch ms).

**Log links must filter to the specific message.** When citing a specific log line or exception (e.g. an `AttributeError`, a specific error class, a quoted message), the Groundcover log URL must include a text filter for the message content — not just workload/namespace. Add the key phrase as a quoted full-text token in the filter array (e.g. `"RawDataSyncRecorder failed"` or `"source_system_time"`). A log URL that filters only to workload is not acceptable evidence for a specific finding — the reader must land on the exact log line, not a wall of 50k rows.

If a link cannot be constructed (e.g. the MCP did not return a direct URL), quote the raw log line or metric value inline and state that a direct link was unavailable.

### 4) Causal chain

Write the **full causal chain** from trigger to alert as a table. Each row is one event or state change in chronological order.

| Time | Source | Event |
|------|--------|-------|
| 2026-03-22 14:00 UTC | Git (`integration`) | Commit `abc123` bumped `hs_gimme` 7.x → 9.x |
| 08:41 UTC | `mongodb_connections_total` | MongoDB primary failover — first connection timeout |
| 08:42 UTC | Logs (`integration`) | `MongoClient` retries removed in new version → all connections fail |
| 08:42–08:45 UTC | Logs (`integration`) | Task `export_entities_by_id` failing repeatedly (23 failures) |
| 08:45 UTC | Slack (`#critical-alerts`) | Alert fired: success rate below threshold |
| 09:12 UTC | Slack (`#ask-platform-data`) | Support reported client Ramla complaining about failed exports |

Keep it short (3–8 rows). Use the **specific metric name** in the Source column (e.g. `mongodb_connections_total`, `task_success_rate`) — not generic labels like "Groundcover metrics". If the chain has a gap, add a row with "unknown" in the Source column and describe what's missing. Add pod names if it's relevant, for example if there's some interplay between pods and it's not an issue that plays between pods.

### 5) Suggested fix

Concrete actions (data cleanup, partner contact, config change, code fix, idempotency). **Forbidden:** "run more Groundcover queries" / "re-query logs" as the main fix — investigation-time queries are your job.
Don't suggest to fix stuff that are not directly related to the issue, we're not trying to clean noise, we're trying to solve the original issue.


### 6) Evidence

Prefer **tables** over bullet walls.

- **Metrics / logs:** table or compact bullets when a table does not fit.
- **Traces (HTTP):** when `query_traces` is used, include a trace evidence table:

| Time (UTC) | Method | Full path / URL | Status |
|------------|--------|-----------------|--------|
| 2026-03-23T08:53:14Z | GET | `https://…` | 404 |

Mention if both primary and `-bg` namespaces were checked when relevant.

### 7) Exception / error line *(include only if an error or exception was found)*

- Paste the **root cause line** of the traceback or the `http.response` / external error.
- If only a truncated traceback is available, say so and cite traces or HTTP logs as the authoritative signal.

### 8) Code / repos *(include only if the root cause involves application code)*

- **Repos analyzed** (list) and cross-repo deps.
- **File path(s)** on the hot path (task entry → workflow → connector / external call).
- **Code snippets (required when files are identified):** include at least one focused excerpt per critical file — the smallest relevant section that connects the alert to behavior (typically 5–25 lines). Use line-range code citations for existing code. Do not stop at path names alone.

### 9) Recent code changes (hot path)

| Repo | Path(s) | Commit | Date | Message | Possibly related? |
|------|---------|--------|------|---------|-------------------|

Include commit date and message only when a change could be part of the cause (timing + touched logic). If nothing recent is relevant: one line — "No commits on hot path in the searched window that explain the failure."


### Root Cause is Unconclusive, next steps: *(include only when status is `inconclusive`)*

When the investigation cannot identify the failure mechanism, give the on-call engineer a concrete path forward rather than leaving them with a dead end:

| Next step | When to suggest |
|---|---|
| Reproduce in lower environment | When the failure mode is unclear and the service can be tested safely |
| Contact service owner / team | When the service is owned by a different team and internal context is needed |
| Check external vendor status | When traces show failures toward an external API or cloud service |
| Open a Jira ticket for deeper investigation | When the incident is resolved but root cause remains unknown |
| Add structured logging to the suspected code path | When logs were truncated or too sparse to diagnose |
| Review alert thresholds | When the metric behavior looks normal but the alert fired anyway |

State clearly what evidence *was* found (the symptoms), what evidence *was not* found (the missing link), and what a follow-up investigation should focus on.

### Sentry (if used)

Brief: query + finding or "unavailable"; link if MCP returned one.

### Backend log (if backend was switched)

Original → temporary → restore → result.

### What would improve future investigations

Always include this section. Suggest only changes in one of these three places — nothing else:

1. **The alert description / body** — information that, if present in the alert message, would have immediately narrowed the scope or made the root cause obvious (e.g. "add the repo name "X" to the description of the alert", "add the error class to the alert annotations").
2. **This skill** — a step, channel, query, or heuristic that should be added or changed in the investigation flow so the next run handles this pattern automatically (e.g. "add a step to check RabbitMQ queue depth when `task_success_rate` drops", "add `#hiredscore-platform` to the standard Slack sweep").
3. **A reference file in the skill** — a new or updated playbook entry, a new alert pattern, or a correction to an existing reference (e.g. "add a playbook for MongoDB connection exhaustion to `references/alerts/`", "update `social.md` to also check `#hs-ask-platform-data` for data-pipeline alerts").

Format as a short bullet list. Each bullet must name the target ("alert body", "skill step X", "references/alerts/foo.md") and the specific change. Be concrete — "add `account_id` to the alert body" is useful; "add more context" is not. Keep it short.

## Evidence URL patterns

Weave clickable URLs into the report so the reader can verify each claim directly. Always build URLs from the exact parameters used during investigation — the goal is to land the reader on the precise view that supports your finding.

The `tenantUUID` in Groundcover is always `585a4caf-92d2-45f4-b690-a739bfb0699e`.

### Filter encoding (Groundcover)

Groundcover filters are a **double-URL-encoded JSON array** of strings. Each filter token uses the form `key:value` or `-key:value` to negate, or a plain quoted phrase for full-text search.

Build process:
1. Write as a JSON array: `["namespace:employee-login", "-level:Info", "\"Invalid scheme\""]`
2. URL-encode once: `%5B%22namespace%3Aemployee-login%22%2C%22-level%3AInfo%22%2C%22%5C%22Invalid%20scheme%5C%22%22%5D`
3. URL-encode again: `%255B%2522namespace%253Aemployee-login%2522%252C%2522-level%253AInfo%2522%252C%2522%255C%2522Invalid%2520scheme%255C%2522%2522%255D`

Common filter tokens: `namespace:{ns}`, `workload:{name}`, `-level:Info`, `-level:Unknown`, `-level:Critical`, `span_type:MongoDB`, `span_type:HTTP`, `status:Error`, `status_code:{code}`, `reason:FailedScheduling`.

### Groundcover — Logs

With absolute time range (preferred when pinning evidence):
```
https://app.groundcover.com/logs?backendId={backend_id}&src_cluster={cluster}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&start={ISO_Z}&end={ISO_Z}&filters={double_encoded_filters}
```

With relative duration (acceptable for general context):
```
https://app.groundcover.com/logs?backendId={backend_id}&src_cluster={cluster}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&duration=Last+2+days&filters={double_encoded_filters}
```

Optional: append `&columns={col1},{col2}&hiddenColumns={col}` to control visible columns.

### Groundcover — Traces

Traces table (filtered list):
```
https://app.groundcover.com/traces?backendId={backend_id}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&src_cluster={cluster}&start={ISO_Z}&end={ISO_Z}&filters={double_encoded_filters}
```

Specific span (add to the traces URL above):
```
&selectedSpanId={span_id}&selectedSpanStartTime={ISO_Z}&selectedSpanSource=eBPF&selectedSpanRootTraceId={root_trace_id}
```

### Groundcover — Workload status

Pod lifecycle, scale events, spec changes, crashes (`selectedTab=Infrastructure`):
```
https://app.groundcover.com/workloads/workload-status?backendId={backend_id}&cluster={cluster}&env={env}&namespace={namespace}&selectedTab=Infrastructure&src_cluster={cluster}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&workload={workload}&start={ISO_Z}&end={ISO_Z}&sortBy=creationTime
```

Pod and node resource usage (`selectedTab=Resources`): same URL with `selectedTab=Resources`.

### Groundcover — K8S events

```
https://app.groundcover.com/events?backendId={backend_id}&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&src_cluster={cluster}&start={ISO_Z}&end={ISO_Z}&filters={double_encoded_filters}
```

### GitHub

```
# Commit diff
https://github.com/HiredScore/{repo}/commit/{sha}

# File at a specific commit, with optional line anchor
https://github.com/HiredScore/{repo}/blob/{sha}/{path}#L{line}

# Pull request
https://github.com/HiredScore/{repo}/pull/{number}
```

Note: the org name is `HiredScore` (capital S).

### Grafana — Explore (PromQL)

```
https://grafana.cplane.omcomcom.com/explore?schemaVersion=1&panes={url_encoded_panes_json}&orgId=1
```

The `panes` value is a URL-encoded JSON object. Example structure before encoding:
```json
{
  "abc": {
    "datasource": "{datasource_uid}",
    "queries": [{
      "refId": "A",
      "expr": "{promql_expression}",
      "range": true,
      "instant": true,
      "datasource": { "type": "prometheus", "uid": "{datasource_uid}" },
      "editorMode": "code",
      "legendFormat": "{{cluster}}"
    }],
    "range": { "from": "{epoch_ms}", "to": "{epoch_ms}" }
  }
}
```

Build the JSON, URL-encode it, and substitute into `panes=`. The `range.from`/`range.to` values are Unix timestamps in milliseconds.

### Slack messages

```
https://hiredscore.slack.com/archives/{channel_id}/p{ts_without_dot}
```

`ts_without_dot`: remove the dot from the Slack message `ts` field (e.g. `1775399748.259869` → `1775399748259869`).
