# Postmortem Template (Markdown reference)

> Mirror of `postmortem-template.xhtml` in human-readable form. The Confluence MCP page is created from the **XHTML** version. Keep both in sync if you edit either.

**Title pattern:** `Postmortem: YYYY-MM-DD - <Short Title> (<Service / Env>)`

---

### References

| Source | Link |
| --- | --- |
| **Incident Ticket** | {{JIRA_LINK}} |
| **Slack thread** | {{SLACK_LINK}} |
| **Runbook / Dashboards** | {{EXTRA_LINKS}} |

**[Getting Ready For a Postmortem Session Pointers]**
- {{POINTERS_ITEMS}}  <!-- rendered as one `<li>` per item; the parent `<ul>` lives in the XHTML template -->


### KPIs

| Metric | Value |
| --- | --- |
| **Time to detect** | {{TIME_TO_DETECT}} |
| **Time to root cause** | {{TIME_TO_ROOT_CAUSE}} |
| **Time to resolution** | {{TIME_TO_RESOLUTION}} |
| **Impact on SLA** | {{SLA_IMPACT}} |
| **Repeat issues** | {{REPEAT_ISSUES}} |
| **Outstanding issues** | {{OUTSTANDING_ISSUES}} |
| **Unmonitored processes** | {{UNMONITORED_PROCESSES}} |

### Incident Overview

**Summary:** {{SUMMARY}}
**Impact:** {{IMPACT}}
**Detection:** {{DETECTION}}

### Technical Deep Dive

**Root Causes:** {{ROOT_CAUSES}}
**Trigger:** {{TRIGGER}}
**Resolution:** {{RESOLUTION}}

### Action Items

| Action Item | Type | Commit Date | Owner | JIRA |
| --- | --- | --- | --- | --- |
| {{AI_ITEM}} | {{AI_TYPE}} | {{AI_DATE}} | {{AI_OWNER}} | {{AI_JIRA}} |

### Timeline

| Time | Description |
| --- | --- |
| {{TS}} | {{EVENT}} |

### Lessons Learned

- **What went well:** {{WENT_WELL}}
- **What went wrong:** {{WENT_WRONG}}
- **Where we got lucky:** {{GOT_LUCKY}}
