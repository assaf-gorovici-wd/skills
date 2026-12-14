---
name: design-review
description: >-
  Review technical design documents for completeness, consistency, and quality
  against the HiredScore / HS Infrastructure design template. Use when the user
  asks for a design review, design doc review, architecture review, uses
  /design-review, or provides a Confluence URL, attached file, repo path, or
  pasted design doc for feedback before implementation, or asks to add a team
  learning from a past design review.
---

# Technical Design Review

Review **technical design documents** (not UX/Figma). Output structured, actionable feedback the author can use before implementation.

**Canonical template:** [HS Infrastructure Design Template](https://confluence.workday.com/display/HSINFRA/Design+Template)

**Detailed checklist:** [references/design-review-checklist.md](references/design-review-checklist.md)

**Team learnings (required):** [references/team-learnings.md](references/team-learnings.md) — pitfalls from past designs; **read on every review** and extend when the team captures new lessons.

**Related authoring skill:** `hs-create-design-document` (org scope) — use that to *write* docs; this skill *reviews* them.

---

## How users invoke this skill

Tell users there are **two ways** to start; the agent must follow the gate in **Step 0** before reviewing.

### Option A — One message (preferred)

Invoke the skill **with the document in the same message**:

```text
/design-review

https://confluence.workday.com/display/.../My+Design+Doc
```

Or any of:

- **Confluence URL** in the message
- **Attached file** (PDF, markdown, doc export)
- **Repo path** (workspace must include that repo): `docs/design-feature-x.md`
- **Pasted markdown** in the chat body

### Option B — Skill first, document second

```text
/design-review
```

If the user did **not** include a URL, attachment, file path, or pasted body, **do not start the review**. Reply once with:

```markdown
To run a design review, provide the document in one of these ways:

1. **Confluence** — paste the page URL (if I cannot read it, I will ask you to paste the page content or attach an export).
2. **File** — attach the design doc here, or give a path in your open repo (e.g. `docs/design-my-feature.md`).

Reply with the URL, attachment, or path and I will continue.
```

Wait for the user's next message, then proceed from **Step 1**.

---

## Step 0 — Document gate (required)

Before **Step 1**, confirm the user supplied a reviewable document:

| Provided? | Action |
|-----------|--------|
| Confluence URL, attachment, repo path, or pasted body in this or the prior turn | Continue to **Step 1** |
| Only `/design-review` or vague "review my design" with no source | Send the **Option B** prompt above and **stop** |

Do not infer or fabricate document content.

---

## Step 1 — Load the document

Load from what the user provided:

1. **Confluence URL** — Try browser/MCP or fetch. If unreadable (auth, timeout), ask once: paste page content or attach an export; then continue when provided.
2. **Attached file** — Read the attachment from the conversation.
3. **Repo path** — Read the file from the workspace (full file, not diff-only).
4. **Pasted markdown** — Use the pasted body.

Identify **scope**: repos/services named, environments, and what is explicitly out of scope.

---

## Step 2 — Review against the standard and team learnings

**Always read** [references/team-learnings.md](references/team-learnings.md) before reviewing. For **each** learning (`L1`, `L2`, …), decide if it applies to this design (by tags, scope, and content). If it applies and the doc does not address it, raise a finding (usually **Should fix** or **Blocking** depending on risk).

Work through [references/design-review-checklist.md](references/design-review-checklist.md). Focus on:

1. **Completeness** — required sections present or consciously omitted with rationale
2. **Consistency** — option names (A/B), gap IDs (G1…), tradeoff IDs (T1…), and open questions (Q1…) align across sections
3. **Current vs target** — Background describes *today* only; gaps bridge to target architecture (no mixing)
4. **Decisions** — tradeoffs have a clear recommendation; open questions have proposed defaults
5. **Feasibility** — scalability, error handling, rollback, and monitoring are credible for the stated scale
6. **Implementation timing** — implementation plan only after decisions (flag if plan appears prematurely)
7. **Team learnings** — explicit pass over `team-learnings.md`; cite learning ID (e.g. `L1`) when flagging a gap

If the user names repos in scope, spot-check assumptions against code **only when** it would catch a factual error (API exists, collection names, feature flags). Do not turn the review into a full code audit unless asked.

---

## Step 3 — Present findings

Use this structure:

```markdown
## Design review: [title]

### Summary
[2–4 sentences: overall readiness — ready / needs revision / major gaps]

### Blocking (must fix before approval)
- **[Section]** — issue — suggested fix

### Should fix (quality / clarity)
- ...

### Nits (optional)
- ...

### Strengths
- [What is already strong — be specific]

### Team learnings applied
- **L<n>:** [Addressed / Gap — one line each, only for learnings that apply to this design]

### Open questions for the author
- [Only if the doc leaves critical decisions unresolved]
```

**Severity guidance:**

| Level | When |
|-------|------|
| **Blocking** | Missing rollback, undefined data model, contradictory options, unsafe scale assumptions, no error/idempotency story for critical paths |
| **Should fix** | Orphaned gaps, vague monitoring, implementation plan before decisions, inconsistent option naming |
| **Nit** | Wording, optional diagram, minor table formatting |

---

## Maintaining team learnings

The team grows this list over time in **`references/team-learnings.md`** (committed via PR to `hs-ai-knowledge`).

### When to add a learning

- After a review, the user says to **capture a lesson**, **add to design-review learnings**, or **remember this for next time**
- A retrospective or incident reveals something future designs should check

### How the agent adds an entry (same session or follow-up)

1. Confirm with the user: **title**, **what to check in future designs**, **brief context** (no customer secrets).
2. Open `references/team-learnings.md`, assign the next `L<n>` ID, append using the template in that file.
3. Tell the user to **commit via PR** (or offer to draft the file edit if they want it in `hs-ai-knowledge` now).

Do **not** add learnings silently without user intent. Do **not** duplicate an existing learning — merge or extend the existing `L<n>` instead.

### Example user prompt

```text
Add a design-review learning: we missed 2-year password expiration — future designs must cover rotation and expiry handling for any stored credentials.
```

---

## Guidelines

- Be a **pragmatic** reviewer — flag what affects delivery, security, or operability; skip pedantic style nits.
- Do **not** post to Confluence or GitHub unless the user explicitly asks.
- Do **not** invent requirements not in the HS template unless the user provided team-specific rules; **team learnings** are an explicit exception — always apply `team-learnings.md`.
- If the document is a **draft** with explicit placeholders, say which sections can stay TBD vs which must be resolved before review sign-off.
