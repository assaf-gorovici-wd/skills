# Evidence gathering

## Per-repo subagent (one per repo, launched together)

Prompt shape:

> Repo: `<abs path>`. First detect the default branch (do NOT assume `master`):
> `git -C <repo> symbolic-ref refs/remotes/origin/HEAD | sed 's|refs/remotes/origin/||'`
> (fall back to `master` if unset). Then run `git fetch origin --prune`; if it fails
> (SSH/VPN blocked), analyze the **cached** `origin/<default-branch>` and say so, naming
> the HEAD commit + date.
> Analyze `origin/<default-branch>` history between `<leave-start>` and `<leave-end>` ONLY.
> Return concise, evidence-first markdown:
> 1. Themes - 4-8, each 1-2 sentences, tied to ticket ids + 1-3 commit hashes.
> 2. Will-trip-you-up - moved/renamed modules, changed dev setup (interpreter, package
>    manager, docker, env vars, test runner), breaking API/signature changes, deprecations.
>    Each with a file path (file:line if possible) + commit hash.
> 3. New/removed top-level things (dirs, packages).
> 4. PR/ticket index - most significant merged PRs (number if in the merge/commit subject)
>    + ticket id + one-liner.
> Rules: evidence only, cite hashes + file paths, do NOT explain how the tech works. If
> `origin/<default-branch>` has no commits in the window, say so and report which branches do.

Useful git commands for the agents:

```bash
# Detect the default branch (do NOT assume master; falls back to master if unset)
DEFAULT_BRANCH=$(git -C <repo> symbolic-ref refs/remotes/origin/HEAD 2>/dev/null \
    | sed 's|refs/remotes/origin/||')
DEFAULT_BRANCH=${DEFAULT_BRANCH:-master}

git -C <repo> fetch origin --prune
git -C <repo> log origin/$DEFAULT_BRANCH --since=<start> --until=<end> --no-merges \
    --pretty="%h|%ad|%s" --date=short
git -C <repo> log origin/$DEFAULT_BRANCH --since=<start> --until=<end> --merges \
    --pretty="%h|%ad|%s"           # squash-merge repos put PR numbers in subjects

# For a base..head diff, resolve a real commit ref for the base (a date is NOT a valid
# range endpoint - `git diff <date>..origin/<branch>` errors). Use the last commit before
# the leave started:
BASE=$(git -C <repo> log origin/$DEFAULT_BRANCH --before=<leave-start> -1 --pretty="%H")
git -C <repo> diff --stat ${BASE}..origin/$DEFAULT_BRANCH
```

## Jira (scope to the team)

```
# In-window closed sprints for the board
board sprints (state=closed) -> keep those whose dates fall in the window

# Shipped work, scoped by the team label
project = <PROJ> AND labels = <TEAM_LABEL> AND statusCategory = Done
  AND resolved >= "<start>" ORDER BY assignee     # roster = distinct assignees

# Map to initiatives
fetch parents/epics of the done items -> group the book's "what shipped" by initiative
```

Notes:
- The roster comes from assignees on in-window done items - confirm with the user.
- A roadmap/PI label (e.g. `27R1`) is often sparse; do not rely on it for the roadmap section - use the Group E source instead.

## Product / domain terms
- Case-insensitive search across all named repos for each Group F term and its variants.
- If a term is absent from code, do not infer behavior - mark it pending for the user to frame, and anchor to the nearest real code concept if one exists.

## Persistence
Keep a running consolidated evidence file in a scratch dir (roster, per-repo themes/gotchas, shipped initiatives, roadmap, domain terms, pending list) so a long run survives context compaction.
