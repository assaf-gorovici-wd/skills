---
name: hs-investigate-alert
description: >-
  Investigate critical alerts and incidents end-to-end: gather context from Slack and Jira,
  query Groundcover metrics, analyze logs/traces/events and K8s pod health, correlate with
  optional Sentry exceptions, review recent commits and dependency changes across workspace
  repos, map cross-repo dependencies, detect flaky alerts, and produce a root-cause report
  with clickable evidence links. Use when a critical alert fires, an incident is reported,
  the user asks to investigate or triage an alert, or on-call needs help diagnosing a
  production issue.
---

# hs-investigate-alert

> **This is a live incident. Speed matters.** Every minute without a diagnosis is a minute the issue stays open. Move through phases as fast as possible — launch subagents immediately, do not narrate your plan, do not ask clarifying questions unless a scope variable is genuinely missing. Bias toward action.

The main agent **coordinates subagents only** — it does not call any MCP tools directly and does not perform investigation steps itself. All data gathering and review is delegated to specialized subagents launched via the `Task` tool. The main agent's only job is to orchestrate, pass context between subagents, and write the final report.

**Speed rules:**
- Never ask a question that can be inferred. Only use `AskQuestion` when a scope variable is truly ambiguous and the investigation cannot proceed without it.
- Do not produce status updates between phases. Show the report when it is ready.
- Do not run extra subagents, stick to the written phases and don't add extra phases or extra investigation. It's better to say you don't know than to let the user wait.

## AskQuestion (always use for structured user choices)

Use the **`AskQuestion`** tool for **all** structured decisions in this workflow.

**Rules:**

1. **Invoke `AskQuestion`** — do not narrate that you "cannot" use it or that plain text is a substitute. If the tool is in your available tools, use it.
2. **Only** if `AskQuestion` is genuinely not present in the session's tool list, ask the same options in **one** concise message (no meta-commentary about tools).

---

## Phase 1 — Setup Subagent

Read [references/setup.md](references/setup.md) and pass its **full content** to a `generalPurpose` subagent. Prefer a cheap, fast model available at runtime without hard-coding a model slug; if no suitable model can be selected, inherit the current session model.

**Subagent constraints:** may only call lightweight MCP connectivity test calls (e.g. `list_channels`, `list_workloads`). Must not run any investigation or data-gathering queries.

**Subagent tasks (from setup.md):**
- Read and report `MCP_GROUNDCOVER_BACKEND_ID` from the environment.

**Subagent must return:**
```
backend_id: <value or "not set">
issues: <list of any blockers, or empty>
```

Also inform the user (in the main agent's message, not the subagent) which MCP servers are required before investigation can proceed, per the table in setup.md.

**IF THERE ARE BLOCKERS IN THE SETUP OUTPUT, DO NOT CONTINUE UNTIL RESOLVED OR THE USER APPROVES PROCEEDING WITHOUT.**

---

## Phase 2 — Social Subagent (Slack + Jira only)

Read [references/social.md](references/social.md) and pass its **full content**, along with the user's original alert input and the `backend_id` from Phase 1, to a `generalPurpose` subagent.

**Subagent constraints:** may only use **Slack**, **Jira**, and **Confluence** MCPs. No Groundcover, no Sentry, no file reads.

The subagent's tasks and return block are defined in `social.md`.

If any scope variables in the return block are unknown, use **`AskQuestion`** (in the main agent) to resolve them before proceeding to Phase 3. Do not proceed with unknown scope variables.

If `playbook_match` is not `"none"`, read the matching playbook file (e.g. [references/alerts/argocd-degraded.md](references/alerts/argocd-degraded.md)) before launching Phase 3. Pass its full content to each Phase 3 subagent as supplemental guidance so they incorporate its steps into their investigation. Do not skip Phase 3.

If the repos only return ops-workflows/git-ops, ask the user if he wants to add any other repo to the investigation.

---

## Phase 3 — Parallel Investigation

Once Phase 2 returns a complete context block, launch **both subagents in a single message** (parallel Task calls).

### Repos Researcher (no MCPs)

Read [references/repos-researcher.md](references/repos-researcher.md) and pass its **full content**, along with the full Phase 2 context block (including `social_hypothesis`), to a `generalPurpose` subagent.

**Subagent constraints:** must not call any MCP tools. Only shell, git, and file-read tools are allowed.

The subagent's tasks and return block are defined in `repos-researcher.md`.

### Observability Analyst (Groundcover + Sentry only)

Read [references/observability-analyst.md](references/observability-analyst.md) and pass its **full content**, along with the full Phase 2 context block (including `social_hypothesis`, time range, cluster, namespace, workload, backend_id), to a `generalPurpose` subagent.

**Subagent constraints:** may only use **Groundcover** and **Sentry** MCPs. No Slack, no Jira, no git, no file reads.

The subagent's tasks, region-switching instructions, and return block are defined in `observability-analyst.md`.

---

## Phase 4 — Synthesis

The main agent reads all Phase 2 & 3 outputs and forms a unified story. No subagents are launched here — this is pure coordinator reasoning.

**Steps:**

1. **Consider all three hypotheses.** You have: the Social hypothesis (what dev said / announced), the Repos Researcher hypothesis (code evidence), and the Observability Analyst hypothesis (runtime signals). Ask:
   - Do any two agree? Agreement across independent data sources is a strong signal.
   - Does one analytical hypothesis explain what the other left as "unclear — needs correlation"?
   - Where do they conflict, and which has stronger evidence?

2. **Build the causal chain.** Combine what both subagents found into a single ordered chain from trigger → mechanism → alert. Every link must be grounded in evidence from at least one subagent. Gaps are allowed but must be named.

3. **Propose a root cause.** Apply the depth check to your own conclusion before proceeding:
   > **Can you still ask "but why did this start happening at this specific time?"**
   If yes, the causal chain is incomplete. Name the missing link rather than papering over it, or think of an alternate theory. Make sure to not check stuff yourself, only use the hypothesises and info from Phase 2 & 3.

4. **Draft the full report.** Read [references/output.md](references/output.md) and write all sections using the evidence gathered so far. Use `confidence: pending` in section 1 — the Reviewer will supply the final score.

This draft report, along with all raw Phase 3 outputs, is passed to Phase 5.

---

## Phase 5 — Reviewer Subagent

Read [references/reviewer.md](references/reviewer.md) and pass it, together with the Phase 4 draft report and all raw Phase 3 outputs, to a `generalPurpose` subagent.

**Subagent constraints:** no MCPs, no file reads, no shell. Pure reasoning only.

**Pass to the subagent:**
- The full content of `reviewer.md`
- The Phase 4 draft report (full text)
- All Phase 3 Repos Researcher raw output (including its hypothesis)
- All Phase 3 Observability Analyst raw output (including its hypothesis)
- The Phase 2 context block (including `social_hypothesis`) and output

The subagent's tasks, confidence scoring table, and return block are defined in `reviewer.md`.

The main agent uses the `confidence` score in the report (section 1). If `reviewer_verdict` is `"revisit"`, the main agent **must** run Phase 6 unless the gaps are immaterial and the main agent can explain why.

---

## Phase 6 — Optional follow-up round (one time only)

If the Reviewer returns `reviewer_verdict: "revisit"` (or the main agent identifies critical gaps independently), launch **one additional parallel round** of the investigation subagents with narrowly scoped follow-up tasks. Choose only the subagents relevant to the identified gaps — you do not need to run all three.

**Rules:**
- Launch all needed follow-up subagents **in a single message** (parallel).
- Each subagent receives only the targeted question(s) and the Phase 2 context block — not the full instructions again.
- **This round happens at most once.** Do not request further rounds, even if gaps remain. State remaining uncertainties in the report instead.
- If the Reviewer returned `reviewer_verdict: "proceed"` and the main agent agrees, skip this phase entirely.

**After Phase 6 subagents complete**, run the Reviewer Subagent **one more time** with the updated evidence to obtain a final confidence score. The Reviewer's final `confidence` score is what appears in the report.

---

## Phase 7 — Final Report

Revise the Phase 4 draft report to incorporate the Reviewer's feedback and any Phase 6 findings. Replace `confidence: pending` with the Reviewer's final score. The main agent writes the final report — no MCPs are allowed at this step.

---

## Investigation guardrails

Apply these throughout the workflow.

### Sequential execution

Complete each phase fully before moving to the next. If a subagent uncovers new leads, add a follow-up task for the appropriate subagent.

### No premature conclusions

Do not stop investigating when you find the first plausible explanation. Verify it against the timeline. If the explanation doesn't match the timing, request a targeted follow-up from the relevant subagent.

### Anti-hallucination rules

- Do not infer root cause from a single log line.
- Do not infer deploy causality without time alignment.
- **Recent commits:** listing a commit is **not** proof it caused the incident — mark **"possibly related"** only when **time + touched code** plausibly match; otherwise say **no likely regression in git window**.
- Prefer **inconclusive** over weak certainty.
- If there is not enough data to justify a root cause, say so explicitly. Do not invent causality.
