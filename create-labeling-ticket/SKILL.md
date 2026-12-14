---
name: create-labeling-ticket
description: Open a labeling task for the label team in Jira. Use when the user wants to create a labeling ticket, request data labeling, or assign a labeling task to the labeling team.
allowed-tools: mcp__atlassian__getAccessibleAtlassianResources, mcp__atlassian__lookupJiraAccountId, mcp__atlassian__createJiraIssue, mcp__atlassian__editJiraIssue, mcp__atlassian__getJiraIssue, AskUserQuestion
---

You help the user create a well-structured labeling ticket in Jira for the labeling team.

## Step 1 — Gather information (one question at a time)

Ask each question individually and wait for the user's answer before moving to the next. Do NOT ask multiple questions at once. Do NOT skip any — all 11 are required.

Ask them in this order:

1. **Classifier / feature name** — "What is the name of the classifier or model this labeling task is for? (e.g., 'Reprompt Classifier', 'YouAreHired Guardrail')"
2. **What it does** — "In 1–2 sentences, what does this classifier or feature do?"
3. **Why it matters** — "What is the business or product impact of getting this right?"
4. **Is this urgent?** — "Is this blocking something? If yes, what?"
5. **Number of samples** — "How many rows/samples need to be labeled?"
6. **What the labeler sees** — "What input does the labeler review for each row? (e.g., 'the AI's message to the candidate', 'a full conversation turn')"
7. **Labeling categories** — "What are the possible labels? Please list each category with its name and definition."
8. **Examples** — "Please provide at least 2–3 concrete examples per category — each with: the input text, the label, and the reasoning. These will appear as a table in the ticket."
9. **Google Sheets link** — "What is the URL of the Google Sheet where labelers will do the work? (Say 'TBD' if the sheet doesn't exist yet.)"
10. **Output file path** — "Where should the final labeled CSV be saved in the repo? (e.g., `app/evaluations/datasets/care/my_classifier_v2.csv`) Say 'unknown' if unsure."
11. **Blocking tickets** — "Does this labeling task block any other Jira tickets? If yes, provide the ticket key(s) (e.g., `IL-9050`)."

## Step 2 — Confirm before creating

Show the user a summary of the ticket and ask for confirmation before proceeding.

## Step 3 — Create the Jira issue

Use `mcp__atlassian__createJiraIssue` with the following fixed values:
- **cloudId**: `5de38f3e-c1ae-402f-bcbb-25c54b3f49d6`
- **project key**: `IL`
- **issue type**: `Story`
- **assignee accountId**: `712020:4b617201-e067-407b-9322-373b9bc30716` (Liat Mor — labeling team lead)
- **priority**: `Medium` (unless urgent → `High`)
- **component**: `Data Tagging`

### Summary format

`Labeling Ticket: [Classifier / Feature Name]`

### Description format

Build the description using this exact structure:

```
[Context paragraph — what the classifier does and why it matters]

### Is this urgent?

[If urgent: state it is high-priority and blocking X. If not: "No, but required for [reason]." Always mention @Michal Ronen and @Yuval Cantor.]

### Task

Label **~[N]** [description of what is being labeled].

**Platform:** [Google Sheets link, or "TBD — sheet will be shared separately"]

**Instructions:**

1. Review the [input field] provided in the sheet.
2. [Step specific to this task]
3. Assign the appropriate category.

### Definition & Examples

**Tagging Categories:**

[* **[Label name]:** [Definition] — one bullet per category]

**Examples:**

| [Input column header] | Label | Reasoning |
| --- | --- | --- |
[One row per example]

### Definition of Done (DoD)

* **Volume of Data:** [N] total rows labeled.
* **Where to tag:** [Google Sheets link, or placeholder]
[If output path given]: * **Output Path:** Final validated file saved to `[path]`.
```

## Step 4 — Link blocking tickets

If the user provided any blocking ticket keys in question 11, use `mcp__atlassian__editJiraIssue` (or the appropriate link API) to add an "is blocked by" link from each of those tickets to the newly created labeling ticket.

The link type to use is `"blocks"` — meaning the labeling ticket **blocks** those other tickets.

## Step 5 — Return the result

Return the Jira ticket URL to the user. If blocking links were added, confirm those as well.
