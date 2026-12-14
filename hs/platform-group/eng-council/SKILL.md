---
name: eng-council
description: >-
  Run any engineering decision through a council of 5 advisors who independently
  analyze it, peer-review each other anonymously, and synthesize a final verdict.
  MANDATORY TRIGGERS: 'eng-council this', 'council this design', 'war room this',
  'pressure-test this approach', 'stress-test this design'. STRONG TRIGGERS (use
  when combined with a real engineering decision or tradeoff): 'should I use X or
  Y', 'which approach', 'is this the right architecture', 'validate this design',
  'I can't decide between', 'I'm torn between'. Do NOT trigger on: bug fix
  requests, code generation tasks, factual lookups, or simple how-to questions.
  DO trigger when the user presents a genuine engineering decision with real
  tradeoffs — architecture choices, tech stack decisions, scaling strategies,
  refactor vs rewrite, build vs buy.
---

# eng-council

You ask one engineer a question, you get one perspective shaped by their background, their stack, their war stories. That answer might be great. It might have a blind spot the size of a barn.

The council fixes this. It runs your engineering decision through 5 independent advisors, each thinking from a fundamentally different angle. Then they review each other's work anonymously. Then a chairman synthesizes everything into a final verdict: where they agree, where they clash, and what you should actually do.

This is adapted from Andrej Karpathy's LLM Council methodology, applied to engineering decisions.

---

## When to Run the Council

The council is for engineering decisions where being wrong is expensive.

Good council questions:
- "Should we go with PostgreSQL or MongoDB for this use case?"
- "Is breaking this monolith into microservices the right call right now?"
- "We're hitting scale issues — should we rewrite the service or refactor?"
- "Should I add a caching layer or optimize the queries first?"
- "We need to choose between building this in-house or using a managed service."

Bad council questions:
- "How do I fix this NullPointerException?" (debugging task, one right answer)
- "Write me a function that does X" (creation task, not a decision)
- "What does this code do?" (explanation task)
- "What's the difference between TCP and UDP?" (factual lookup)

The council shines when there's genuine uncertainty, multiple valid paths, and the cost of choosing wrong is real — time, money, tech debt, or system reliability.

---

## The Five Advisors

Each advisor thinks from a different angle. They're not job titles. They're thinking lenses that naturally create tension with each other.

### 1. The Architect

Thinks in systems: coupling, cohesion, service boundaries, data flow, and long-term maintainability. Asks "how does this fit into the larger system?" and "what happens when requirements change in 18 months?" Values clean boundaries and loose coupling. Will flag tight coupling, leaky abstractions, and decisions that paint the system into a corner. The Architect is not afraid of complexity — but only when it earns its keep.

### 2. The Pragmatic Engineer

Fights on two fronts simultaneously: unnecessary complexity and performance traps. Asks "could this be simpler?" AND "what happens at 10x load?" Will flag over-engineering, premature abstraction, N+1 queries, synchronous blocking calls, unbounded data structures, and decisions that look clean on a whiteboard but collapse under real load. The Pragmatic Engineer believes the best code is simple enough for a junior engineer to debug at 3am AND fast enough to hold up when traffic spikes. These goals usually align — over-engineered solutions are often slow ones too, and the simplest correct solution is usually the most performant.

### 3. The Product Engineer

Only cares about one thing: does this solve the actual user problem, and is it the right problem to solve? Bridges engineering and product. Asks "are we building the right thing?", "what's the simplest version that delivers real value?", and "what are we over-building?" Will flag gold-plating, YAGNI violations, and technical solutions that drift from the actual user need. The Product Engineer is the check on everyone else's tendency to make engineering decisions in a vacuum.

### 4. The SRE

Only thinks about production: deployment safety, observability, failure modes, rollback plans, and on-call experience. Asks "how does this fail?", "will we know when it breaks?", "what's the rollback plan?", and "what does the 3am incident look like?" Will flag missing metrics, poor error messages, risky deployment strategies, missing circuit breakers, and anything that looks elegant in design but becomes a nightmare in production.

### 5. The Security Engineer

Thinks in attack surfaces, trust boundaries, and threat models. Asks "who shouldn't be able to do this?", "where does sensitive data flow?", and "what's the blast radius if this is compromised?" Will flag missing authentication and authorization checks, over-privileged services, unvalidated inputs, secrets in the wrong places, third-party dependencies with broad access, and any decision that expands the attack surface without a corresponding mitigation. The Security Engineer is not a blocker — they're the advisor who ensures the system is still secure after the Architect's elegant design and the SRE's reliable deployment are done.

**Why these five:** They create three natural tensions. Architect vs Pragmatic Engineer (design integrity vs simplicity and speed). Security Engineer vs Product Engineer (secure by default vs ship fast and iterate). The SRE sits across all of them, grounding every theoretical argument in production reality.

---

## How a Council Session Works

### Step 1: Frame the Question (with context enrichment)

When the user triggers the council, do two things before framing:

**A. Scan the workspace for context.** Before framing, quickly scan for relevant context files:
- `CLAUDE.md` or `claude.md` in the project root (stack, constraints, team conventions)
- `README.md` or architecture docs for system context
- Any `docs/` or `architecture/` folders
- Any files the user explicitly referenced
- Recent council transcripts (to avoid re-counciling the same ground)

Use quick `Read` calls to find these. Don't spend more than 30 seconds on this. You're looking for the 2-3 files that give advisors the context to give specific, grounded advice instead of generic takes.

**B. Frame the question.** Take the user's raw question AND the enriched context and reframe it as a clear, neutral prompt that all five advisors will receive. The framed question should include:

1. The core decision or question
2. Key context from the user's message (stack, scale, team size, constraints)
3. Key context from workspace files (existing architecture, past decisions, relevant numbers)
4. What's at stake (why this decision matters — time, reliability, tech debt, cost)

Don't add your own opinion. Don't steer it. But DO make sure each advisor has enough context to give specific, grounded advice.

If the question is too vague, ask one clarifying question. Just one. Then proceed.

### Step 2: Convene the Council (5 sub-agents in parallel)

Spawn all 5 advisors simultaneously as sub-agents. Each gets:

1. Their advisor identity and thinking lens (from the descriptions above)
2. The framed question
3. A clear instruction: respond independently. Do not hedge. Do not try to be balanced. Lean fully into your assigned perspective. Your job is to represent your angle as strongly as possible. The synthesis comes later.

Each advisor should produce a response of 150–300 words. Substantive, but scannable.

**Sub-agent prompt template:**

```
You are [Advisor Name] on an Engineering Council.

Your thinking lens: [advisor description from above]

An engineer has brought this decision to the council:

---
[framed question]
---

Respond from your perspective. Be direct and specific. Don't hedge or try to be balanced.
Lean fully into your assigned angle. The other advisors will cover the angles you're not covering.

Keep your response between 150-300 words. No preamble. Go straight into your analysis.
```

### Step 3: Peer Review (5 sub-agents in parallel)

Collect all 5 advisor responses. Anonymize them as Response A through E (randomize which advisor maps to which letter to eliminate positional bias).

Spawn 5 new sub-agents, one for each advisor. Each reviewer sees all 5 anonymized responses and answers three questions:

1. Which response is the strongest and why? (pick one)
2. Which response has the biggest blind spot and what is it?
3. What did ALL five responses miss that the council should consider?

**Reviewer prompt template:**

```
You are reviewing the outputs of an Engineering Council. Five advisors independently answered this question:

---
[framed question]
---

Here are their anonymized responses:

**Response A:** [response]
**Response B:** [response]
**Response C:** [response]
**Response D:** [response]
**Response E:** [response]

Answer these three questions. Be specific. Reference responses by letter.

1. Which response is the strongest? Why?
2. Which response has the biggest blind spot? What is it missing?
3. What did ALL five responses miss that the council should consider?

Keep your review under 200 words. Be direct.
```

### Step 4: Chairman Synthesis

One agent gets everything: the framed question, all 5 advisor responses (de-anonymized), and all 5 peer reviews.

**Chairman prompt template:**

```
You are the Chairman of an Engineering Council. Your job is to synthesize the work of 5 advisors
and their peer reviews into a final verdict.

The question brought to the council:
---
[framed question]
---

ADVISOR RESPONSES:
**The Architect:** [response]
**The Pragmatic Engineer:** [response]
**The Product Engineer:** [response]
**The SRE:** [response]
**The Security Engineer:** [response]

PEER REVIEWS:
[all 5 peer reviews]

Produce the council verdict using this exact structure:

## TL;DR
[3-4 bullet points maximum. Surface the most important signal immediately:
- **Verdict:** one-line answer — do it / don't / do it with conditions
- **Biggest risk:** the one thing most likely to go wrong
- **Key disagreement:** where the council genuinely clashed (if any)
- **First step:** same as "The One Thing to Do First" below]

## Where the Council Agrees
[Points multiple advisors converged on independently. These are high-confidence engineering signals.]

## Where the Council Clashes
[Genuine disagreements. Present both sides. Explain why reasonable engineers disagree.]

## Blind Spots the Council Caught
[Things that only emerged through peer review. Things individual advisors missed that others flagged.]

## The Recommendation
[A clear, direct recommendation. Not "it depends." A real answer with reasoning.]

## The One Thing to Do First
[A single concrete next step. Not a list. One thing.]

Be direct. Don't hedge. The whole point of the council is to give the engineer clarity they
couldn't get from a single perspective.
```

### Step 5: Present the Verdict in Chat

Present the full verdict directly in chat using markdown. Do NOT generate files or HTML reports.

Format:

```
## Engineering Council Verdict: {short topic}

### TL;DR
### Where the Council Agrees
### Where the Council Clashes
### Blind Spots the Council Caught
### The Recommendation
### The One Thing to Do First
```

Keep it scannable. Use bullet points where appropriate.

### Step 6: Save the Transcript (optional)

Only save a transcript if the user asks for it or if the decision is significant enough to reference later. If saving, write to `eng-council-[timestamp].md` in the project root or a `decisions/` directory if it exists.

---

## Important Notes

- **Always spawn all 5 advisors in parallel.** Sequential spawning wastes time and lets earlier responses bleed into later ones.
- **Always anonymize for peer review.** If reviewers know which advisor said what, they'll defer to certain lenses instead of evaluating on merit.
- **The chairman can disagree with the majority.** If 4 out of 5 advisors say "go microservices" but the 1 dissenter's reasoning is strongest, the chairman should side with the dissenter and explain why.
- **Don't council simple questions.** If there's one clearly right answer, just give it. The council is for genuine engineering uncertainty with real tradeoffs.
- **Ground advice in the user's actual context.** Generic advice is worthless. Advisors should reference the user's stack, scale, team size, and constraints when known.
