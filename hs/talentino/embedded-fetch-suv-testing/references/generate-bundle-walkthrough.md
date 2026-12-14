# Guided walkthrough — generate a test `hs-web-components-bundle`

Use this when the user needs a **new Artifactory bundle from their branch** before SUV testing.

**Agents:** walk the user through **one numbered step at a time**. After each step, confirm success (CI green, version copied, install OK) before continuing. Ask for missing inputs: Jira ticket, SUV hostname, react-components branch/tag if UI changed in that repo.

Canonical Confluence: [Testing in Embedded Fetch with an SUV](https://confluence.workday.com/display/HSCG/Testing+in+Embedded+Fetch+with+an+SUV)

---

## Before you start

| Question | If yes | If no |
|----------|--------|-------|
| Did you change **UI** in `web_components` or `react-components`? | Continue below | **Skip bundle publish** — screenit-only / backend fixes do not need a new bundle |
| Did you change **`react-components`**? | Push that branch **first**, then update the pin in step 2 | Skip step 2 pin update |

---

## Step 1 — Open `web_components`

```bash
cd /path/to/your-workspace/web_components
```

Replace the path with the user's actual clone (e.g. `~/hiredscore/git/web_components`).

---

## Step 2 — Check the `react-components` pin

Open `web_components/package.json` and find:

```json
"react-components": "git+ssh://git@github.com:HiredScore/react-components.git#<REF>"
```

**`<REF>`** must be a **real** branch, tag, or commit SHA on `HiredScore/react-components`.

Quick check (optional):

```bash
git ls-remote git@github.com:HiredScore/react-components.git <REF>
```

- **Success:** one line with a commit SHA → pin is valid.
- **Empty / error:** fix `<REF>` before pushing, or CircleCI fails with  
  `pathspec '<ref>' did not match any file(s) known to git` in **Build react-components**.

If your UI change is only in `web_components`, leave the existing pin as-is.

---

## Step 3 — Commit with `[build]` (required on branches)

CircleCI only publishes when **`SHOULD_PUBLISH=true`**:

- Feature branch → commit message **must** include **`[build]`**
- `master` → publishes without `[build]`

```bash
git add .
git commit -m "HSDEV-<ticket> <short description> [build]"
git push -u origin HEAD
```

**Example:**

```bash
git commit -m "HSDEV-45730 test EF filter fix on SUV [build]"
git push -u origin HSDEV-45730-ef-es-filter-no-req
```

> Confluence sometimes shows a commit message **without** `[build]`. If CI logs say **Skipping … no publish trigger detected**, add `[build]` and push again.

---

## Step 4 — Watch CircleCI

Open the **web_components** pipeline for your branch. Confirm these steps **run** (not skipped):

| Step | Expected |
|------|----------|
| Prepare CI context | `SHOULD_PUBLISH=true`, `CALCULATED_VERSION=3.x.y` |
| Build react-components | Completes (or fix pin in step 2) |
| Build web_components | Completes |
| Publish bundle to Artifactory | `npm publish` succeeds |

**Failure signals:**

| Log message | Fix |
|-------------|-----|
| `Skipping … no publish trigger detected` | Add `[build]` to commit message; push |
| `pathspec '…' did not match any file(s) known to git` | Fix `react-components` ref in `package.json`; commit; push |
| Build react-components failed | Check pin, branch pushed, CircleCI GitHub access |

---

## Step 5 — Copy the generated version

When publish succeeds, copy **`CALCULATED_VERSION`** (e.g. `3.1.41`):

1. **Slack DM** (preferred):  
   `Build ready for testing. web_components 3.1.41 published to Artifactory`
2. **CircleCI** → **Publish bundle to Artifactory** or **Prepare CI context** logs.

Save this as **`X.Y.Z`** — you need it for the next repo.

---

## Step 6 — Bump `embedded-fetch-wrapper`

```bash
cd /path/to/your-workspace/internal
```

Edit `apps/embedded-fetch-wrapper/package.json`:

```json
"hs-web-components-bundle": "X.Y.Z"
```

Use the exact version from step 5 (not the old pin).

---

## Step 7 — Install dependencies

From **`internal`** repo root:

```bash
yarn install
```

Wait until it finishes with no resolution errors.

---

## Step 8 — Run against your SUV

**Live dev (HMR)** — from `internal` root (Confluence style):

```bash
yarn fetch:start --suv <your-suv-host>.workdaysuv.com --verbose
```

Equivalent from the app folder:

```bash
cd apps/embedded-fetch-wrapper
yarn start --suv <your-suv-host>.workdaysuv.com --verbose
```

**Persistent patch** (no local dev server):

```bash
cd apps/embedded-fetch-wrapper
yarn suv:patch --suv <your-suv-host>.workdaysuv.com
```

Replace `<your-suv-host>` with e.g. `i-abcdefg` (full hostname: `i-abcdefg.workdaysuv.com` or Cloudflare host from **suv-assistance**).

---

## Step 9 — Verify on the SUV

1. Open the Embedded Fetch task in Workday on the SUV.
2. **Quick UI check:** DevTools → Network → filter **All** or **JS** (not only Fetch/XHR).
3. Confirm **`hiredscoreFetchLayout.js`** is requested and returns **200**.
4. Confirm your UI change is visible; hard-refresh if stale.

---

## Agent checklist (copy for the user)

- [ ] Step 2: `react-components` ref valid (if UI changed there)
- [ ] Step 3: pushed with **`[build]`** on branch
- [ ] Step 4: CircleCI publish steps **not** skipped
- [ ] Step 5: copied **`X.Y.Z`** from Slack or CI
- [ ] Step 6–7: bumped `package.json` + `yarn install`
- [ ] Step 8: `fetch:start --suv` or `suv:patch` succeeded
- [ ] Step 9: widget loads, `hiredscoreFetchLayout.js` → 200
