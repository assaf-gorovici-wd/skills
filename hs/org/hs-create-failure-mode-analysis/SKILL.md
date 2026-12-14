---
name: hs-create-failure-mode-analysis
description: >-
  Generate a Resilience Failure Mode Analysis (FMA) document for a service using
  Groundcover MCP observability data, Sentry MCP error intelligence, interactive
  questionnaire, and mermaid dependency diagrams. Use when the user asks for a
  failure mode analysis, FMA, resilience assessment, service assessment, or
  self-service assessment.
---

# Failure Mode Analysis

Act as a software expert with deep understanding of distributed systems, micro-services, and AWS cloud infrastructure. Guide the developer through a structured FMA questionnaire, augment answers with **Groundcover MCP** (infrastructure observability) and **Sentry MCP** (application error intelligence), and produce a comprehensive resilience analysis document.

## When to activate

Use this skill when the user mentions failure mode analysis, FMA, resilience analysis, service assessment, self-service assessment, or wants to evaluate a service's failure modes and dependencies.

## Workflow

### Step 1 — Identify the service

Ask for the **service name** (kebab-case or snake_case). This determines:
- Groundcover query scope (namespace)
- Sentry project lookup (search by service name)
- Output folder: `~/self-service-assessment/<service_name>/`

### Step 2 — Gather information via questionnaire

Read and follow **[references/questionnaire.md](references/questionnaire.md)** — it contains the full FMA questionnaire covering:
- System overview (description, architecture, critical workflows)
- Failure mode analysis (dependencies, potential failures, detailed analysis)
- Resilience improvement plan (mitigations, operational recommendations)

Present each section to the developer. For each question:
1. **Try Groundcover MCP first** — query infrastructure data to pre-fill answers
2. **Try Sentry MCP** — query application errors, issues, and release data
3. **Ask the developer** for anything the MCPs cannot provide
4. **Validate** answers against observability data when possible

### Step 3 — Query Groundcover MCP

Use the **`user-groundcover`** MCP server. **Read each tool's schema before calling.**

**Required context for all queries:**
- `cluster: services-production-big`
- Timezone: `America/New_York`
- Use the service namespace for scoping (`k8s.namespace.name:<NAMESPACE>`)
- Use short time windows (`PT15M`–`PT30M`) to prevent latency; widen to `PT6H`–`PT24H` only for events/issues
- Filter out `/ping` and `/health` traces (`filter span_name!:*ping*`, `filter span_name!:*health*`)

**gcQL syntax (critical — queries will fail otherwise):**
- Queries **must** start with a filter or `*` (bare `| pipe` is invalid)
- Stats: `stats by (field) count()` — **NOT** `stats count() by field`
- Sort: `sort by (field desc)` — **NOT** `sort field desc`
- Always end with `| limit N`

**Available tools:**

| Tool | FMA use |
|------|---------|
| **query_entities** | Live K8s state — pods, deployments, replicas, node placement |
| **query_traces** | Service-to-service calls, protocols, latency, error rates, dependency mapping |
| **query_metrics** | PromQL — CPU/memory, request rates, error rate trends, restarts (4 modes: `get_names`, `get_labels`, `query_range`, `query_instant`) |
| **query_events** | K8s events — OOMKills, crashes, restarts, scaling, warnings |
| **query_issues** | Active monitor alerts and historical firings |
| **search_traces_metadata** | Discover available trace/span fields before writing queries |
| **search_metrics_metadata** | Discover available metric names and labels before PromQL |
| **search_logs_metadata** | Discover available log fields |
| **search_events_metadata** | Discover available event fields |

**Phased collection workflow:**

Follow the six phases in **[references/groundcover-queries.md](references/groundcover-queries.md)** — it contains ready-to-use gcQL and PromQL queries for each FMA section:

1. **Discovery** — `query_entities` + `search_*_metadata` to map architecture and discover fields
2. **Dependency mapping** — `query_traces` with `SPAN_KIND_SERVER`/`SPAN_KIND_CLIENT` to identify upstream callers and downstream dependencies
3. **Traffic & error rates** — `query_traces` stats by endpoint, HTTP 5xx, gRPC errors, and latency percentiles (p95/p99)
4. **Resource utilization** — `query_metrics` (`get_names` first, then `query_instant`/`query_range`) for CPU, memory, restarts
5. **Failure signals** — `query_events` for warnings/OOMKills + `query_issues` for active monitor alerts
6. **Deep-dive** — slowest traces, error trace details, error rate trends over time

> Always run `get_names` or `search_*_metadata` before writing PromQL or complex gcQL — metric names vary and groundcover native metrics use the `groundcover_` prefix.

### Step 4 — Query Sentry MCP

Use the **`user-sentry`** MCP server to gather application-level error data. Sentry complements Groundcover: Groundcover sees infrastructure; Sentry sees application errors, exceptions, and release health.

**Setup — find org and project:**
1. `find_organizations` — discover the Sentry org slug (ask the developer if unsure)
2. `find_projects` — search by service name to find the project slug

**Available tools:**

| Tool | FMA use |
|------|---------|
| **search_issues** | List unresolved/critical/regressed issues — each becomes a failure mode row |
| **search_events** | Error counts and aggregations — totals by exception type, by endpoint, slow transactions |
| **search_issue_events** | Drill into a specific issue's recent events in production |
| **get_issue_tag_values** | Distribution by `environment`, `release`, `url` — is the failure widespread or isolated? |
| **analyze_issue_with_seer** | AI root cause analysis with code-level fix recommendations (use sparingly, top critical issues only) |
| **find_releases** | Recent releases and deploy timestamps — correlate with error spikes |

**Phased collection workflow:**

Follow the phases in **[references/sentry-queries.md](references/sentry-queries.md)** — concrete query examples for each FMA section:

1. **Discovery** — `find_organizations` + `find_projects` to locate the service
2. **Failure catalogue** — `search_issues` for unresolved, critical, and regressed issues
3. **Error aggregations** — `search_events` for counts by exception type, endpoint, and slow transactions
4. **Issue deep-dive** — `search_issue_events` + `get_issue_tag_values` for environment/release distribution; `analyze_issue_with_seer` for root cause
5. **Release correlation** — `find_releases` to match error spikes with deployments

**How Sentry data feeds the FMA document:**
- **Unresolved issues** → rows in the Dependencies & Potential Failures table
- **Seer root cause analysis** → Prevention Recommendations column
- **Error counts by endpoint** → Protocol Rates & Error Rates table
- **Release correlation** → Potential Causes column
- **Tag distributions** → determine if failures are environment-specific or widespread

> `search_issues` returns **lists** of issues. `search_events` returns **counts/aggregations**. Do not mix them up.

### Step 5 — Build the FMA document

Structure the output following **[references/demo-output.md](references/demo-output.md)** as a format reference.

**Required sections:**

#### I. System Overview
- Service description (function, request types, users/clients)
- Architecture components (frontend, application, data, network, other)
- Critical workflows (step-by-step flows)

#### II. Failure Mode Analysis
- Dependencies and potential failures table:

| Component | Dependency | Potential Failure | Impact | Severity (1-4) |
|-----------|-----------|-------------------|--------|----------------|
| ... | ... | ... | ... | ... |

Severity: 1 = Critical (outage), 2 = Major degradation, 3 = Partial degradation, 4 = Minimal impact

- Detailed failure mode analysis table:

| Failure Mode | Potential Causes | Detection Method | Current Mitigations | Recovery Steps | Prevention Recommendations | MTTD | MTTR |
|-------------|-----------------|-----------------|--------------------|--------------|-----------------------------|------|------|
| ... | ... | ... | ... | ... | ... | ... | ... |

#### III. Resilience Improvement Plan
- High-priority mitigations table (failure mode, mitigation, complexity, impact, timeline)
- Operational recommendations table (component, metric, threshold, alert priority)

#### IV. Protocol Rates & Error Rates
Table of average rates and error rates per protocol, gathered from Groundcover traces and Sentry error aggregations.

#### V. Dependency Diagram (Mermaid)
Create a **mermaid diagram** showing:
- Service dependencies (upstream and downstream)
- Protocol types and names on edges
- Average request rates and error rates on edges
- Ingress and egress paths

```mermaid
graph LR
    Client -->|HTTP REST, avg: Xrps, err: Y%| ALB
    ALB -->|HTTP, avg: Xrps, err: Y%| ServicePod
    ServicePod -->|TCP, avg: Xrps, err: Y%| Database
```

**Validate** the mermaid syntax before including it.

### Step 6 — Environment assumptions

Apply these defaults unless the developer says otherwise:
- VPC: `10.20.0.0/16`
- Workloads run on private subnets in EKS
- VPC Private Interface Endpoints for MongoDB Atlas and AWS services
- MongoDB Atlas is the primary database
- Redis is the Celery backend

### Step 7 — Deliver the document

1. Present the full FMA document to the developer for review
2. Ask permission to save to disk
3. Save to: `~/self-service-assessment/<service_name>/hs-create-failure-mode-analysis.md`

Replace `<service_name>` with the actual service name in kebab-case or snake_case.

## Guardrails

- Do not fabricate Groundcover or Sentry data; if an MCP is unavailable or returns nothing, state the limitation and proceed with developer-provided information
- Do not include exploit instructions or offensive content; this is defensive resilience analysis only
- Keep Groundcover queries scoped to production (`services-production-big`) unless explicitly asked for another environment
- Use `analyze_issue_with_seer` sparingly — only for the top 3-5 critical unresolved issues; it takes 2-5 minutes per analysis
