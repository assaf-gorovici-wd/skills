---
name: hs-create-changelog
description: Creates a changelog for a breaking package version bump with diff analysis, version recommendation, migration guide, and Slack announcement draft. Use when releasing a new major version of an internal package.
---

# Create Changelog

Guides creating a changelog for a breaking change in an internal Python package. Analyzes the diff since the last release, recommends whether a major bump is needed, generates a structured changelog with migration guide and search patterns, and drafts a Slack announcement.

## When to Use

- Releasing a new version of an internal package with breaking changes
- Reviewing whether changes since the last tag warrant a major version bump
- Creating migration documentation for service owners

## Steps

### 1. Identify the package repo

- If the user specifies the package, find its repo in the workspace.
- If not specified, check if the current working directory is a package repo. Look for a `version.prefix` file first; if not found, look for a `version` field in `pyproject.toml`. If neither exists, ask.

### 2. Analyze changes since last release

Get the latest tag and diff against it:

```bash
git fetch origin master --tags
LATEST_TAG=$(git describe --tags --abbrev=0 origin/master)
git diff $LATEST_TAG..HEAD -- <package_source_folder>/
```

Also review the commit log for context:

```bash
git log $LATEST_TAG..HEAD --oneline
```

### 3. Recommend version bump

Analyze the diff for breaking vs additive changes:

**Recommend MAJOR bump if any of these are found:**
- Removed or renamed public functions/methods/classes
- Changed return types of existing functions
- Changed function signatures (removed parameters, changed required parameters)
- Removed modules or files
- Changed behavior that existing callers depend on

**No bump needed (patch-only) if only these are found:**
- New functions/methods/classes added
- New optional parameters added
- New modules added
- Bug fixes that don't change the API contract
- Performance improvements
- Internal refactoring with no public API changes
- Documentation changes
- Test-only changes
- CI/build configuration changes
- Code formatting / linting fixes

If no major bump is warranted, tell the user: "These changes are patch-level only -- no changelog needed. Patch versions are auto-generated at merge time." and stop. Do NOT create a changelog for non-breaking changes.

Present the recommendation with evidence:

```
## Version Bump Recommendation

Current version: <from version.prefix or pyproject.toml>
Latest tag: <tag>

Recommendation: **MAJOR bump** / **No bump needed (patch-only)**

Evidence:
- <specific change 1 and why it's breaking or not>
- <specific change 2 and why it's breaking or not>
```

Ask the user to confirm or override the recommendation.

### 4. Check if version is already updated

Depending on which version source the repo uses:

**If the repo uses `version.prefix`:** Read the file. If it already reflects the recommended bump, proceed. If not, tell the user to update `version.prefix` to the new major version (e.g., `79.0.#`) and confirm when done. Do NOT update it yourself -- the developer should do this deliberately.

**If the repo uses `pyproject.toml`:** Read the `version` field. If it already reflects the recommended bump, proceed. If not, tell the user to update the version in `pyproject.toml` (and any mirrored `__version__` in the package `__init__.py` if one exists). Do NOT update it yourself -- the developer should do this deliberately.

### 5. Create the changelog entry

Add a new version section to `CHANGELOG.md` at the package repo root. If `CHANGELOG.md` doesn't exist yet, create it with a `# Changelog` header first. New entries are always inserted immediately after the `# Changelog` header (before any existing entries), so the file stays ordered newest-first.

Use this template for the new section:

```markdown
## <package_name> <major>.<minor> -- <Short Title>

### What Changed
<Fill in: description of what changed and why>

### Breaking Changes
<!-- Remove this section if there are no breaking changes -->
| Change | Details |
|--------|---------|
| <what changed> | <specifics> |

### Migration Guide

#### What works transparently
<!-- List things that need no changes from service owners -->
- <pattern/usage that still works>

#### What breaks and how to fix it
<!-- Table of breaking patterns and their fixes -->
| Pattern that breaks | Why | Fix |
|---------------------|-----|-----|
| `<code pattern>` | <reason> | <how to fix> |

### Search Patterns
<!-- hs-bump-package uses these to scan target service repos -->
<!-- Format: `grep pattern` -> what to do when found -->
- `<pattern to grep for>` -> <action to take>
```

Pre-fill what you can from the diff analysis, and mark anything you're unsure about with `TODO:` for the user to review.

### 6. Review together

Show the generated changelog and ask the user to:
1. Verify the "What Changed" section is accurate
2. Add any breaking changes they know about that aren't visible in the diff
3. Review and refine the search patterns -- these are critical for the `hs-bump-package` skill
4. Add any migration tips from their domain knowledge

### 7. Draft Slack announcement

After the changelog is finalized, draft a short Slack message for the platform channel. Keep it concise:

```
<package_name> <major>.<minor> -- Breaking Change

<1-2 sentence high-level summary of what changed and what might break>

Full details: <link to PR>

How to bump:
1. Open both <package_name> and your service repo in Cursor
2. Ask the agent to bump the package (the hs-bump-package skill will guide it)

The agent will scan your service for affected code and present a migration plan before making any changes.
```

Show the draft and ask the user to review before posting.

## Important Notes

- Only create changelogs for major version changes (breaking changes). For repos using `version.prefix`, patch versions are auto-generated at merge time. For repos using `pyproject.toml`, the developer must bump the version manually for every release, but changelogs are only required for major/minor bumps.
- All entries go in a single `CHANGELOG.md` at the repo root, ordered newest-first. Each version is an H2 (`##`) under the file's `# Changelog` header.
- Search patterns are the most important part -- they're the contract between the changelog author and every service owner who will bump this package. Be thorough.
- When in doubt about whether something is breaking, err on the side of including it. Service owners can skip non-applicable changes, but they can't find undocumented ones.
