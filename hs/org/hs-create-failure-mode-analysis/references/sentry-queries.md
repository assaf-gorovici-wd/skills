# Sentry Query Cookbook for FMA

Concrete queries for the **`user-sentry`** MCP server. Sentry provides application-level error intelligence: grouped issues, root cause analysis, release correlation, and error distribution.

Replace `<ORG_SLUG>` with the Sentry organization slug and `<PROJECT_SLUG>` with the service's Sentry project slug.

---

## Phase 0 — Discovery (Organization & Project)

### 0a. Find the organization slug

**Tool:** `find_organizations`

```json
{ "query": "hiredscore" }
```

If the user doesn't know the org slug, list available organizations first.

### 0b. Find the project for this service

**Tool:** `find_projects`

```json
{ "organizationSlug": "<ORG_SLUG>", "query": "<SERVICE_NAME>" }
```

The project slug is required for most subsequent queries. If no exact match, list all projects and let the developer pick.

---

## Phase 1 — Unresolved Issues (Failure Catalogue)

### 1a. High-impact unresolved issues

**Tool:** `search_issues`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlugOrId": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "unresolved issues sorted by number of events in the last 7 days",
  "limit": 25
}
```

### 1b. Critical/fatal errors

**Tool:** `search_issues`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlugOrId": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "unresolved fatal or critical errors from the last 30 days",
  "limit": 25
}
```

### 1c. Recently regressed issues

**Tool:** `search_issues`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlugOrId": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "regressed issues in the last 14 days",
  "limit": 15
}
```

Use these issues as input for the **Detailed Failure Mode Analysis** table — each high-impact issue is a concrete, evidence-backed failure mode.

---

## Phase 2 — Error Counts & Aggregations

### 2a. Total error count (last 7 days)

**Tool:** `search_events`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "count of errors in the last 7 days"
}
```

### 2b. Error count by exception type

**Tool:** `search_events`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "count of errors grouped by exception type in the last 7 days"
}
```

### 2c. Error count by transaction/endpoint

**Tool:** `search_events`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "count of errors grouped by transaction name in the last 7 days"
}
```

### 2d. Performance: slow transactions (p95)

**Tool:** `search_events`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>",
  "naturalLanguageQuery": "transactions with p95 duration greater than 2 seconds in the last 24 hours"
}
```

Map these counts to the **Protocol Rates & Error Rates** table and inform severity ratings.

---

## Phase 3 — Issue Deep-Dive

### 3a. Drill into a specific issue's recent events

**Tool:** `search_issue_events`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "issueId": "<ISSUE_ID>",
  "naturalLanguageQuery": "events from the last 24 hours in production",
  "limit": 20
}
```

### 3b. Environment distribution for an issue

**Tool:** `get_issue_tag_values`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "issueId": "<ISSUE_ID>",
  "tagKey": "environment"
}
```

### 3c. Release distribution for an issue

**Tool:** `get_issue_tag_values`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "issueId": "<ISSUE_ID>",
  "tagKey": "release"
}
```

Use tag distributions to determine if a failure mode is environment-specific, release-specific, or widespread.

### 3d. AI root cause analysis (Seer)

**Tool:** `analyze_issue_with_seer`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "issueId": "<ISSUE_ID>"
}
```

Only use when the root cause is unclear from the issue details. Returns code-level fix recommendations. Feed Seer analysis into the **Prevention Recommendations** column of the Detailed FMA table.

---

## Phase 4 — Release Correlation

### 4a. Recent releases

**Tool:** `find_releases`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>"
}
```

### 4b. Search for a specific release

**Tool:** `find_releases`

```json
{
  "organizationSlug": "<ORG_SLUG>",
  "projectSlug": "<PROJECT_SLUG>",
  "query": "<VERSION_STRING>"
}
```

Correlate release timestamps with error spikes to identify deployment-related failure modes. Add to the **Potential Causes** column where applicable.

---

## How Sentry Data Maps to FMA Sections

| FMA section | Sentry data source |
|---|---|
| **Dependencies & Potential Failures** | `search_issues` — top unresolved issues become failure mode rows |
| **Detailed Failure Mode Analysis** | `search_issue_events` + `get_issue_tag_values` — causes, detection, distribution |
| **Potential Causes** | `find_releases` — release correlation; `analyze_issue_with_seer` — code-level root cause |
| **Detection Method** | Sentry alerting rules visible in issue metadata |
| **Prevention Recommendations** | `analyze_issue_with_seer` — specific code fixes |
| **Protocol Rates & Error Rates** | `search_events` — error counts by transaction/endpoint |
| **Operational Recommendations** | Error frequency and severity inform alert thresholds |

---

## Tips

- **Start with `find_organizations`** if you don't have the org slug. Then `find_projects` to match the service to its Sentry project.
- **`search_issues` is for lists, `search_events` is for counts.** Do not use `search_issues` for aggregations.
- **Natural language queries** are translated by Sentry AI — be specific (e.g., "unresolved errors affecting more than 100 users in production in the last 7 days").
- **Tag keys are case-sensitive** — common keys: `environment`, `release`, `url`, `browser`, `os`, `device`, `user`.
- **Seer analysis takes 2-5 minutes** for new issues. Only call it for the top critical issues, not every issue.
- **Limit results** — default is 10; use up to 25-50 for comprehensive FMA, not 100.
