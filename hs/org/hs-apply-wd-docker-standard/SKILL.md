---
name: hs-apply-wd-docker-standard
description: "Migrate a Dockerfile to Workday's Docker standards: rebase onto the RBVM-approved Amazon Linux 2023 base from Artifactory (docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch), apply Docker Security Standard hardening (non-root UID 10001, no SSH or secrets, dnf cache hygiene, Workday Root CA, multi-stage builder/final), and route third-party images through DRDRE / docker-public-artifactory. Use when the user wants to make a Dockerfile Workday or RBVM compliant, migrate a base image to Amazon Linux 2023 (AL2023), harden a container to the Workday Docker Security Standard, or convert a Debian, Alpine, Ubuntu, or ECR Dockerfile to approved Artifactory base images. Not for a plain FROM registry remap - use dockerfile-image-migration for that."
disable-model-invocation: true
---

# Dockerfile Workday Standard Migration

Rewrite an existing Dockerfile so it complies with Workday's Docker requirements: an
**RBVM-approved Amazon Linux 2023 (AL2023) base image sourced from Artifactory**, the
**Workday Docker Security Standard** hardening rules, **DRDRE** approval for any
third-party images, and the HiredScore house style (multi-stage `builder` / `final`,
non-root UID `10001`, Workday Root CA, pinned package NVRs).

The normative rules, the approved-image matrix, the `apt`/`yum` -> `dnf` cheatsheet, and
links to every source Confluence page live in
[references/wd-docker-standard.md](references/wd-docker-standard.md). Worked before/after
migrations are in [references/examples.md](references/examples.md). Read those when you
need the full detail; this file is the workflow.

## When to use

- "Make this Dockerfile Workday / RBVM compliant."
- "Migrate this image to Amazon Linux 2023 / AL2023."
- "Harden this container to the Workday Docker Security Standard."
- Converting a Debian / `slim-bookworm`, Alpine, Ubuntu, raw `amazonlinux`, or ECR-based
  Dockerfile onto approved Artifactory base images.

## When NOT to use

- A purely mechanical swap of `FROM` registry prefixes to Artifactory (no rebase, no
  hardening) -> use the **`dockerfile-image-migration`** skill instead.

## Prerequisites

- The target Dockerfile path(s). If several exist, confirm which to migrate.
- For optional validation: `skopeo` on PATH and network access to
  `docker-dev-artifactory.workday.com` and `docker-public-artifactory.workday.com`.

## Guardrails

This skill only **reads/edits Dockerfiles** and runs **read-only** image checks
(`skopeo inspect` / `list-tags`). Never embed secrets, never run destructive commands,
never weaken a rule the user already satisfies. Anything that must happen outside the
Dockerfile (DRDRE submission, promotion, build flags, scanning) is **reported**, not
silently performed.

---

## Step 1 - Locate the Dockerfile and gather context

Find the Dockerfile(s) to migrate. Then use `AskQuestion` to capture the two facts that
change which base image and rules apply:

1. **Deployment target** - `AWS (non-Fedramp)`, `AWS Fedramp`, `GCP / GKE`, or
   `Private Data Center`. Fedramp and GCP change the approved-image set and force FIPS
   considerations (see the matrix in the standard reference).
2. **Runtime / language** - `Python`, `Node`, `Java/JVM`, `Go`, `other`, or
   `none (OS only)`. This decides whether to install a runtime onto AL2023 or to start
   from an approved language base (e.g. Zulu JDK images for Java).

Note whether the image runs in **production** (affects pinning, promotion, and the
multiarch caveat).

## Step 2 - Parse and gap-assess against the standard

**First, look for an existing AL2023 precedent.** Search the same repo (and the
`base-images` repo) for an already-migrated `*-al2023.dockerfile`. If one exists, match its
house-style exactly - label format, NVR-pinned `ARG`s, the `dnf clean` commands, the
Workday Root CA path, and the repo's `.hadolint.yaml` - rather than inventing your own. (In
the admin-center migration the repo already had merged `python/3-12/*-al2023.dockerfile`
files; matching them was faster and avoided CI surprises.)

Read the Dockerfile and extract, per stage: the `FROM` reference (registry, repo, tag,
`AS` alias), package manager, `USER`, `ADD` usage, `EXPOSE`, any inline
secrets/tokens/`ARG` credentials, and whether the build is multi-stage.

Produce a **compliance gap report** - one line per checklist item with
`OK` / `FIX` / `MANUAL`. Use the checklist in
[references/wd-docker-standard.md](references/wd-docker-standard.md). Show it to the user
before changing anything.

## Step 3 - Rebase the base image(s) to an approved source

Replace every non-approved base (`*-slim-bookworm` / Debian, Alpine, Ubuntu, raw
`amazonlinux`, ECR `*.dkr.ecr.*`, or direct `docker.io`) with the approved AL2023
snapshot, using exactly this form (the multiarch image the user/HiredScore standard
expects):

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}
```

Rules:

- Source AL2023 from **`docker-dev-artifactory.workday.com`** (daily security-patched
  snapshot), **not** the deprecated docker-public `amazonlinux`.
- **Java/JVM**: prefer the approved Zulu images
  `docker-dev-artifactory.workday.com/java/al2023-jdk-<8|11|17|21>` instead of installing
  a JDK yourself.
- **Distroless** (only if the user explicitly wants it): from
  `docker-public-artifactory.workday.com/distroless/<base|cc|static>` - never the
  distroless `java` variants.
- **Third-party / public images** (e.g. `redis`, `nginx`, helper tools): must be pulled
  via `docker-public-artifactory.workday.com/<official-repo>/<image>:<tag>` (prepend
  `library/` for Docker-official images), be **DRDRE-approved**, and for production be
  promoted to `docker-release-artifactory.workday.com`. `COPY --from=...` helper images
  (e.g. `uv`) follow the same rule. Flag the DRDRE submission as a MANUAL follow-up.

Tell the user about the **multiarch caveat** (Workday discourages multiarch for prod
because Xray cannot yet scan manifest lists) and the **pinning cadence** (use a
`YYYY-MM-DD` tag for controlled uptake; refresh at least every 30 days). HiredScore's
convention is multiarch `latest`, so keep it unless the user opts to pin.

**Phased `-al2023` variant (base / shared images).** When migrating a base image that other
Dockerfiles consume, don't rewrite the legacy file in place. Create a **new
`<role>-al2023.dockerfile`** alongside it; the built image name gains a `-al2023` suffix
(e.g. `base/node-20-5-builder-al2023`) and can keep the existing tag (e.g. `v0.2.0`).
Consumers repoint `FROM ...-al2023:<tag>` at their own pace - a safe, reversible rollout.

**Coming from Alpine:** delete `apk add ...` lines - `apk` does not exist on AL2023. The
tools they installed (e.g. `git`, `openssh-clients`) either ship in the AL2023 base or get
installed via `dnf` in Step 4.

## Step 4 - Translate the package manager and install hygiene

Convert `apt-get ...` / `yum ...` to **`dnf`** with AL2023 hygiene, collapsed into a
single `RUN` (never a lone `dnf update` line - it defeats layer cache freshness):

```dockerfile
RUN dnf update -y && dnf install -y --allowerasing --setopt=install_weak_deps=False \
        shadow-utils <packages...> \
 && dnf clean all
# `dnf clean all` is required; appending `&& rm -rf /var/cache/dnf` is an optional size
# trim - match the repo's existing al2023 convention (base-images python al2023 omits it).
```

- Add **`shadow-utils`** wherever `useradd`/`groupadd` is used.
- Map Debian dev packages to AL2023 (`libffi-dev` -> `libffi-devel`, `libpq-dev` ->
  `libpq-devel`, `build-essential` -> `gcc gcc-c++ make`, etc.); the full table is in the
  standard reference.
- **Use AL2023 namespaced runtime packages.** `dnf install -y nodejs20 | nodejs22 |
  python3.12` are RBVM-approved and **auto-patched**; the patch level **floats** with the
  AL2023 package (e.g. `nodejs22` -> `v22.22.2`) - that is correct. Don't download exact
  upstream patch binaries to chase an old version (they are CVE-prone). For Node, add
  `yarn` via `npm i -g yarn@<ver>` or `corepack enable`.
- Do **not** disable GPG verification. Do **not** install unnecessary packages or SSH.
- Pin package NVRs (`python3.12-${PYTHON_NVR}`) only when you need controlled uptake;
  otherwise the floating namespaced package is preferred.

## Step 5 - Apply security hardening and house-style

Enforce the Docker Security Standard items and HiredScore conventions:

- **Non-root user** with explicit UID/GID `10001`, then switch to it:

```dockerfile
RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
```

  (For runtime-only images a `USER 10001:10001` is acceptable.)

  **Builder vs final:** non-root UID `10001` is **required on the final/runtime stage**. A
  **builder** stage may stay **root with `WORKDIR /root`** when a consuming Dockerfile does
  `COPY --from=builder /root/...` - forcing non-root there breaks those copies. Decide
  deliberately based on what downstream consumers expect.
- **No SSH**, **no secrets** (no tokens/passwords in `ENV`, `ARG`, or layers), **no
  unnecessary setuid/setgid** binaries.
- **No `ADD` from remote URLs** - use `COPY`, or download + verify checksum in a `RUN`.
- Declare **`EXPOSE`** for any served port; never map privileged ports.
- **Workday Root CA** (HiredScore standard), using the AL2023 trust path:

```dockerfile
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/eng/*.crt /etc/pki/ca-trust/source/anchors/
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/prod/*.crt /etc/pki/ca-trust/source/anchors/
RUN update-ca-trust extract
```

- **Image labels**:

```dockerfile
LABEL maintainer.teamname=<team>@workday.com
LABEL teamname.imagename=<image-name>
```

- Avoid `FROM scratch` flattening - it hides the base-image layers RBVM relies on. If size
  matters, use BuildKit `--squash` instead (note it for the user).

## Step 6 - Restructure into multi-stage builder / final

If the image compiles or installs build-only tooling, split into a `builder` stage (gcc,
`-devel` packages, source build) and a `final` stage that installs only runtime
dependencies and `COPY --from=builder` the artifacts. Both stages start `FROM` the AL2023
base. Keep the builder's `WORKDIR` (often `/root`) stable if consumers copy from a fixed
path (see the builder-vs-final note in Step 5). See the builder/final pair in
[references/examples.md](references/examples.md).

## Step 7 - Present the diff and confirm

Show the proposed new Dockerfile (or a clear before/after diff) **plus** the updated
compliance checklist (every item now `OK` or `MANUAL`). Use `AskQuestion` to confirm
before writing. If anything is `MANUAL` (DRDRE, promotion, scanning), list it explicitly
so the user knows the Dockerfile alone is not "done".

## Step 8 - Write the Dockerfile and report follow-ups

On confirmation, write the migrated Dockerfile. Preserve unrelated content and `AS`
aliases. Then summarize the **manual follow-ups** that live outside the Dockerfile:

- Submit any third-party image for **DRDRE** approval (Throg Slack app ->
  "Proxy a Docker Image") and **promote** to `docker-release-artifactory.workday.com` for
  prod.
- Build with **`--pull --no-cache`** so the base is always re-fetched.
- **Deploy within 30 days** of the Workday R1/R2 release; keep images < 120 days old;
  never promote `latest`/generic tags to release - use a unique versioned or date tag.
- Scan the derived image with **JFrog Xray**.

## CI gates to expect (HiredScore)

The migrated Dockerfile must pass these checks - verify them before/with Step 7:

- **hadolint `DL3026` (trusted registries).** The repo's `.hadolint.yaml` must list the
  Artifactory registries under `trustedRegistries` (at least
  `docker-dev-artifactory.workday.com`, plus `docker-release-artifactory.workday.com` /
  `docker-public-artifactory.workday.com` if referenced) or the lint job fails. Lint
  locally with the repo's config at its threshold:

```bash
hadolint --config .hadolint.yaml <Dockerfile>   # CI often uses failure-threshold: error
```

- **`validate-artifactory-images` (GHA).** Validates that every `FROM` and
  `COPY --from=...` reference **resolves in Artifactory** (changed files only). Ensure the
  base **and** helper images (e.g. `wd-root-ca`) actually exist there.

## Validate with a local build smoke-test

Prefer a real local build over a premature `[build]` (which is a **no-op** until the new
image is registered in cicd metadata on master - see below). Build each stage and verify
the runtime:

```bash
docker build --pull --no-cache -f <role>-al2023.dockerfile -t wd-smoke:builder --target builder .
docker build --pull --no-cache -f <role>-al2023.dockerfile -t wd-smoke:final .
docker run --rm wd-smoke:final sh -lc 'id && <runtime> --version && \
  ls /etc/pki/ca-trust/extracted >/dev/null && echo CA-OK'
```

Confirm: the expected runtime version, `id` shows **uid `10001`** on the final image, and
the **Workday Root CA** is present. For a lighter check (no build), `skopeo` confirms a
reference resolves:

```bash
skopeo inspect --raw --tls-verify=false \
  docker://docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:latest
```

On failure, revisit Step 3 (tag/path) or Step 4 (packages).

## HiredScore base-image migration notes (base-images + cicd)

Migrating a shared base image is a **two-repo change**:

- The CICD build pipeline reads its build config from
  **`cicd/repository-meta-data/<repo>/metadata-multi.yaml` on `master`**, not from the
  source repo's `build.sh`. A new `*-al2023.dockerfile` only produces an image once a
  matching **`buildImages`** entry (its `imageRegistry` -> `dockerfile` mapping) is added
  there.
- The built **image tag derives from the git branch name**, and a commit message
  containing **`[build]`** triggers the Argo build pipeline (on any branch).
- So open PRs in **both** `base-images` (the Dockerfiles) and `cicd` (the metadata), then
  let consumers repoint to the new `-al2023` image.

**Publishing a pinned `vXXX` tag (when consumers pin `:vXXX`).** Per-push CI only tags
images with the commit **SHA + branch name** (`tag.githubTag: false`), so merging the
Dockerfile to `master` does **not** create the `:vXXX` image - the `:vXXX` tag is produced
by a build running on a git branch **literally named `vXXX`**. So if consumers pin e.g.
`:v0.2.0`, after the `master` PRs merge, **also open a PR `master -> vXXX` and merge it with
a `[build]` commit subject** to publish the tag now; otherwise it only appears on the next
weekly `base-image-builds` run. The `vXXX` branch is ephemeral (recreated weekly from
`master`), so this is safe. See section 8 of
[references/wd-docker-standard.md](references/wd-docker-standard.md).
