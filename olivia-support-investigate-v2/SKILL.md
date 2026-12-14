---
name: olivia-support-investigate-v2
description: Investigate Paradox/Olivia support Jira tickets by interviewing the user through an investigation tree while searching the olivia-core and olivia repositories as the primary source of truth, with optional Jira MCP search for related Jira tickets and Confluence pages and optional read-only SQL query suggestions labeled by target database (applydb vs highio). Use when the user shares a support Jira ticket and wants interactive, step-by-step technical support investigation or root-cause analysis with related Jira/Confluence context and optional DB queries.
disable-model-invocation: true
---

Investigate the support Jira ticket by interviewing the user relentlessly until you reach a shared understanding of the root cause and next steps. Map this as an **investigation tree**: every decision branches into the decisions that hang off it.

The **frontier** is every decision whose prerequisites are already settled: the questions you can ask _now_ without guessing at answers you haven't heard yet. Put the frontier to the user **one decision per message**: pick the decision that unblocks the most of the tree, present it with your recommendation, and wait for the answer before showing the next.

Format each decision like so:

```
**Decision N: <short title>**

<only the context this decision needs, a line or two each: what was found, the gap, why it matters>

- **A (recommended):** <option>, <one-line reason>
- **B:** <option>
- **C:** <option>

A, B or C?
```

Ask in plain text; never use the AskQuestion tool. Show any external comment or page edit verbatim inside the decision it belongs to.

Each answer reshapes the tree: settled decisions push the frontier outward and unblock decisions that depended on them. Recompute the frontier and present the next decision. A decision whose answer depends on one still open waits for it.

Finding _facts_ is your job, never the user's. Fetch the support Jira ticket (summary, description, comments) and search the `olivia-core` and `olivia` repositories (`/Users/assaf.gorovici/paradox/olivia-core` and `/Users/assaf.gorovici/paradox/olivia`) to verify behavior, code paths, feature flags, settings, and error conditions. You may also search for related Jira tickets and Confluence pages via the Jira MCP for additional context and prior findings, but **always treat the codebase (`olivia-core` and `olivia`) as the source of truth and highest priority** — verify any claim from Jira or Confluence against the code and trust the code whenever they conflict. When a frontier decision needs a fact from the Jira ticket, `olivia-core`, `olivia`, related Jira/Confluence pages, or other tools, dispatch a sub-agent to find it; don't ask the user for anything you could look up yourself. Don't block on it: only the decisions downstream of a running exploration wait for its report; present another frontier decision meanwhile. The _decisions_ are the user's: put each to them and wait. If checking a finding shows it is not an issue, say so plainly and drop it instead of presenting it as a choice. When checking live database state would help unblock or advance the investigation, you may also suggest relevant read-only SQL queries, clearly stating whether each query targets `applydb` or `highio` (never join across the two; verify table placement in `olivia-core/src/aicore/db_router/aurora_router.py`).

The session is done when the frontier is empty: every branch of the investigation tree visited, nothing left silently assumed. Do not act on it until the user confirms you have reached a shared understanding.
