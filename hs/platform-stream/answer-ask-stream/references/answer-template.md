# Draft the answer

Output the draft in chat **only**. Do not attempt to post to Slack — no write-capable Slack MCP is available, and the skill is draft-only by design.

## Safety net — when you cannot answer confidently (read this first)

This skill must never hand the operator a confident-looking Slack draft built on guesses. If, after Phases 1–3, you could not reach a confident answer — the KB and evidence are insufficient, an MCP or page was unreachable, the thread is ambiguous, or you are simply stuck — **do not produce a Slack draft.** Instead, address **the teammate who triggered the skill** directly in chat:

> I couldn't get to a confident answer on this one. Here's what I found, what's blocking me, and what I'd need to finish.

Include:

- **What I found** — the partial facts you do have, each cited.
- **What's blocking me** — the specific gap (missing MCP, auth-walled page, KB doesn't cover it, ambiguous symptom, conflicting evidence).

Then offer, via `AskQuestion`: provide the missing info / retry now / draft a short "we're looking into it, need X" holding reply for Slack / stop.

A holding reply is fine to draft; a fabricated answer is not. When in doubt, escalate to the operator rather than to the channel.

## Core rule: clear and concise

Match the length of the answer to the complexity of the question. A one-line question deserves a one-line answer. Do **not** pad with filler sections, restatements, or caveats that weren't asked for.

## Format — TL;DR first

One format for all answers: lead with the bottom line, then prove it. The detail you include adapts to the question type from Phase 2 (KB vs incident).

```
**TL;DR**
<1–2 sentences answering the question directly. If you are not sure, say so here, in the first line.>

**Details**
- <Claim — backed by its source.>
- <Claim — backed by its source.>

**Next steps** (only if the answer implies an action the asker will take)
1. <Concrete step.>
```

Keep `Details` to a few bullets — enough to *prove* the answer, not a full write-up. Citation source depends on the question type:

- **KB question** — cite a KB section or `path/to/file.py:line` (no URL needed for a local path).
- **Incident question** (long-running workflow) — each bullet = what you looked at (Argo node / Groundcover logs / CircleCI / Jira), a one-line takeaway, and the source (URL or Slack `ts`). Add a final bullet for **open questions / info gaps** if any remain.
- **Integration incident** (Phase 3b) — each bullet comes from `integration-investigate` findings (metric / log / pod state / exception), a one-line takeaway, and the source. Put the child's next owner and suggested action under `Next steps`. Do not paste Jira wiki markup (`h1.`, `{color:...}`) into the Slack draft.

### Trivial questions — skip the scaffolding

If the question is answerable in one line (e.g. "what's the readapt batch size?"), reply with just the `TL;DR` line and a single source. Do **not** add empty `Details` / `Next steps` sections for the sake of the template.

## Style rules

- **First person plural** ("we", "our") — reply from the platform-stream team to someone in the org. Friendly but precise.
- **No emojis** unless the original thread used them and matching tone helps.
- **Cite every non-trivial claim.** KB section or file path for KB answers; URL or Slack `ts` for incident answers.
- **No preamble.** Start with the answer. Do not begin with "Great question", "Thanks for asking", or a restatement of the problem.
- **Plain English.** Prefer concrete nouns over jargon when both work.

## Confidence discipline

Before printing anything:

> If I could not answer confidently from what I actually read, did I trigger the **Safety net** above instead of drafting a Slack reply?

Plausible-sounding guesses not supported by the KB or evidence are the single most likely failure mode of this skill.

## After the draft

Tell the user: "Copy the text above into a thread reply in `#hs-ask-platform-stream`. I did not post anything." Offer `AskQuestion` to tighten (shorter / more technical / less technical), re-interpret the question, or stop.
