# Gather evidence

Use this file only for **Topic A** (long-running workflow). If Phase 2 classified the thread as an **integration incident**, skip this file and read `references/integration-investigate-handoff.md` instead.

## 0. Scope this phase to the question type

From Phase 2 you know whether this is a **KB question** or an **incident question** (see `classify.md`).

- **KB question** — do **step 1 only** (load the KB and read the relevant repo code). Skip steps 2 and 3 entirely. Do **not** open Argo / Groundcover / CircleCI / Jira URLs, even if they appear in the thread — they are references, not evidence, for this kind of question.
- **Incident question** — do steps 1, 2, and 3 in order. Load the KB first so you know what "normal" looks like, then mine the evidence links.

If you are unsure, ask the user. Default to KB-only when there are zero failure-evidence URLs and zero pasted error text.

## 1. Load the workflow knowledge base

The canonical KB lives in the `integration_long_running_jobs` repo and uses progressive disclosure: a
small always-read spine plus on-demand topic files. Do **not** read every topic — read the spine,
then only the topic(s) it routes you to.

- `docs/integration-kb/index.md` — the spine (architecture, workflow types, Argo <-> Python coupling
  table, trigger model, cross-repo contract, hard rules, and a **routing table**). Always read this.
- `docs/integration-kb/topics/*.md` — load only the topic(s) the spine routes you to. Available:
  `readapt.md`, `historical-export.md`, `setup-integration.md`, `spotlight-grades.md`,
  `argo-templates.md`, `contracts.md`, `testing.md`, `failure-runbook.md`.

**How to find the repo on disk:**

1. Prefer `~/hiredscore/git/integration_long_running_jobs/` if it exists.
2. Otherwise, ask the user for the absolute path (one `AskQuestion`) — common alternates are `~/workspace/integration_long_running_jobs/`, `~/hs/integration_long_running_jobs/`, etc.
3. If the repo is not cloned on the user's machine, stop with a message asking them to clone `HiredScore/integration_long_running_jobs` and rerun.

**Read at minimum:**

- `docs/integration-kb/index.md` (the spine).
- The topic file the spine's routing table maps to the thread's workflow — for the Phase 1 topics
  that is `setup_integration → topics/setup-integration.md`, `historical_export →
  topics/historical-export.md`, `readapt → topics/readapt.md`. For an incident question, also read
  `topics/failure-runbook.md`.

Do **not** read topics the routing table does not point to, and do **not** re-read files you've
already read in this session.

## 2. Extract URLs from the thread

Walk every message returned in Phase 1, including the root and all replies. Pull URLs from both `text` and `blocks[].elements[].elements[].url`. Classify each URL by host:

| Host pattern | Category | Primary handler |
|--------------|----------|-----------------|
| `argoworkflows-*.omcomcom.com` | Argo workflow run | `cursor-ide-browser` |
| `app.groundcover.com` | Groundcover logs / traces | `groundcover` MCP if present, else `cursor-ide-browser` |
| `*.circleci.com` | CircleCI build | `circleci` MCP if present, else `cursor-ide-browser` |
| `jira*.workday.com`, `*.atlassian.net` | Jira ticket | `jira` MCP if present, else ask the user |
| `github.com/HiredScore/*` | Code / PR | read locally if repo is cloned; else `gh` CLI (`gh pr view`, `gh api ...`) |
| Anything else | Misc | `cursor-ide-browser` on a best-effort basis |

For each URL, record: the category, what you extracted, and the source message `ts` (so you can cite the Slack reply it came from).

## 3. Per-category handlers

### Argo (`argoworkflows-*.omcomcom.com`)

Open with `cursor-ide-browser` (`browser_navigate` → `browser_snapshot`). Extract:

- Workflow name and template (e.g. `setup-integration-main-XXXX`, `historical-export-main-XXXX`).
- Overall status (`Succeeded` / `Failed` / `Running` / `Error`).
- Which **step** failed — Argo shows this as a red node in the DAG; pull the step name and any inputs/outputs visible on its panel.
- Any `message:` field on the failed step.

Cross-reference the failing step name against the KB's sections on that workflow's step graph — most common failures have a known explanation there.

### Groundcover (`app.groundcover.com/logs?...`)

If `groundcover` MCP is available: parse the URL's query string to extract the filters (`namespace`, `src_cluster`, `level`, `selectedLogId`, `start`, `end`) and run the equivalent query through the MCP. Pull 10–20 representative log lines.

If not available: open the URL with `cursor-ide-browser` and snapshot the visible log lines. If the page requires interactive auth, fall back to: "Paste the top 5–10 error log lines here and I will continue."

### CircleCI (`*.circleci.com`)

If `circleci` MCP is available: use it to fetch the job status, failing step, and last ~50 lines of output. Otherwise browser fallback; otherwise ask the user to paste the failing step output.

### Jira

If `jira` MCP is available: fetch the issue summary, status, assignee, and the last 3 comments. Otherwise ask the user to paste the summary. Jira keys in the thread text (pattern `[A-Z]+-\d+`) are often mentioned without a full URL — extract those too.

### GitHub

Prefer local repo reads. If the link is to a PR, `gh pr view <number> --repo HiredScore/<repo>` gives a concise summary. If to a commit, `git -C <repo> show <sha> --stat`.

## 4. Assemble the evidence set

For Phase 4, you need:

1. The **question** — a 1–2 sentence distillation of what the thread is actually asking.
2. A list of **facts from the KB** relevant to that question (section references, not full copies).
3. A list of **facts from the evidence links** you opened (each with the source URL and the Slack message `ts` it came from).
4. A list of **gaps** — things you would have wanted to check but could not (missing MCP, auth-walled page, link broken).
