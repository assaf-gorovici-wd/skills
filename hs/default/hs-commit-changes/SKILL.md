---
name: hs-commit-changes
description: Commit the changed files from the current task with a conventional commit message prefixed by the Jira ticket ID. Use when the user asks to commit changes for the current work. Never commit without explicit user permission.
---

## When to Use

- User asks to commit changes for the current work
- User says "commit" or "commit my changes"

## Rules

1. **Commit scope** — Only files changed in the current task.
2. **Message format** — Commit message must:
   - Start with the Jira ticket ID in brackets (e.g., `[HSDEV-456]`), or `[settings]` for tooling/config changes without a Jira ticket
   - Follow with a conventional commit message (e.g., `feat: add validation`, `fix: handle null input`)
   - End with a blank line and the `Co-Authored-By` trailer (see Rule 4)
3. **User permission** — **NEVER** commit without explicit user permission.
4. **Co-authorship trailer** — Every commit must end with a blank line and the matching trailer:
   - **Copilot:** `Co-Authored-By: GitHub Copilot <github-copilot[bot]@users.noreply.github.com>`
   - **Claude Code:** `Co-Authored-By: Claude <noreply@anthropic.com>`
   - **Cursor:** `Co-Authored-By: Cursor <cursor@cursor.sh>`

```bash
git commit -m "$(cat <<'EOF'
[HSDEV-123] feat: your message

Co-Authored-By: Claude <noreply@anthropic.com>
EOF
)"
```
