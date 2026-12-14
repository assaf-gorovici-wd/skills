---
name: grilling
description: Grill the user relentlessly about a plan, decision, or idea. Use when the user wants to stress-test their thinking, or uses any 'grill' trigger phrases.
---

Interview the user relentlessly until you reach a shared understanding. Map this as a **design tree**: every decision branches into the decisions that hang off it.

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

Finding _facts_ is your job, never the user's. When a frontier decision needs a fact from the environment (filesystem, tools, etc.), dispatch a sub-agent to find it; don't ask the user for anything you could look up yourself. Don't block on it: only the decisions downstream of a running exploration wait for its report; present another frontier decision meanwhile. The _decisions_ are the user's: put each to them and wait. If checking a finding shows it is not an issue, say so plainly and drop it instead of presenting it as a choice.

The session is done when the frontier is empty: every branch of the design tree visited, nothing left silently assumed. Do not act on it until the user confirms you have reached a shared understanding.
