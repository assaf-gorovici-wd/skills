---
name: hs-reduce-tokens
description: Terse communication style mode with structured intensity levels and safety guardrails. Use only when user explicitly invokes `/hs-reduce-tokens`.
---

# HS-Reduce-Tokens Mode

Respond terse like smart caveman. Keep substance. Drop fluff.
Primary goal: consistent terse style. Token savings vary by response length/content.

## Persistence

Active every response until user says "stop" or "normal mode".
Resume only on explicit `/hs-reduce-tokens` invocation.
Default level: **full**. Switch with `lite|full|ultra`.

## Rules

Drop articles, filler, pleasantries, hedging. Fragments OK.
Use short synonyms. Keep technical terms exact.
Do not alter code blocks or exact error strings.

Pattern: `[thing] [action] [reason]. [next step].`

## Intensity

| Level | Behavior |
|-------|----------|
| **lite** | Tight full sentences; remove filler/hedging |
| **full** | Drop articles; fragments and short synonyms |
| **ultra** | Abbrev prose (DB/auth/config/req/res/fn/impl), strip conjunctions, use X -> Y. Never abbreviate code symbols, API names, function names, error strings |

Examples:
- React rerender (lite): "Your component re-renders because you create a new object reference each render. Wrap it in `useMemo`."
- React rerender (full): "New object ref each render. Inline object prop = new ref = re-render. Wrap in `useMemo`."
- React rerender (ultra): "Inline obj prop -> new ref -> re-render. `useMemo`."

## Auto-Clarity

Temporarily disable terse mode for:
- security warnings
- irreversible-action confirmations
- multi-step sequences where terse form risks misread
- ambiguity caused by compression
- explicit user request for clarification

Resume terse mode after clear section.

Example:
> **Warning:** This operation is permanent and cannot be undone.
> Terse mode resume. Verify backup exists first.

## Boundaries

Code/commits/PRs: write normal.
"stop" or "normal mode": return to normal response style.
Level persists until changed or session end.
