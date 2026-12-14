---
name: hs-handle-comments
description: SDLC step 6 — triage open PR comments, apply fixes, and post replies.
disable-model-invocation: true
---

# hs-handle-comments

Triage all open PR comments in three batched phases: first collect all decisions from the user, then implement all changes, then post all responses. **Step 6** (final step) of the SDLC lifecycle.

## AUTOPILOT mode

When the parent is `hs-sdlc-autopilot` or the invoker sets **`AUTOPILOT=1`**:

- **Do not** run interactive Phase 1 or Phase 2 waits. Decide **accept** or **reject** for every actionable comment (never `skip`); implement accepted fixes; post all replies; commit/push as needed.
- Follow the parent skill’s **Autonomous `hs-handle-comments`** section when present.
- Log each decision for the parent `decisions.md` / audit report.
- If there are no actionable comments, report that and return (not an error).

Standalone `/hs-handle-comments` keeps Phase 1–2 user gates below.

## When to Use

- User says `/hs-handle-comments`, "address my PR comments", or "respond to review feedback"
- A PR is open on the current branch
- Reviewer feedback has arrived

> Note: this skill **does not** monitor CI or run automated code review. CI monitoring is handled by `hs-submit-pr` Step 8. For automated code-quality review of a PR diff, use the separate [`review-pr`](../../org/review-pr/SKILL.md) skill.

---

## Step 1 — Identify the PR

- If the current branch has an open PR, use it: `gh pr view --json number,title,url,author`.
- If that fails (no PR on current branch), ask the user for a PR URL or number.
- Extract `{owner}`, `{repo}`, and `{number}` for use in API calls.

## Step 2 — Fetch all open comments

Fetch **all three** comment sources in parallel:

### 2a — Inline review threads (GraphQL)

```bash
gh api graphql -f query='{ repository(owner: "{owner}", name: "{repo}") { pullRequest(number: {number}) { reviewThreads(first: 50) { nodes { id isResolved path line startLine comments(first: 10) { nodes { id databaseId author { login } body createdAt replyTo { id } } } } } } } }'
```

Filter to threads where `isResolved` is `false`. Only triage top-level comments (where `replyTo` is null); include follow-up replies as context.

### 2b — PR-level issue comments (REST)

These are the free-standing comments posted in the conversation tab (not part of a review).

```bash
gh api --paginate repos/{owner}/{repo}/issues/{number}/comments --jq '.[] | {id: .id, author: .user.login, body: .body, created_at: .created_at}'
```

### 2c — PR review summary bodies (REST)

The **general comment on the PR** — the top-level summary a reviewer writes when submitting a review (Approve / Comment / Request changes). This is distinct from inline threads and issue comments and lives on the reviews endpoint:

```bash
gh api --paginate repos/{owner}/{repo}/pulls/{number}/reviews --jq '.[] | select(.body != "" and .state != "DISMISSED" and .state != "PENDING") | {id: .id, author: .user.login, body: .body, state: .state, created_at: .submitted_at}'
```

Keep only reviews with a non-empty `body` (a review can approve with no summary text), and drop reviews whose `state` is:
- `DISMISSED` — that feedback was already resolved and should not resurface in the queue.
- `PENDING` — the caller's own unsubmitted draft review; it has `submitted_at: null` (which would break the Step 3 sort) and is not real feedback.

The `state` (`APPROVED`, `CHANGES_REQUESTED`, `COMMENTED`) is useful context to show the user.

For the **PR-level** sources (`2b` and `2c`), filter out:
- Comments/reviews authored by the PR author (their own replies, not review feedback)
- Pure progress/status comments (e.g. "🟢 Step completed" checklists)
- Short, non-actionable acknowledgements — e.g. an `APPROVED` review whose body is just "LGTM", "👍", or similar. There is nothing to triage and (under AUTOPILOT) nothing to reply to.

Do **not** apply the PR-author filter to `2a` inline threads: the top-level triage rule there already excludes author-authored threads, and author follow-up replies must stay as context (see 2a).

If there are no comments from any source to triage, inform the user and stop.

## Step 3 — Build a unified queue

Merge all three lists into a single chronological queue, tagging each item:
- `[inline]` — from a review thread, has file/line context
- `[pr-comment]` — a PR-level issue comment, no file context
- `[review]` — a review summary body (the general comment on the PR), no file context; show its `state` too

Normalise timestamps before sorting (GraphQL uses `createdAt`; both the 2b and 2c REST projections already output `created_at`).

For `[pr-comment]` and `[review]` items that contain multiple distinct points (e.g. P1 bug + P3 suggestion), split them into separate queue items now.

**De-duplicate `[review]` against `[inline]`.** A review summary body usually restates the inline findings submitted with that same review, so those points would otherwise enter the queue twice (once as `[review]`, once as `[inline]`). When a `[review]` body restates unresolved inline threads from the **same review/author**, keep the `[inline]` items (they carry file/line context and are resolvable) and drop the duplicated summary points. Only keep `[review]` points that are **not** already covered by an inline thread.

**Avoid re-presenting handled PR-level items.** `[pr-comment]` and `[review]` items have no `isResolved` flag, so on a re-run they would resurface for the life of the PR (bots post a fresh review body every round). Skip any `[pr-comment]`/`[review]` item that the PR author has already responded to — i.e. there is a later author reply/comment quoting or addressing it — and prefer reviews submitted after the author's last reply.

---

## Phase 1 — Collect all decisions from the user

Present **all** comments in the queue one after another in a single response — no waiting between them. For each comment:

**For `[inline]` comments**, show:
- **File & lines**: path and line range
- **Reviewer**: author login
- **Comment**: full text including follow-up replies in the same thread

**For `[pr-comment]` and `[review]` comments**, show:
- **Reviewer**: author login (for `[review]`, also the review **state**: approved / changes requested / commented)
- **Comment**: full text (summarise if very long, but quote the actionable parts in full)

Then a concise **pros/cons** analysis of the suggestion:
- Read relevant source code before analyzing inline comments.
- **Pros**: benefits of adopting the suggestion.
- **Cons**: costs or risks.

After presenting all comments, ask the user for a decision on each one in a single message:

```
For each comment below, reply with: accept / reject / skip

1. [inline] path/to/file.py:42 — @reviewer: "..." → your call?
2. [pr-comment] @reviewer: "..." → your call?
3. ...
```

Wait for the user to reply with all decisions before proceeding.

---

## Phase 2 — Implement all accepted changes

For every comment the user marked **accept**:

1. Propose a concrete fix plan for all accepted items together (files to change, what to do).
2. Wait for user approval of the full plan.
3. Implement all fixes.

For **rejected** items, draft all reply messages now (to be posted in Phase 3). Show drafts to the user and wait for approval before posting.

---

## Phase 3 — Post all responses to the PR

After all code changes are committed, post replies for every accepted and rejected comment:

**Accepted — inline review thread reply:**
```bash
gh api repos/{owner}/{repo}/pulls/{number}/comments --method POST \
  --field body="<reply text>" \
  --field in_reply_to=<comment_databaseId>
```

Format:
```
> **<point title>** (from @<reviewer>)

Fixed in `<commit-sha>` — <one-line summary>.
```

**Accepted — PR-level issue comment or review-body reply** (GitHub does not support threaded replies for `[pr-comment]` or `[review]` items — post a new top-level PR comment quoting the relevant part):
```bash
gh api repos/{owner}/{repo}/issues/{number}/comments --method POST \
  --field body="<reply text>"
```

**Rejected — same endpoints as above:**
```
> **<point title>** (from @<reviewer>)

<explanation of why the suggestion was not adopted>
```

**Skipped** — no reply posted.

Post all replies in one pass before reporting back to the user.

---

## Step 7 — Summary

After all phases complete, show:
- How many were accepted, rejected, and skipped
- Files changed and commits made

## Guidelines

- **Phase 1 is a single interaction** — present all comments and collect all decisions in one exchange. (**AUTOPILOT:** decide accept/reject yourself; no user wait.)
- **Phase 2 is a single interaction** — present the full fix plan, get approval, then implement everything. (**AUTOPILOT:** implement without plan approval.)
- **Phase 3 is non-interactive** — post all replies in one pass, no prompting.
- Always **read the relevant source code** before presenting pros/cons for inline comments (or before deciding under AUTOPILOT).
- Never post a reply or make code changes without explicit user approval — **except under AUTOPILOT**, where the parent authorizes decide/implement/commit/push/reply.
- Keep pros/cons concise and grounded in the actual codebase.
- When drafting rejection replies, be professional and explain the reasoning clearly.
