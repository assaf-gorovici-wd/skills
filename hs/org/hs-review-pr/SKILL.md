---
name: hs-review-pr
description: Review a GitHub Pull Request for code quality
disable-model-invocation: true
---

# Review PR

This skill reviews a GitHub Pull Request for code quality. Use it when the user asks for a PR review and provides a GitHub PR URL.

## Step 1 -- Fetch the PR

Use the provided GitHub PR URL to gather context:

1. Run `gh pr diff <url>` to get the full diff
2. Run `gh pr view <url>` to get PR metadata (title, description, files changed)
3. Read the changed files in full (not just the diff lines) to understand the surrounding context

## Step 2 -- Review the code

Analyze the changes across these categories:

- **Coding standards** -- naming conventions, formatting, PEP 8 compliance, consistent style with the rest of the codebase
- **Clean code** -- readability, function/method length, DRY violations, dead code, unclear variable names, overly complex logic
- **SOLID principles** -- single responsibility, open/closed, dependency inversion, etc. Only flag violations where they meaningfully impact maintainability
- **Python best practices** -- proper use of idioms, data structures, error handling, type hints, context managers, generators where appropriate
- **Edge cases** -- realistic edge cases that could cause bugs in production (empty inputs, None values, boundary conditions). Do NOT flag hypothetical or unlikely scenarios. Be pragmatic, not paranoid
- **Test coverage** -- check whether new or modified code paths have corresponding tests. Flag untested logic, but don't demand 100% line coverage for trivial code

## Step 3 -- Present findings

Output a structured review in the chat, organized by file. For each finding:

- Reference the specific file and line(s)
- Categorize the severity:
  - **critical** -- likely bug, data loss, or security issue
  - **suggestion** -- improvement worth making
  - **nit** -- minor style or preference
- Explain the issue concisely and suggest a fix

End with a brief overall summary: is this PR in good shape, or does it need significant rework.

## Guidelines

- Be a pragmatic reviewer, not a pedantic linter. Focus on things that matter.
- Do NOT post comments on the PR unless the user explicitly asks.
- Do NOT suggest adding defensive checks for scenarios that can't realistically happen.
- Do NOT flag style issues already handled by linters/formatters (e.g., black, isort).
- Do NOT rewrite large sections of code -- suggest targeted improvements.
