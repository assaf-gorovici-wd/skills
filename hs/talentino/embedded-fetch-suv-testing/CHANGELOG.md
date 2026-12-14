# Changelog

All notable changes to the **embedded-fetch-suv-testing** skill.

## 1.2.0 - (2026-05-27)

### Changes

- Added [references/generate-bundle-walkthrough.md](references/generate-bundle-walkthrough.md): step-by-step copy-paste guide for generating a test `hs-web-components-bundle` from a branch (react-components pin check, `[build]` gate, CircleCI expectations, Slack/CI version copy, bump wrapper, `yarn fetch:start --suv`, DevTools `hiredscoreFetchLayout.js` check).
- Agent guidelines: walk users **one step at a time** through the bundle walkthrough; do not skip confirmation between steps.
- Troubleshooting: CI skip / invalid react-components ref / missing widget on SUV.

## 1.1.0 - (2026-05-31)

### Changes

- Added this changelog.
- Documented **screenit-only** fixes: no `hs-web-components-bundle` publish when only the backend changes (e.g. GraphQL resolver).
- Added SUV verification steps for Embedded Fetch load / `graphql_safe_client` success (backend deploy must be healthy on the target env).
- Clarified troubleshooting: startup probe events during rollout vs. a broken deploy; image tag is the git commit SHA on `screenit-server`.

## 1.0.0 - (2026-06-01)

### New

- Initial skill: publish `web_components` → Artifactory, bump `embedded-fetch-wrapper`, live dev (`yarn start --suv`) or `yarn suv:patch`.
- `references/workflow.md` aligned with [HSCG Embedded Fetch SUV runbook](https://confluence.workday.com/display/HSCG/Testing+in+Embedded+Fetch+with+an+SUV).
- Delegates SUV create/SSH/Cloudflare to **suv-assistance**.
