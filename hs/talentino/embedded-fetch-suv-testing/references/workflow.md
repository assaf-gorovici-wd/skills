# Embedded Fetch SUV testing — detailed workflow

Canonical doc: [Testing in Embedded Fetch with an SUV](https://confluence.workday.com/display/HSCG/Testing+in+Embedded+Fetch+with+an+SUV)

Update this reference when the Confluence page changes.

---

## Architecture (data flow)

```
web_components (source)
    → CircleCI build + npm publish
    → Artifactory: hs-web-components-bundle@<version>
    → embedded-fetch-wrapper depends on hs-web-components-bundle
    → qbit build / suv patch
    → SUV Static Asset Service (SAS)
    → Embedded Fetch widget in Workday UI
```

---

## A. Publish `web_components` bundle

**User-facing guided steps:** [generate-bundle-walkthrough.md](generate-bundle-walkthrough.md) (steps 1–9, copy-paste commands, CI success/failure table).

### Trigger

CircleCI publishes when **`SHOULD_PUBLISH=true`** (see `web_components/.circleci/config.yml`):

- Branch commit message contains **`[build]`** (feature branch), or
- **`master`** branch build

Version is computed by `web_components/scripts/calculate-and-write-artifactory-version.sh` (reads commit message for `[major]` / `[minor]` / default patch).

### Steps (author)

1. Verify **`react-components`** pin in `web_components/package.json` (valid branch/tag/SHA).
2. Commit changes in **`web_components`** with **`[build]`** in the message when testing from a branch (or merge to `master`).
3. Wait for CircleCI **`build_and_push`** — confirm **Build web_components** and **Publish bundle to Artifactory** are **not** skipped.
4. Capture **`CALCULATED_VERSION`** from Slack DM or CI logs (`hs-web-components-bundle` on Artifactory npm virtual).

### react-components

CI clones **`react-components`** at the ref pinned in `web_components/package.json` before building the bundle. Invalid ref → `pathspec '…' did not match any file(s) known to git` in **Build react-components**.

---

## B. Wire bundle into `embedded-fetch-wrapper`

1. Open `internal/apps/embedded-fetch-wrapper/package.json`.
2. Set dependency:

```json
"hs-web-components-bundle": "<CALCULATED_VERSION>"
```

3. From **`internal`** repo root:

```bash
yarn install
```

4. Commit the version bump (and lockfile if your team tracks `yarn.lock` changes for this package).

---

## C. Patch the SUV (persistent test build)

From `internal/apps/embedded-fetch-wrapper`:

```bash
yarn suv:patch --suv <suv-hostname>
```

Examples:

- Classic appqa: `i-abcdefg.workdaysuv.com`
- Cloudflare: use the HTTPS/SSH hostnames from **`suv-assistance`** (often `i-<id>.prd.workdaysuv.com` / `ssh-i-<id>.prd.workdaysuv.com`)

**Requires:** SSH access to the SUV (typically you own the instance).

**Effect:** Builds SAS bundle from current tree (including bumped `hs-web-components-bundle`), uploads to SUV SAS, reloads — no need to keep `yarn start` running locally.

---

## D. Live dev on SUV (HMR)

Use when iterating on **wrapper** code or when Qbit proxies assets without a new Artifactory publish (team-specific; confirm against Confluence).

From **`internal`** root (Confluence):

```bash
yarn fetch:start --suv <suv-hostname> --verbose
```

Or from the app:

```bash
cd internal/apps/embedded-fetch-wrapper
yarn install
yarn start --suv <suv-hostname> --verbose
```

Optional flags: `--auto`, `--user`, `--lush` — see embedded-fetch-wrapper README and Quantum docs.

**Quick UI troubleshooting:** DevTools Network → **All** or **JS** → confirm **`hiredscoreFetchLayout.js`** returns **200**.

---

## E. Verification checklist

- [ ] Artifactory has `hs-web-components-bundle@<version>` you bumped
- [ ] `package.json` in embedded-fetch-wrapper matches that version
- [ ] `yarn install` completed without resolution errors
- [ ] Patch or `start --suv` completed without SSH/SAS errors
- [ ] Embedded Fetch task loads in SUV with expected UI change
- [ ] Browser cache cleared if assets look stale

---

## Related links

| Topic | Link |
|-------|------|
| HSCG runbook | https://confluence.workday.com/display/HSCG/Testing+in+Embedded+Fetch+with+an+SUV |
| embedded-fetch-wrapper README | `internal/apps/embedded-fetch-wrapper/README.md` |
| web_components local dev | `web_components/README.md` (Screenit — not SUV path) |
| Qbit SUV patch | https://quantum.workday.build/docs/reference/cli/cli/suv/#qbit-suv-patch |
| SAS guide | https://uiplat.workday.build/sas/ |
