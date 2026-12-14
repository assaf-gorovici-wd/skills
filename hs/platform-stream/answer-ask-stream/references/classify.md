# Classify — pick a topic

Supported topics. Score Topic A and Topic B independently, then use **Decide**:

1. **Long-running workflow** — `setup_integration`, `historical_export`, `readapt` for `integration_long_running_jobs`.
2. **Integration incident** — entity sync delay, unhealthy application, or OOM / resource pressure. Hand off to `integration-investigate`.
3. Anything else is **out of scope**.

## Topic A — Long-running workflow

If **any** of these match anywhere in the thread text, blocks, or link URLs, record Topic A:

- The words `setup_integration`, `historical_export`, `historical export`, `readapt`, `re-adapt`, `aggregation` (case-insensitive).
- A URL pointing to any `argoworkflows-*.omcomcom.com` host (matches production, preprod, and dev cells — e.g. `argoworkflows-0001.production.omcomcom.com`).
- A URL pointing to an Argo workflow template name that starts with `setup-integration-`, `historical-export-`, `readapt-`, or `finish-him-`.
- Explicit mention of failing / stuck workflows for an account + cell combination (`Client:`, `Env:`, `Cell:` pattern), when combined with any of the above.
- A link into the `integration_long_running_jobs` GitHub repo.

## Topic B — Integration incident (`integration-investigate`)

If **any** of these match in the thread text, blocks, or link URLs, record Topic B. A Groundcover / Grafana / Jira URL **alone** is not enough — it must come with at least one of the signals below:

- **Entity sync delay:** `sync delay`, `sync lag`, `delayed sync`, `not synced`, `entities delayed`, `applications not appearing`, `reqs not in HiredScore`, `time_to_integration_saved`, "new application hasn't shown up", "update isn't propagating".
- **Unhealthy application / pod:** `CrashLoopBackOff`, `ImagePullBackOff`, `ErrImagePull`, `Pending` / `Unschedulable` (pod), readiness probe failing, repeated pod restarts, degraded workload in an `integration-*` namespace.
- **OOM / resource pressure:** `OOMKilled`, `OOM`, `out of memory`, memory limit, CPU throttling, `MemoryError` on `hs_export` / `squid` / `hs_workflows`. `WorkerLostError` counts **only when paired with one of the above or with pod restarts**.
- **Pipeline workers (not the Argo runner):** failing or stuck `hs_export`, `squid`, or `hs_workflows` tasks for an account, when there is **no** Argo workflow URL and **no** Topic A keyword.

## Decide

- Topic A only → Phase 3a.
- Topic B only → Phase 3b.
- Both → "Both match" below.
- Neither → out of scope.

## Both match

If Topic A **and** Topic B both have strong signals, **ask the user** (`AskQuestion`) which playbook to run:

- "Long-running workflow (setup_integration / historical_export / readapt)"
- "Integration incident (sync delay / unhealthy app / OOM)"

Default if they decline or AskQuestion is unavailable: **Topic A** — a Topic A signal already matched (any Topic A keyword, Argo URL, workflow template name, or `integration_long_running_jobs` link), which is why this section ran.

Do not run both playbooks in the same turn.

## Out of scope

If neither topic matches (e.g. adaptation-rule how-to, ATS connector internals, infra / k8s topology with no integration-worker symptom), stop and report:

> `answer-ask-stream` currently handles long-running workflow questions (`setup_integration`, `historical_export`, `readapt`) and integration incidents that `integration-investigate` covers (entity sync delay, unhealthy application, OOM / resource pressure). This thread is about `<short topic summary>` — open the skill in `hs-ai-knowledge` and extend it, or hand the thread to the right owner.

Offer `AskQuestion` options: "proceed anyway on best-effort basis" / "stop here".

## Ambiguous cases

If the topic is unclear, **ask the user** (`AskQuestion`) whether the question is about:

- setup_integration / historical_export / readapt / aggregation
- entity sync delay / unhealthy application / OOM
- something else

Proceed based on their answer. Do not guess silently.

## After Topic A — KB vs Incident

Once you know the question is a long-running workflow question, decide **which kind**:

- **KB question** — answerable from the KB and the repo code alone. No live-system state is needed. Examples:
  - "How do I retry a failed readapt?"
  - "What's the batch size in readapt?"
  - "What does step X do in historical_export?"
  - "When does aggregation run?"
  - "Where is the `process_id` injected?"

  Signals: phrasing like "how do I", "how does", "what is", "where is", "when does", "can I", "is there a way"; **no** Argo/Groundcover/CircleCI/Jira URLs in the thread (or URLs only as general references, not as evidence of a failure); no pasted error messages.

- **Incident question** — something is broken / stuck / unexpected and requires looking at live-system evidence to answer. Examples:
  - "historical_export is failing with error X"
  - "workflow stuck at step Y for client Z"
  - "setup_integration keeps erroring"

  Signals: Argo / Groundcover / CircleCI / Jira URLs in the thread; pasted error text; the `Client: ... / Env: ... / Cell: ...` triad; words like *failing*, *stuck*, *error*, *not working*, *keeps retrying*.

**Why this matters:** KB questions must **not** open Argo / Groundcover / CircleCI links — that is noise for a docs question and wastes time. Incident questions **must** open them.

If you cannot decide, ask the user with `AskQuestion` ("KB/how-to question" vs "something is broken"). Default to **KB question** when there are zero evidence URLs and zero pasted error text.

Then continue to **Phase 3a**.

## After Topic B

Do **not** load the `integration_long_running_jobs` KB. Continue to **Phase 3b** (`references/integration-investigate-handoff.md`).
