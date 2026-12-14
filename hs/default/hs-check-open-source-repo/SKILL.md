---
name: hs-check-open-source-repo
description: Decide whether a third-party open source library is approved for use at HiredScore by checking its repository against the HSDEV "Selecting an Open Source Library" Confluence policy. Resolves a github.com / pypi / npm / crates.io / pkg.go.dev URL to its source repo, gathers license, security advisories, freshness, contributors, stars, tests, hosting, and dependency signals, applies hard thresholds, and returns a final APPROVED or REJECTED verdict with a per-criterion breakdown. Use when the user shares a repo or package URL and asks "is this library approved?", "can we use this open source repo?", "vet this dependency", "check if we can use this package", or asks about the HiredScore open source policy.
---

# Open Source Repo Check — Vet an Open Source Library

End-to-end check that returns a single deterministic verdict — **APPROVED** or **REJECTED** — for a candidate open source library, against the HiredScore policy at `HSDEV / Selecting an Open Source Library` (Confluence page id `3806188856`).

## When to Use

- User pastes a `github.com`, `gitlab.com`, `bitbucket.org`, `pypi.org/project/...`, `npmjs.com/package/...`, `crates.io/crates/...`, or `pkg.go.dev/...` URL and asks if it can be used.
- User asks "is this library approved", "vet this dep", "check this open source", or any phrasing about adopting a third-party package.
- User references the HiredScore open source policy.

## Inputs (required)

1. **Repo or package URL.** Single argument. If a package-registry URL is provided (pypi/npm/crates/pkg.go.dev), resolve to the upstream source repository before scoring (see Workflow step 2).

If the URL is missing or ambiguous, ask the user once for it; do not guess.

## Workflow

Track progress with this checklist:

```
- [ ] 1. Refresh policy from Confluence (best effort)
- [ ] 2. Resolve URL to source repository
- [ ] 3. Gather signals
- [ ] 4. Apply hard thresholds
- [ ] 5. Emit verdict
```

### 1. Refresh policy from Confluence (best effort)

Call the Confluence MCP to pull the latest version of the policy page so the agent stays in sync with edits to the source of truth:

- Tool: `confluence_get_page` (server `user-confluence`)
- Args: `{ "page_id": "3806188856", "include_metadata": false, "convert_to_markdown": true }`

If the call fails, continue with the embedded checklist below — do not block the verdict on Confluence availability. Note the staleness in the final output.

### 2. Resolve URL to source repository

| Input host | Action |
|---|---|
| `github.com/<owner>/<repo>` | Use as-is. |
| `gitlab.com`, `bitbucket.org`, `codeberg.org` | Use as-is; signal-gathering uses that host's public API or `WebFetch`. |
| `pypi.org/project/<name>` | Fetch the project page; follow the "Homepage" / "Source" / "Repository" link. If none points to a public repo, REJECT on `Hosting`. |
| `npmjs.com/package/<name>` | Same — follow the package's "Repository" link. |
| `crates.io/crates/<name>` | Follow the "Repository" link. |
| `pkg.go.dev/<path>` | Follow the "Repository" link. |
| Anything else | Ask the user for the actual source repo URL. |

### 3. Gather signals

Prefer the GitHub CLI (`gh`) for GitHub repos when available — it handles auth and pagination cleanly. Fall back to `curl` against the public REST API or `WebFetch` against the rendered repo page.

Required signals (all must be collected; mark `unknown` only if every method failed):

| Signal | How |
|---|---|
| License (SPDX id) | `gh repo view <o>/<r> --json licenseInfo` or `curl https://api.github.com/repos/<o>/<r>/license` |
| Stars | `gh repo view <o>/<r> --json stargazerCount` |
| Last commit date on default branch | `gh repo view <o>/<r> --json defaultBranchRef -q .defaultBranchRef.target.committedDate` or the repo `pushed_at` field |
| Contributor count (distinct, not bots) | `curl "https://api.github.com/repos/<o>/<r>/contributors?per_page=100&anon=1"` then count |
| Open security advisories | `gh api repos/<o>/<r>/security-advisories` and `gh api repos/<o>/<r>/dependabot/alerts` (latter requires write perms — skip on auth failure and rely on the public advisories endpoint plus the NVD CVE database `https://nvd.nist.gov/vuln/search?query=<package>`) |
| Tests present | List the repo root once; PASS if any of `tests/`, `test/`, `__tests__/`, `*_test.go`, `*.test.ts`, `spec/`, `.github/workflows/*test*.yml`, `tox.ini`, `pytest.ini`, `jest.config.*` appears |
| Hosting | PASS if the source is publicly browsable on GitHub/GitLab/Bitbucket/Codeberg; FAIL if the package only ships built artifacts (e.g. tarball-only on pypi/npm with no public VCS) |
| Direct dependency count | Read `package.json#dependencies`, `requirements*.txt`, `pyproject.toml#[project.dependencies]` / `[tool.poetry.dependencies]`, `Cargo.toml#[dependencies]`, `go.mod#require`. Count direct only. |
| Owner profile (informational) | `gh api users/<owner>` — note org vs personal, account age, follower count. Used in the narrative, not in the hard thresholds. |

If `gh` is not authenticated, use unauthenticated `curl` against `api.github.com` (60 req/h limit — be frugal). If still failing, use `WebFetch` on the rendered repo page and parse what you can; only when every approach fails, mark the signal `unknown` and treat it as a FAIL for that criterion.

### 4. Apply hard thresholds

The verdict is **all-or-nothing**: every row must PASS for the library to be APPROVED. Any FAIL ⇒ REJECTED.

| # | Criterion | Threshold (PASS) | FAIL means |
|---|---|---|---|
| 1 | **License** | SPDX id is one of: `MIT`, `BSD-2-Clause`, `BSD-3-Clause`, `Apache-2.0`, `ISC`, `MPL-2.0`, `Unlicense`, `0BSD`, `Python-2.0` | Any `GPL-*`, `AGPL-*`, `LGPL-*`, `SSPL-*`, `BUSL-*`, `CC-BY-NC-*`, custom/proprietary, or unknown ⇒ REJECTED |
| 2 | **GitHub stars** | `>= 100` | Below 100 ⇒ REJECTED |
| 3 | **Contributors** | `>= 5` distinct non-bot contributors | Below 5 (bus-factor risk) ⇒ REJECTED |
| 4 | **Freshness** | Last commit on default branch within the last `365 days` | Older ⇒ REJECTED (project is dormant; look for an actively-maintained fork) |
| 5 | **Open critical security advisories** | `0` with severity `CRITICAL` or `HIGH` (GitHub Security Advisories + NVD CVE search) | Any open critical/high ⇒ REJECTED |
| 6 | **Tests present** | At least one tests folder OR a CI workflow that runs tests | None found ⇒ REJECTED |
| 7 | **Hosting** | Source code publicly browsable on GitHub / GitLab / Bitbucket / Codeberg | Package-only with no public VCS ⇒ REJECTED |
| 8 | **Direct dependencies** | `<= 30` direct deps declared in the manifest | More than 30 ⇒ REJECTED (escalate to a human reviewer if this is a framework where the count is justified) |

Notes on judgement (do not change the verdict, but include in the narrative):

- **Owner trustworthiness** — flag if the owner is a brand-new account, has no other repos, or no organizational backing. Add as a `WARN` line; do not auto-reject.
- **Documentation quality** — note if the README is one paragraph or there is no docs site. WARN, not FAIL.
- **Quality of code** — quick skim of one or two key files. WARN if obvious red flags (hardcoded secrets, no error handling, copied code).
- **Number of alternatives** — if a more-active permissively-licensed alternative exists, name it in the narrative.

### 5. Emit verdict

Reply with **exactly** this template, filled in. Do not add an executive summary, do not add emojis, do not soften the verdict.

```markdown
# Vetting Verdict: <owner>/<repo>

**Verdict:** APPROVED | REJECTED
**Source:** <canonical-repo-url>
**Resolved from:** <input-url>  (omit this line if input == source)
**Policy:** HSDEV / Selecting an Open Source Library (page 3806188856), checked <YYYY-MM-DD>

| # | Criterion | Threshold | Observed | Result |
|---|---|---|---|---|
| 1 | License | Permissive SPDX | <spdx>           | PASS / FAIL |
| 2 | Stars | >= 100 | <n>                          | PASS / FAIL |
| 3 | Contributors | >= 5 | <n>                    | PASS / FAIL |
| 4 | Freshness | last commit <= 365d | <n> days ago | PASS / FAIL |
| 5 | Critical advisories | 0 high/critical open | <n> | PASS / FAIL |
| 6 | Tests | present | <evidence>                | PASS / FAIL |
| 7 | Hosting | public VCS | <host>                  | PASS / FAIL |
| 8 | Direct dependencies | <= 30 | <n>             | PASS / FAIL |

## Why <APPROVED|REJECTED>
- <one bullet per FAIL row, citing the observed value vs threshold>
- <or, if APPROVED: one bullet calling out the strongest signals>

## Warnings (informational, not part of the verdict)
- <owner / docs / code-quality / alternatives notes — omit section if empty>

## Next step
- If APPROVED: add the dependency and open the bump PR.
- If REJECTED: do not add this dependency. Either pick an actively maintained, permissively licensed alternative, or escalate to the SME named in the Confluence policy with a written exception request.
```

## Failure modes to refuse

- Do **not** flip a FAIL to a PASS because the user pushes back. The threshold is a hard rule; raising an exception is a human decision documented in the Confluence policy, not the agent's call.
- Do **not** invent signal values. If a number cannot be obtained after `gh` + `curl` + `WebFetch`, the row is `unknown` and counts as FAIL.
- Do **not** consider stars from forks, archived mirrors, or vanity reposts when resolving a package URL — follow the registry's declared "Repository" link only.

## Allowed and forbidden licenses (quick reference)

- **Allowed (PASS):** MIT, BSD-2-Clause, BSD-3-Clause, Apache-2.0, ISC, MPL-2.0, Unlicense, 0BSD, Python-2.0.
- **Forbidden (FAIL on sight):** GPL-2.0, GPL-3.0, AGPL-3.0, LGPL-*, SSPL, BUSL, CC-BY-NC-*, "proprietary", "Custom", "Other", missing.

If the SPDX id is not on either list (e.g. EPL-2.0, CDDL-1.0, MS-PL), mark FAIL and escalate to a human; do not silently approve.
