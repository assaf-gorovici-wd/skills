---
name: jira-ticket-quality-checker
description: >-
  Validate a Jira ticket against HiredScore support/bug guidelines and post a
  comment listing missing or incomplete fields. Use when the user asks to check
  a ticket, validate ticket quality, review a bug report, or ensure a ticket
  follows guidelines.
---

# Jira Ticket Quality Checker

Reads a Jira ticket via the Jira MCP, evaluates it against the required
guidelines, and posts a comment on the ticket listing every guideline violation.

## Guidelines Checklist

Every ticket **must** contain all of the following:

| # | Requirement | What to look for |
|---|-------------|------------------|
| 1 | **Environment & Cell ID** | Explicit mention of environment (prod/preprod/staging) AND cell identifier (e.g. `us-east-1-cell-3`) |
| 2 | **Account ID** | The customer account ID or account name that is affected |
| 3 | **Problem Description** | A clear, concise explanation of what is wrong or unexpected |
| 4 | **Steps to Reproduce** | Numbered or bulleted sequence that allows someone else to reproduce the issue |
| 5 | **Real ID** | At least one concrete entity ID (application ID, requisition ID, candidate ID, employee ID, etc.) |
| 6 | **Examples** | One or more concrete examples demonstrating the problem (screenshots, payloads, links, etc.) |

## Workflow

1. **Read the ticket** using the Jira MCP tool `jira_get_issue`:

```
CallMcpTool:
  server: user-jira
  toolName: jira_get_issue
  arguments:
    issue_key: "<TICKET_KEY>"
    fields: "summary,description,status,reporter,labels,comment"
    comment_limit: 5
```

2. **Analyze** the ticket description (and comments if relevant) against each
   guideline item above.

3. **Build the quality report** using this template:

```markdown
## 🔍 Ticket Quality Check

| # | Guideline | Status |
|---|-----------|--------|
| 1 | Environment & Cell ID | ✅ Found / ❌ Missing |
| 2 | Account ID | ✅ Found / ❌ Missing |
| 3 | Problem Description | ✅ Found / ❌ Missing |
| 4 | Steps to Reproduce | ✅ Found / ❌ Missing |
| 5 | Real ID (app/req/candidate/employee) | ✅ Found / ❌ Missing |
| 6 | Examples | ✅ Found / ❌ Missing |

### Details

<For each ❌ item, add a bullet explaining what is missing and what the
reporter should add.>
```

4. **Post the comment** on the ticket using `jira_add_comment`:

```
CallMcpTool:
  server: user-jira
  toolName: jira_add_comment
  arguments:
    issue_key: "<TICKET_KEY>"
    body: "<QUALITY_REPORT_MARKDOWN>"
```

## Evaluation Rules

- **Environment & Cell ID**: Look for keywords like `prod`, `preprod`, `staging`, `cell`, environment URLs, or cluster names. Both pieces must be present.
- **Account ID**: Look for an explicit account ID (numeric or UUID) or a clearly named customer account.
- **Problem Description**: At minimum a sentence explaining the unexpected behavior. A bare title is not sufficient.
- **Steps to Reproduce**: Must be a sequence (numbered list, bullets, or clearly ordered prose). "It doesn't work" is not steps.
- **Real ID**: Any entity identifier — application ID, requisition ID, candidate ID, CRM candidate ID, employee ID, job ID, etc.
- **Examples**: Concrete evidence — screenshots, JSON payloads, URLs, log excerpts, before/after comparisons, or linked entities.

## Edge Cases

- If the description is empty but comments contain the required info, still flag it as missing from the description (info should be in the ticket body, not buried in comments).
- If some info is partially present (e.g. environment but no cell ID), mark it as ❌ with a note explaining what is missing.
- If ALL guidelines are met, post a short ✅ confirmation comment instead.
