---
name: hs-workday-embedded-fetch-bump
description: Automate Workday embedded fetch version bump tickets by analyzing react-components changes, generating ticket context, and creating Jira tickets. Guides through version analysis (react-components diff), change documentation, deployment instructions, and Jira ticket creation. Use when bumping hs-web-components-bundle for Workday embedded fetch, creating version bump tickets, following web_components to Workday workflow, or automating embedded fetch deployment tickets.
---

# Workday Embedded Fetch Version Bump Automation

Automates the creation of Workday tickets for embedded fetch version bumps following the standard workflow: react-components update → web_components push → Artifactory version → Workday team ticket.

**Example ticket:** [HRREC-93410](https://jira2.workday.com/browse/HRREC-93410)

## Overview

This skill walks through:
1. **Version Analysis** - Understanding react-components changes between versions
2. **Change Documentation** - Generating context/description for the ticket  
3. **Deployment Setup** - Collecting deployment/testing instructions
4. **Ticket Creation** - Creating the Jira ticket with proper fields

## Step 1: Change Source Analysis

**First, identify what type of changes are included:**

<function_calls>
<invoke name="AskQuestion">
<parameter name="questions">[{"id": "change_type", "prompt": "What type of changes are included in this version bump?", "options": [{"id": "react_components_only", "label": "react-components upgrade only (upgraded react-components version in web_components)"}, {"id": "web_components_only", "label": "web_components changes only (no react-components upgrade)"}, {"id": "both_changes", "label": "Both: react-components upgrade + additional web_components changes"}, {"id": "pr_analysis", "label": "I'll provide the web_components PR URL for analysis"}]}]

## Step 2: Detailed Change Analysis

**Based on change type from Step 1:**

### Scenario A: react-components upgrade only
1. **Get versions:** Ask for current and previous react-components versions
   - Current: e.g., `76.1.142`  
   - Previous: e.g., `76.1.139`
2. **Analyze react-components changes:** Use git log or ask client to describe what changed between versions

### Scenario B: web_components changes only  
1. **Ask client:** "What changes were made directly in web_components?"
2. **Examples:** New components, styling fixes, functionality updates, dependency changes
3. **No react-components version analysis needed**

### Scenario C: Both react-components upgrade + web_components changes
1. **Get react-components versions** (same as Scenario A)
2. **Get web_components changes** (same as Scenario B) 
3. **Combine both types of changes in the context**

### Scenario D: PR Analysis (any of the above)
1. **Get PR URL:** `https://github.com/HiredScore/web_components/pull/XXX`
2. **Analyze PR:** Look for both react-components version changes AND web_components code changes
3. **Determine which scenario applies** based on PR content

## Step 3: Generate Context/Description

**Create ticket context based on change type:**

### Template for react-components upgrade (Scenarios A & C):
```
This recruiting-internal Workday Embedded Fetch component code change includes react-components upgrade from {old_version} to {new_version}:

{LIST_OF_REACT_COMPONENTS_CHANGES}
```

### Template for web_components changes (Scenarios B & C):
```
This recruiting-internal Workday Embedded Fetch component code change includes web_components improvements:

{LIST_OF_WEB_COMPONENTS_CHANGES}  
```

### Combined template (Scenario C):
```
This recruiting-internal Workday Embedded Fetch component code change includes:

React-components upgrade ({old_version} → {new_version}):
{LIST_OF_REACT_COMPONENTS_CHANGES}

Web_components improvements:
{LIST_OF_WEB_COMPONENTS_CHANGES}
```

**Example contexts:**

**react-components only:**
```
This recruiting-internal Workday Embedded Fetch component code change includes react-components upgrade from 76.1.139 to 76.1.142:

• Updated insight skills color scheme from legacy HiredScore colors to Workday blue branding
• Added framework for future helper text rendering below filters when descriptions are needed
```

**web_components only:**
```
This recruiting-internal Workday Embedded Fetch component code change includes web_components improvements:

• Fixed CSS specificity issues in candidate cards
• Updated TypeScript dependencies for better type safety
• Improved responsive design for mobile viewport
```

## Step 4: Target Version

**Ask the client:**
"Which hs-web-components-bundle version should be deployed?"
- Default: Extract from web_components PR if provided
- Example: `3.1.80` from PR description
- Verify with client before proceeding

## Step 5: Deployment Instructions

**Ask the client for deployment/testing instructions:**

**Template request:**
"Please provide deployment/testing instructions similar to this format:

```
Deployment/Testing: Insight skills are available in req DMNR01300 for the candidates/employees below. The insight skills should display using the new Workday blue color theme instead of the legacy HiredScore colors.
```

Include specific test accounts, req IDs, and what functionality should be visible."

## Step 6: Approval Gate

**Present complete ticket content to client:**

```
I'll create this Workday ticket:

**Summary:** HiredScore - Embedded Fetch: Bump web-components version {version}

**Description:**
{GENERATED_CONTEXT}

Action Required: Please upgrade hs-web-components-bundle to version {version}

{DEPLOYMENT_INSTRUCTIONS}

Thanks, Please let us know if you have any questions.

**Fields:**
- Type: Task
- Priority: {CLIENT_SPECIFIED}
- Component: HiredScore  
- Epic: HiredScore Grid Updates
- Scrum Team: HRJOBREQ-Req-ingBall

Do you approve this content? (Y/N)
```

**Do not proceed without explicit approval.**

## Step 7: Jira Ticket Creation

**Use Jira MCP to create ticket:**

1. **Get Jira tools:** `GetMcpTools` → server: `user-jira`
2. **Create ticket:** Use `createNewJiraTicket` with:

```json
{
  "summary": "HiredScore - Embedded Fetch: Bump web-components version X.Y.Z",
  "description": "{APPROVED_DESCRIPTION_WITH_CONTEXT_AND_DEPLOYMENT}",
  "issueType": "Task",
  "priority": "{CLIENT_SPECIFIED}",
  "components": ["HiredScore"],
  "epic": "HiredScore Grid Updates",
  "scrumTeam": "HRJOBREQ-Req-ingBall"
}
```

**Required fields validation:**
- ✅ Summary: Includes version number
- ✅ Description: Context + "Action Required: Please upgrade hs-web-components-bundle to version X.Y.Z" + deployment instructions + "Thanks, Please let us know if you have any questions."
- ✅ Type: Task
- ✅ Priority: Client specified (ask if not provided)
- ✅ Component: HiredScore
- ✅ Epic: HiredScore Grid Updates  
- ✅ Scrum Team: HRJOBREQ-Req-ingBall
- ❌ Sprint: Do NOT add
- ❌ Fix Version: Do NOT add

## Step 8: Blocked Tickets Check

**Ask the client:**
"Are there any tickets that are blocked by this version bump?"
- Example: Client tickets waiting for embedded fetch changes
- If yes, use `setJiraTicketField` to set blocked relationships

## Step 9: Completion

**Provide ticket link and summary:**
```
✅ Created Workday ticket: [HRREC-XXXXX](https://jira2.workday.com/browse/HRREC-XXXXX)

Summary:
- Changes: {react-components upgrade and/or web_components changes}
- Target hs-web-components-bundle: {version}
- Priority: {priority}
- Deployment instructions: Provided
- Blocked tickets: {count if any}

The Workday team will handle the deployment to embedded fetch.
```

## Error Handling

**Common issues:**

| Issue | Resolution |
|-------|------------|
| Epic not found | Use exact name "HiredScore Grid Updates" |
| Component not found | Use "HiredScore" exactly |
| Scrum team invalid | Use "HRJOBREQ-Req-ingBall" exactly |
| Priority missing | Ask client to specify (High, Medium, Low) |
| Description too short | Ensure context + deployment instructions included |

## Workflow Summary

```
1. Identify change type (react-components upgrade, web_components changes, or both)
2. Analyze changes based on type:
   - react-components: get versions + analyze changes between versions
   - web_components: get direct changes made to web_components code
   - Both: combine both analyses
3. Generate context using appropriate template
4. Get target hs-web-components-bundle version
5. Collect deployment instructions
6. Present for approval (REQUIRED)
7. Create Jira ticket
8. Check for blocked tickets
9. Provide completion summary
```

**Key validation:** Never create ticket without client approval of full content.