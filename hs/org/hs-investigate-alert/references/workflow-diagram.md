# hs-investigate-alert — Workflow Diagram

```mermaid
flowchart TD
    START([🚨 Alert / Incident Input]) --> P1

    subgraph P1["Phase 1 — Setup<br/>🤖 generalPurpose subagent (cheap/fast preferred; session fallback)"]
        P1A[Read env: MCP_GROUNDCOVER_BACKEND_ID]
        P1B[Verify MCP connections:<br/>Slack ✓ Groundcover ✓ Jira? Sentry?]
        P1C{Blockers?}
        P1A --> P1B --> P1C
    end

    P1C -->|No| P2
    P1C -->|Yes| BLOCK[🛑 Stop until resolved<br/>or user approves]
    BLOCK --> P2

    subgraph P2["Phase 2 — Social<br/>🤖 generalPurpose subagent | MCPs: Slack, Jira, Confluence"]
        P2A[Fetch alert from Slack / Jira link]
        P2B[Lock scope variables:<br/>time range, backend, cluster,<br/>namespace, workload, account]
        P2C[Check for known playbook match]
        P2D[Expand Slack context:<br/>channel history, related channels]
        P2E[Fetch Confluence runbooks if linked]
        P2F[Consolidate social_hypothesis<br/>from human signals]
        P2G[Assess alert health:<br/>firing / resolved / flaky]
        P2A --> P2B --> P2C --> P2D --> P2E --> P2F --> P2G
    end

    P2 --> SCOPE{Scope vars<br/>complete?}
    SCOPE -->|No| ASK["AskQuestion to resolve<br/>missing variables<br/>🧑 Main Agent"]
    ASK --> SCOPE
    SCOPE -->|Yes| PLAYBOOK{Playbook<br/>match?}
    PLAYBOOK -->|Yes| P4
    PLAYBOOK -->|No| P3

    subgraph P3["Phase 3 — Parallel Investigation (launched simultaneously)"]
        direction LR
        subgraph REPOS["🤖 generalPurpose subagent<br/>Repos Researcher<br/>Tools: shell, git, file-read only (NO MCPs)"]
            R1[Add repos to workspace]
            R2[Map cross-repo dependencies]
            R3[Review commits in alert window]
            R4[Check dependency version bumps]
            R5[Trace stack frames to code]
            R6[Form code-based hypothesis]
            R1 --> R2 --> R3 --> R4 --> R5 --> R6
        end
        subgraph OBS["🤖 generalPurpose subagent<br/>Observability Analyst<br/>MCPs: Groundcover + Sentry only"]
            O1[Verify/switch Groundcover region]
            O2[Run alert metric query]
            O3[Query logs for errors]
            O4[Check Sentry exceptions]
            O5[Query traces for HTTP/DB failures]
            O6[Check K8s pod health]
            O7[Query adjacent metrics]
            O8[Form observability hypothesis]
            O1 --> O2 --> O3 --> O4 --> O5 --> O6 --> O7 --> O8
        end
    end

    P3 --> P4

    subgraph P4["Phase 4 — Synthesis<br/>🧑 Main Agent (no subagents, no tools — pure reasoning)"]
        S1[Compare 3 hypotheses:<br/>Social vs Repos vs Observability]
        S2[Build unified causal chain:<br/>trigger → mechanism → alert]
        S3[Apply depth check:<br/>Can you still ask 'why now'?]
        S4[Draft full report with<br/>confidence: pending]
        S1 --> S2 --> S3 --> S4
    end

    P4 --> P5

    subgraph P5["Phase 5 — Reviewer<br/>🤖 generalPurpose subagent (no MCPs, no tools — pure reasoning)"]
        V1[Correlate commits with<br/>metric timeline]
        V2[Root cause depth check]
        V3[Evidence consistency audit]
        V4[Timeline alignment check]
        V5[Evaluate alternative hypotheses]
        V6[Assign confidence score 1–5]
        V7{Verdict}
        V1 --> V2 --> V3 --> V4 --> V5 --> V6 --> V7
    end

    V7 -->|"proceed"| P7
    V7 -->|"revisit"| P6

    subgraph P6["Phase 6 — Follow-up (one time only)<br/>🤖 Targeted generalPurpose subagents (parallel)"]
        F1[Launch only subagents relevant<br/>to identified gaps]
        F2["Re-run Reviewer subagent<br/>with updated evidence"]
        F1 --> F2
    end

    P6 --> P7

    subgraph P7["Phase 7 — Final Report<br/>🧑 Main Agent (no MCPs — writing only)"]
        RPT1["1. Alert context table"]
        RPT2["2. Root cause + confidence"]
        RPT3["3. Proof narrative with links"]
        RPT4["4. Causal chain table"]
        RPT5["5. Suggested fix"]
        RPT6["6. Evidence tables"]
        RPT7["7. Exception/error line"]
        RPT8["8. Code/repos analysis"]
        RPT9["9. Recent code changes"]
        RPT1 --> RPT2 --> RPT3 --> RPT4 --> RPT5 --> RPT6 --> RPT7 --> RPT8 --> RPT9
    end

    P7 --> DONE([✅ Report delivered to user])

    style P1 fill:#e3f2fd
    style P2 fill:#fff3e0
    style P3 fill:#e8f5e9
    style P4 fill:#f3e5f5
    style P5 fill:#fce4ec
    style P6 fill:#fff8e1
    style P7 fill:#e0f7fa
```

## Agent Summary

| Phase | Agent | Type | Allowed Tools |
|-------|-------|------|---------------|
| 1 — Setup | generalPurpose subagent (cheap/fast preferred; session fallback) | Subagent | Shell/env only (no MCPs) |
| 2 — Social | generalPurpose subagent | Subagent | Slack, Jira, Confluence MCPs |
| 3a — Repos Researcher | generalPurpose subagent | Subagent | Shell, git, file-read (no MCPs) |
| 3b — Observability Analyst | generalPurpose subagent | Subagent | Groundcover, Sentry MCPs |
| 4 — Synthesis | **Main Agent** | Coordinator | None (pure reasoning) |
| 5 — Reviewer | generalPurpose subagent | Subagent | None (pure reasoning) |
| 6 — Follow-up | Targeted generalPurpose subagents | Subagent(s) | Depends on gap |
| 7 — Final Report | **Main Agent** | Coordinator | None (writing only) |
