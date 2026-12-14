---
name: hs-troubleshoot-hmta
description: Answer HMTA product questions using Confluence knowledge base via MCP. Searches the HMTA Troubleshooting & Knowledge Base and the HMTA End-to-End Support Guide for answers. If no answer is found, directs the user to the Solaris team on Slack. Use when anyone asks a question about HMTA — features, errors, troubleshooting, hiring manager or collaborator flows, candidate status, or anything related to the HMTA product.
---

# HMTA Knowledge Base

> Answer questions about the HMTA (HM–TA Collaborator) product by searching the official Confluence knowledge base via MCP. If no answer is found, escalate to the Solaris team.

> **Prerequisite:** Requires an active **Confluence MCP** connection. Without it, the skill cannot fetch the knowledge base content.

## Trigger Phrases

Use this skill when the user asks questions such as:
- "How does HMTA work?"
- "Why is [feature/button/notification] not working in HMTA?"
- "What is the flow for hiring managers in HMTA?"
- "How do I troubleshoot X in HMTA?"
- "Is there a known issue with HMTA and [topic]?"
- Any other HMTA-related question — product, feature, error, workflow, setup.

---

## Knowledge Sources

Always search **both** Confluence pages. Use `get_page_content` with `detail_level: verbose` to read their full content.

| Page | URL / Page ID |
|------|--------------|
| HMTA Troubleshooting & Knowledge Base | `https://confluence.workday.com/pages/viewpage.action?pageId=4403763602` |
| HMTA End-to-End Guide (Support POV) | `https://confluence.workday.com/display/HSSUPPORT/HMTA+-+End-to-End+Guide+From+a+Support+POV` |

---

## Workflow

### Step 0 — Clarify if the question is vague (optional)

Before fetching Confluence, assess whether the question is specific enough to search effectively.

**Skip this step if** the question already contains:
- A clear symptom or error (e.g. "channel not created", "user not added", "tab not visible")
- A named feature or section (e.g. "authentication", "daily digest", "HM Hub")
- A specific flow or scenario

**Apply this step if** the question is broad or ambiguous (e.g. "HMTA isn't working", "something is wrong with channels", "how does HMTA work?").

When clarification is needed, ask **up to 2 focused questions** from the list below — do not ask all of them:

1. **Which area?** — *Which part of HMTA are you asking about? (channel creation / messaging / authentication / configuration / HM Hub / archiving / permissions / other)*
2. **Error or behavior?** — *Are you seeing a specific error message or unexpected behavior? If yes, please share it.*
3. **Environment?** — *Is this happening in production, preprod, or both?*
4. **Specific client?** — *Is this for a specific client account, or a general question?*

Once the user answers (or if the question was already clear), proceed to Step 1.

---

### Step 1 — Fetch both knowledge base pages

Call `get_page_content` twice in parallel (once per page), using `detail_level: verbose` to get the full content.

```
Tool: get_page_content
  pageId: "4403763602"
  detail_level: "verbose"

Tool: get_page_content
  pageUrl: "https://confluence.workday.com/display/HSSUPPORT/HMTA+-+End-to-End+Guide+From+a+Support+POV"
  detail_level: "verbose"
```

### Step 2 — Search within the pages (optional, for refined questions)

If the question is specific and the full page content is large, also run a targeted Confluence search to narrow down the section:

```
Tool: search_confluence
  action: "cql"
  action_data:
    cql: "ancestor = 4403763602 AND text ~ \"<keyword from user question>\""
    limit: 5
  detail_level: "standard"
```

Or a free-text search:

```
Tool: search_confluence
  action: "text"
  action_data:
    query: "HMTA <keyword from user question>"
  detail_level: "standard"
```

### Step 3 — Formulate the answer

- Read through the fetched content and find sections relevant to the user's question.
- Provide a clear, concise answer. Include relevant section names or headings from the document.
- If the answer is a step-by-step process, preserve the order from the source.
- Always mention the source page (with its URL) at the end of your answer.

**Format:**

> **Answer:** [your answer here]
>
> **Source:** [page title with URL]

### Step 4 — No answer found

If after searching both pages **no relevant answer** is found (content does not meaningfully address the question), respond with:

> After searching the HMTA knowledge base, no sufficient answer was found for your question.
> For further assistance, please reach out to the Solaris team in their Slack channel: **#ask-solaris-squad**

---

## Guidelines

- **Always** fetch both Confluence pages before answering — do not answer from memory or training data alone.
- **Do not** copy the full page content verbatim into the response — summarize and extract the relevant parts.
- If the question touches multiple topics, structure your answer with headers.
- If you find a partial answer (related but not exact), present it clearly and note that it may not be a complete match, then still recommend **#ask-solaris-squad** for confirmation.
- If Confluence MCP is unavailable (authentication error, timeout, etc.), inform the user and direct them to **#ask-solaris-squad**.

---

## Quick Reference

| Situation | Action |
|-----------|--------|
| Question about HMTA features/flows | Fetch both pages → answer from content |
| Specific error or bug | Search with CQL/text + full page fetch |
| Answer found | Provide answer with source URL |
| No answer found | Direct to #ask-solaris-squad |
| MCP unavailable | Inform user + direct to #ask-solaris-squad |
