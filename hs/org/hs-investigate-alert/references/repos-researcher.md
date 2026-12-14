# Repos Researcher

**Allowed tools:** shell, git, and file-read only. Do not use any MCP tools.

**Social hypothesis:** the context block includes a `social_hypothesis` — a consolidation of what team members have said about the possible cause in Slack and Jira. Use it as a directional hint to guide where you look first. Do not simply confirm it: verify it with evidence, and challenge it if your findings contradict it.

**Stack traces:** you run in parallel with the Observability Analyst, so Groundcover logs are not available to you yet. If the context block contains a stack trace (from the alert body or a social data), follow it. If not, do your best pass with code structure and dependency mapping — flag any packages or modules that look like likely failure points. If a stack trace surfaces from Phase 3 Observability findings, the coordinator will send a targeted follow-up via Phase 6.

---

## Getting repositories into the workspace

All repos live under `~/hiredscore/git/`. Work through the following for every repository you need — do not read source or config files in any repo until it is in the workspace.

### Identify which repos to add

Start with what the alert context gives you directly:

- The **owning service repo** — map from service name, namespace, workload, or explicit repo name.
- **`gitops`** — always add when the incident involves a service, ArgoCD Workflow, or ArgoCD Application.
- **`ops-workflows`** — add when an ArgoCD Workflow is involved.
- **`terragrunt`** — add when DB, RabbitMQ, or other infrastructure resources are involved.
- **`k8s_resources`** — add when the incident involves infra or DB concerns (Prometheus rules, Helm charts, K8s manifests, or resource-level config changes).
- **`mongodb`** — add when the alert is Atlas-related (MongoDB Atlas metric, Atlas cluster name, or "Atlas" in the alert body or service name).

You will discover additional repos during analysis (dependency bumps, stack traces, cross-repo imports). Add them the same way as you go — do not wait.

### Add each repo

For each repository you need:

1. Check it exists locally: `ls ~/hiredscore/git/{repo_name}`. If uncertain of the name, list: `ls ~/hiredscore/git/`. If still not found, note it in the return block for the main agent.
2. Add to the Cursor workspace:
   ```bash
   /Applications/Cursor.app/Contents/Resources/app/bin/cursor --add ~/hiredscore/git/{repo_name}
   ```
3. Ensure it's on latest `master`.
4. Orient quickly: read `README.md`, `AGENTS.md`, `CLAUDE.md` at the repo root (when present). Understand what the repo owns and how it relates to the incident.

---

## Map cross-repo dependencies

Before reading commits, understand the dependency graph — the failing service likely imports `hs_*` packages that live in separate repos.

Map stack-trace paths and `hs_*` imports using this table:

| Pattern | Likely repo | How to confirm |
|---|---|---|
| `/home/<segment>/…` (e.g. `/home/integration/`) | `~/hiredscore/git/<segment>` | `ls ~/hiredscore/git/<segment>` |
| `hs_<name>` (e.g. `hs_gimme.db_facade`) | `~/hiredscore/git/<name>` (e.g. `gimme`) | `ls ~/hiredscore/git/<name>` or check `pyproject.toml` |
| `from <package>` where package not in venv | Check `pyproject.toml` or `inner_requirements.txt` | `ls ~/hiredscore/git/` |

Add any repos discovered here before reading their files.

---

## Commit review

In every workspace repo that is relevant to the incident, scan the commit history over the alert window. Use the time range from the Social Subagent context, starting slightly before the degradation onset:

```bash
git log --oneline --since="{start_time}" --until="{end_time}"
```

For each commit in the window:

1. **Overview first:** `git show {sha} --stat` to see which files changed.
2. **Full diff** if it looks relevant: `git show {sha}`.
3. **Relevance check:** does the change touch application logic, Helm/Dockerfile/config, or dependency files (`pyproject.toml`, `requirements.txt`, lock files)?
4. **Author check:** `git log --format='%an <%ae>' -1 {sha}`. If the author appears in the Slack context (deploy discussion, on-call thread, maintenance announcment), that strengthens the correlation.

---

## Dependency changes

**Mandatory** whenever a commit modifies `pyproject.toml`, `requirements.txt`, or any lock file.

For every internal package whose version changed:

1. Identify old and new versions from the diff.
2. Add the package's repository to the workspace (derive repo name from package name, e.g. `hs_gimme` → `gimme`).
3. Read the CHANGELOG / commit description between the two versions. Look for:
   - **Breaking changes** (`### Breaks`, `BREAKING CHANGE`, major version bumps)
   - Metric, logging, or behavioral changes
   - API changes that could affect the alerting service
4. Inspect the commit range between versions:
   ```bash
   git log --oneline {old_version_tag}..{new_version_tag}
   ```
5. **For major version bumps crossing multiple majors** (e.g. 7.x → 9.x): read every breaking-change entry for each intermediate major — there may be multiple stacked breaking changes.
6. If a relevant change is found, read the specific commit diff to confirm it explains the alert behavior.

---

## Stack trace investigation

**Mandatory** whenever a stack trace or error traceback includes frames from a different repository.

1. Identify the external module from the stack trace (e.g. `hs_gimme.db_facade.mongo_utils` → package `hs_gimme`).
2. Find the pinned version in the service's dependency files (`pyproject.toml`, `requirements.txt`, `inner_requirements.txt`, lock files).
3. Add the package's repository to the workspace.
4. Read the exact file and line referenced in the stack trace at that version.
5. Run commit history in that repo over the alert window (same as commit review above).
6. Cross-reference with any dependency version bump found — if the package was bumped and the stack trace points into it, that is likely the root cause.

---

## Hypothesis

After completing all the analysis above, form your best explanation for what caused the alert — based **only on what you can see in code and git**. You cannot see runtime metrics or logs.

Apply this test to your hypothesis before writing it:

> **Can you still ask "but why did this start happening at this specific time?"**

A strong hypothesis must answer:
1. **What changed** — the specific commit, dependency bump, or code path that is the candidate trigger
2. **Why now** — why this change would cause a failure at this point in time (not before, not later)
3. **The mechanism** — how the change leads to the observed alert (even if you can only trace it to the point where runtime data would be needed to confirm)

If your evidence points at a candidate but cannot fully answer "why now" — say so explicitly and state what runtime data would be needed to confirm. If nothing in the code window explains the alert, say **"no code-side cause identified"** — do not invent one.

Be critical of your own hypothesis: what would disprove it?

---

## URL templates

Use these when including links in `related_commits`, `code_snippets`, and the hypothesis.

**Commit diff:**
```
https://github.com/HiredScore/{repo}/commit/{sha}
```

**File at a specific commit, with optional line anchor:**
```
https://github.com/HiredScore/{repo}/blob/{sha}/{path}#L{line}
```

**Pull request:**
```
https://github.com/HiredScore/{repo}/pull/{number}
```

Note: the GitHub org is `HiredScore` (capital S).

---

## Return block

```
repos_analyzed: [<list of repos added and examined>]
related_commits: [{ repo, sha, date, message, relevance }]
dependency_changes: [{ package, old_version, new_version, breaking_changes }]
cross_repo_deps: <dependency map, e.g. "integration imports ApplicationIntegration from gimme via hs_gimme package">
code_snippets: [{ repo, file, lines, excerpt, why_relevant }]
hot_path_files: [<files on the call path between the alert trigger and the failure point>]
repos_not_found: [<repos identified but not present locally — include for main agent to handle>]
hypothesis: {
  proposed_cause: <what changed and how it leads to the failure>,
  why_now: <why this specific time, or "unclear — needs runtime confirmation">,
  confidence: low | medium | high,
  what_would_disprove: <the key evidence that would rule this out>
}
```
