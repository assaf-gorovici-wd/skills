---
name: embedded-fetch-suv-testing
description: >-
  Test Embedded Fetch UI changes on a Workday SUV by publishing the
  web_components bundle to Artifactory, bumping hs-web-components-bundle in
  embedded-fetch-wrapper, and patching or live-developing against the SUV via
  Qbit. Use when testing web_components on SUV, embedded fetch SUV testing,
  hs-web-components-bundle, suv patch, yarn start --suv, or following the HSCG
  Embedded Fetch SUV guide.
---

# Embedded Fetch — testing on an SUV

End-to-end workflow to validate **web_components** changes inside **Embedded Fetch** on a **Workday SUV**.

**Canonical runbook (Confluence):** [Testing in Embedded Fetch with an SUV](https://confluence.workday.com/display/HSCG/Testing+in+Embedded+Fetch+with+an+SUV)

**Step-by-step reference:** [references/workflow.md](references/workflow.md)

**Guided bundle publish (copy-paste walkthrough):** [references/generate-bundle-walkthrough.md](references/generate-bundle-walkthrough.md) — use this when the user needs a test **`hs-web-components-bundle`** from their branch.

**SUV setup (create, SSH, Cloudflare):** use **`suv-assistance`** (platform-cloud scope) — do not duplicate SUV launcher/SSH detail here.

---

## Repos involved

| Repo | Role |
|------|------|
| **`web_components`** | Builds `hs-web-components-bundle` published to Artifactory |
| **`react-components`** | Built by `web_components` CI before the main bundle |
| **`internal`** (`apps/embedded-fetch-wrapper`) | Quantum/Qbit Princess widget; depends on `hs-web-components-bundle` |

---

## Choose a path

| Goal | Path |
|------|------|
| **Quick iteration** with HMR against a running SUV | [Live dev on SUV](#live-dev-on-suv) |
| **Persist** local wrapper + bundle on the SUV (no local dev server) | [Publish bundle + patch SUV](#publish-bundle--patch-suv) |

Both paths may require a published Artifactory version when the wrapper must consume a new **`hs-web-components-bundle`**.

**When the user asks to generate / bump a bundle version:** follow [references/generate-bundle-walkthrough.md](references/generate-bundle-walkthrough.md) — **walk them through steps 1–9 in order**, confirm each step before the next, and fill in their paths (`web_components`, `internal`), ticket id, and SUV hostname.

---

## Live dev on SUV

From `internal/apps/embedded-fetch-wrapper`:

```bash
yarn install
yarn start --suv i-<instance-id>.workdaysuv.com
# or Cloudflare hostname per suv-assistance
```

Alternatives (see [Quantum start docs](https://quantum.workday.build/docs/troubleshooting/qbit-start/)):

- `yarn start -- --auto` — canyonero picks SUV
- `yarn start -- --auto --user <wd-user>` — auto login user
- `yarn start -- --lush --user=<user>` — Lush mock (no SUV)

**Constraints:** Do not share one SUV between two Quantum users on the same session.

---

## Publish bundle + patch SUV

**Full walkthrough:** [references/generate-bundle-walkthrough.md](references/generate-bundle-walkthrough.md)

Summary:

1. **Publish** `web_components` — branch commit **must** include **`[build]`** (or merge to `master`).
2. Copy **`CALCULATED_VERSION`** from Slack DM or CircleCI **Publish bundle to Artifactory**.
3. **Bump** `hs-web-components-bundle` in `internal/apps/embedded-fetch-wrapper/package.json`.
4. `yarn install` at `internal` repo root.
5. **Patch SUV** from `embedded-fetch-wrapper`:

```bash
yarn suv:patch --suv i-<instance-id>.workdaysuv.com
```

Requires **SSH** to the SUV (see **`suv-assistance`**). Behind the scenes: build SAS bundle → upload to SUV Static Asset Service → reload SAS.

---

## Verify on the SUV

1. Open Embedded Fetch in the WD task that hosts the widget (per team test tenant/user).
2. Confirm UI reflects your change (version bump or live dev proxy).
3. If stale assets: hard refresh; re-run `suv:patch`; confirm Artifactory version matches `package.json`.

---

## Troubleshooting

| Symptom | Checks |
|---------|--------|
| CI: `Skipping … no publish trigger detected` | Commit message missing **`[build]`** on a feature branch — amend and push |
| CI: `pathspec '…' did not match any file(s) known to git` | Invalid **`react-components`** ref in `web_components/package.json` |
| Widget missing on SUV | DevTools Network → **All/JS** → `hiredscoreFetchLayout.js` should return **200** |
| Old UI after patch | `hs-web-components-bundle` version in `package.json` matches published Artifactory version; `yarn install` run; patch succeeded |
| Patch fails SSH | SUV ownership, Cloudflare `cloudflared` ProxyCommand (`suv-assistance`) |
| CORS / API errors in local-only web_components dev | Screenit backend, `config_embedded_components.yaml` port — see `web_components` README (local path, not SUV) |
| `start --suv` cannot connect | Hostname format, SUV running, not shared with another Quantum user |

**Qbit:** [troubleshooting qbit start](https://quantum.workday.build/docs/troubleshooting/qbit-start/) · [suv patch](https://quantum.workday.build/docs/reference/cli/cli/suv/#qbit-suv-patch)

---

## Agent guidelines

- **Bundle generation:** use [references/generate-bundle-walkthrough.md](references/generate-bundle-walkthrough.md) as the script. Present **one step at a time** with exact commands filled in for the user's workspace paths. Do not dump all steps without confirmation gates.
- Prefer the **Confluence runbook** when the user links it; align with [references/workflow.md](references/workflow.md).
- Ask for **Jira ticket**, **SUV hostname**, and whether they need **live dev** (`yarn fetch:start --suv`) vs **patch** (`yarn suv:patch`) if unclear.
- **Screenit-only** backend fixes → skip bundle publish; tell user to point SUV at their screenit/dev-env instead.
- For **new SUV** or **SSH/Cloudflare**, invoke **`suv-assistance`** instead of improvising connectivity steps.
