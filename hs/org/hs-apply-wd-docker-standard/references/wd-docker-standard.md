# Workday Docker Standard - reference

Distilled, actionable rules behind the `hs-apply-wd-docker-standard` migration. Authoritative
sources are the Confluence pages linked at the bottom; when they disagree with this file,
the Confluence pages win.

---

## 1. Approved base images (RBVM)

Workday's Release Based Vulnerability Management (RBVM) program **mandates** that every
Workday-built container is based on a Workday-approved OS image **sourced from
Artifactory** (the Artifactory copies carry extra security hardening/patching applied at a
faster cadence than upstream).

| Need | Use this base | Notes |
|---|---|---|
| General OS base (default) | `docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:latest` | Daily-patched AL2023 snapshot. amd64 + arm64. |
| Single-arch (prod-preferred) | `.../ambt/amazonlinux-2023-amd64:latest` or `...-arm64:latest` | Xray can scan single-arch; multiarch not yet. |
| Fedramp / FIPS | `.../ambt/amazonlinux-2023-fips-multiarch:latest` (or `-amd64` / `-arm64`) | FIPS partially enabled (`FIPS:NO-ENFORCE-EMS`). |
| Java / JVM | `docker-dev-artifactory.workday.com/java/al2023-jdk-<8\|11\|17\|21>:latest` | Approved Zulu JDK on AL2023. Don't hand-install a JDK. |
| Distroless (advanced) | `docker-public-artifactory.workday.com/distroless/<base\|cc\|static>` | Never `distroless/java*` (not patched). No shell/RPM. |
| Self-managed k8s platform images | build on an approved base above | See RBVM k8s policy. |

Standard `FROM` block this skill emits:

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}
```

**Multiarch caveat:** Workday officially *prefers teams not use multiarch in production*
(Xray vulnerability scanning does not yet support manifest lists, images are larger, and
replication tracking is harder). HiredScore's base-images convention is multiarch
`latest`; keep it unless the user wants single-arch or a pinned tag.

**Pinning & freshness:** `latest` is rebuilt and patched daily. For controlled uptake, pin
a `YYYY-MM-DD` tag (also a `YYYY.MM.DD` tag for renovate) and **refresh at least every 30
days**, or vulnerabilities reappear. RBVM cadence: certify on an approved image < 90 days
old at R1/R2 and **deploy within 30 days** of the release; goal is everything < 120 days
old twice a year. Don't fork base images.

**Not approved for Workday-built images:** Debian, Alpine, Ubuntu (Ubuntu only for GCP/GKE
use cases), raw upstream `amazonlinux`, CentOS (limited legacy use only), or anything
pulled directly from a public registry. Alpine/CentOS are **not FIPS-140-2** and are
banned from public cloud (without explicit Security approval) and from Fedramp entirely.

---

## 2. Third-party images - DRDRE

Third-party images are **out of RBVM scope** but must go through **DRDRE**:

- Pull only via `docker-public-artifactory.workday.com/<official-repo>/<image>:<tag>`.
  Use the **official** repo path - prepend `library/` for Docker-official images
  (`library/redis`, `library/nginx`), not the short name.
- Submitting for approval: Slack **Throg** app -> "Other Services" -> **"Proxy a Docker
  Image"**. DRDRE scans (JFrog Xray + OpenSSF scorecard) and approves/rejects within ~2h.
  Until approved, the image is not downloadable.
- DRDRE vulnerability thresholds (reject above): Critical 10, High 20, Medium 50, Low 100,
  Unknown 100. Approval lasts 9 months (auto-renewed if still in good standing).
- **Production:** promote the approved image from `docker-public-artifactory.workday.com`
  to `docker-release-artifactory.workday.com` using the proper promote method (preserve
  the manifest - do not re-tag/re-push single-arch, or it's misidentified as a Workday
  image). Never publish third-party images directly to dev/release/ECR.
- `COPY --from=<helper-image>` references obey the same rule (e.g.
  `docker-public-artifactory.workday.com/ghcr.io/astral-sh/uv:0.7.9`).

---

## 3. Dockerfile security checklist (Docker Security Standard)

Mark each `OK` / `FIX` / `MANUAL` during the gap assessment. Keywords per RFC 2119.

- [ ] Base layer is a **security-approved, internally-built** image from Artifactory (sec. 1).
- [ ] Container **does not install or run SSH**.
- [ ] **No unnecessary packages** installed (`--setopt=install_weak_deps=False`).
- [ ] **No unnecessary setuid/setgid** binaries added.
- [ ] **GPG RPM verification not disabled** (base image configures it; don't add `nogpgcheck`).
- [ ] **No secrets / sensitive info** in the Dockerfile, `ARG`, `ENV`, or any layer.
- [ ] **No `ADD` with remote/untrusted URLs** (use `COPY`; download+verify in `RUN`).
- [ ] **`EXPOSE`** used to declare ports; no privileged-port mapping for non-privileged apps.
- [ ] **Software update not on its own/single line** (combine `update`+`install`+`clean`).
- [ ] Container **creates and uses a non-root user** with explicit UID/GID (`10001`).
- [ ] Package caches cleaned (`dnf clean all && rm -rf /var/cache/dnf`).
- [ ] Multi-stage where build tooling is involved; final stage carries only runtime deps.
- [ ] No `FROM scratch` flattening (breaks RBVM base-layer SHA detection; use `--squash`).

Build / runtime requirements **reported as MANUAL** (not Dockerfile content): build with
`--pull --no-cache`; images scanned by Xray; never pulled directly from Docker Hub/outside
sources; signed via approved tooling; run non-privileged, drop unneeded capabilities, no
`--privileged`, `--security-opt=no-new-privileges`, read-only root FS where possible,
secrets via a KMS/Vault (never CLI/mounts/Dockerfile).

---

## 4. HiredScore house-style additions

```dockerfile
LABEL maintainer.teamname=<team>@workday.com
LABEL teamname.imagename=<image-name>

# Workday Root CA (AL2023 trust path + extractor)
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/eng/*.crt /etc/pki/ca-trust/source/anchors/
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/prod/*.crt /etc/pki/ca-trust/source/anchors/
RUN update-ca-trust extract

RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
WORKDIR /home/app
```

Note: AL2023 uses `update-ca-trust extract` with anchors under
`/etc/pki/ca-trust/source/anchors/` - **not** the Debian `update-ca-certificates` /
`/usr/local/share/ca-certificates/` pair.

---

## 5. apt / yum -> dnf cheatsheet (AL2023)

Collapse update+install+clean into one layer:

```dockerfile
RUN dnf update -y && dnf install -y --allowerasing --setopt=install_weak_deps=False \
        shadow-utils <packages...> \
 && dnf clean all
```

`dnf clean all` is required; appending `&& rm -rf /var/cache/dnf` is an **optional** size
trim. The merged base-images python al2023 files use only `dnf clean all` - match the
repo's convention.

Command mapping:

| Debian / AL2 | AL2023 |
|---|---|
| `apt-get update && apt-get install -y --no-install-recommends X` | `dnf install -y --setopt=install_weak_deps=False X` |
| `apt-get upgrade -y` | `dnf update -y` |
| `apt-get clean && rm -rf /var/lib/apt/lists/*` | `dnf clean all && rm -rf /var/cache/dnf` |
| `yum install -y X && yum clean all` | `dnf install -y X && dnf clean all` |

Common dev-package mapping:

| Debian | AL2023 |
|---|---|
| `build-essential` | `gcc gcc-c++ make` |
| `libc6-dev` | `glibc-devel` |
| `libffi-dev` | `libffi-devel` |
| `libpq-dev` | `libpq-devel` |
| `libxmlsec1-dev` | `xmlsec1-devel` |
| `libyaml-dev` | `libyaml-devel` |
| `zlib1g-dev` | `zlib-devel` |
| `pkg-config` | `pkgconfig` |
| `openssh-client` | `openssh-clients` |
| `libgomp1` | `libgomp` |
| `gnupg2`, `git`, `wget`, `tar`, `xz` | same names |

Runtime (final stage) typically needs the non-`-devel` variants: `libffi`, `libpq`,
`xmlsec1`, `libyaml`.

Python on AL2023 (pin NVRs for controlled uptake), then point `python`/`python3` at it:

```dockerfile
ARG PYTHON_MINOR=3.12
RUN dnf install -y "python${PYTHON_MINOR}" "python${PYTHON_MINOR}-pip" && dnf clean all
RUN ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python \
 && ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python3
```

Node on AL2023 (the patch level floats with the AL2023 package - e.g. `nodejs22` ->
`v22.22.2`; that is RBVM-correct, don't chase an exact upstream patch):

```dockerfile
RUN dnf install -y --setopt=install_weak_deps=False nodejs22 && dnf clean all
RUN npm i -g yarn@1.22.22   # or: corepack enable
```

**Namespaced runtimes:** AL2023 has no `amazon-linux-extras`; instead it ships
auto-patched, namespaced runtime packages (`nodejs20`, `nodejs22`, `python3.11`,
`python3.12`, ...). Prefer them over downloading upstream binaries - they track AL2023's
security cadence. Pin the NVR only when you need controlled uptake.

---

## 6. Artifactory registries

| Registry | Purpose |
|---|---|
| `docker-dev-artifactory.workday.com` | Dev content + AMBT base snapshots (AL2023, Java). Any Artifactory user can pull. |
| `docker-public-artifactory.workday.com` | Proxy/cache of docker.io, ghcr.io, gcr.io, quay.io, public.ecr.aws, registry.redhat.io, etc. Entry point for DRDRE. |
| `docker-release-artifactory.workday.com` | Production content, replicated to prod data centers. Promote here for prod. |
| `docker-images-{dev,integration,release}.wdpipeline.com` | In-region mirrors for Scylla/k8s pulls (pull-only). |

Build tip: always `docker build --pull --no-cache` so the base image is freshly fetched.

---

## 7. CI gates (HiredScore)

Migrated Dockerfiles must clear these CI checks:

- **hadolint `DL3026`** - the repo's `.hadolint.yaml` must trust the Artifactory registries
  used by `FROM` / `COPY --from`. Add them under `trustedRegistries`:

```yaml
trustedRegistries:
  - docker-dev-artifactory.workday.com
  - docker-release-artifactory.workday.com
  - docker-public-artifactory.workday.com
```

  Lint locally with the repo config (CI typically uses `failure-threshold: error`):

```bash
hadolint --config .hadolint.yaml path/to/Dockerfile
```

- **`validate-artifactory-images` (GitHub Action)** - checks that every `FROM` and
  `COPY --from=...` reference in the changed files **exists in Artifactory**. Make sure the
  base image and any helper images (e.g. `wd-root-ca`) are present before pushing.

---

## 8. Base-image build & registration (base-images + cicd)

Publishing a new base-image variant is a **two-repo change**:

- **base-images** - add the new `*-al2023.dockerfile`.
- **cicd** - add a matching `buildImages` entry in
  `cicd/repository-meta-data/<repo>/metadata-multi.yaml` (on `master`). The build pipeline
  reads its config from there, **not** from the source repo's `build.sh`, so without this
  entry no image is produced. Mirror the existing pattern, e.g.
  `imageRegistry: base/node-20-5-builder-al2023` ->
  `dockerfile: node/20-5/builder-al2023.dockerfile`.

Trigger & tagging:

- A commit message containing **`[build]`** triggers the CICD Argo build pipeline (any
  branch).
- The built **image tag is the git branch name** (base-images' weekly CronWorkflow pushes
  an empty `[build]` commit to a branch literally named e.g. `v0.2.0`).
- A premature `[build]` before the cicd metadata is merged to `master` is a **no-op** -
  prefer a local `docker build` smoke-test to validate the Dockerfile first.

Publishing / refreshing a pinned `vXXX` tag:

`base-images` has **two** build paths, and the consumer-pinned `:vXXX` tag comes from only
one of them:

- **Per-push CI** (cicd pipeline) tags each image with the **commit SHA** and **branch
  name** only - every base-image entry sets `tag.githubTag: false`, so a plain merge to
  `master` never produces `:vXXX`.
- **Weekly release build** - the `base-image-builds` CronWorkflow (Sun 07:05 GMT) force-
  recreates the git **branch named `vXXX`** from `master` with an empty `[build]` commit;
  because the **image tag == branch name**, that run is what stamps `:vXXX`.

So when a service pins `:vXXX` (e.g. `:v0.2.0`) and you need the new image **now** (not next
Sunday), after the `base-images` + `cicd` master PRs merge, **also open a PR
`master -> vXXX` and merge it with a `[build]` commit subject**:

```bash
gh pr create --repo HiredScore/base-images --base v0.2.0 --head master \
  --title "[build] base-images v0.2.0: <what changed>"
# repo may only allow squash - that is fine, keep [build] in the subject:
gh pr merge <pr> --repo HiredScore/base-images --squash \
  --subject "[build] base-images v0.2.0: <what changed>"
```

- The merge/squash **commit subject must contain `[build]`** - a plain merge does not
  trigger the pipeline (the sensor fires on `[build]`/`build:`, `master`/`main`, or a git
  tag).
- The `vXXX` branch is **ephemeral** (recreated weekly from `master`), so the PR is safe and
  non-destructive; do **not** delete the `master` head branch on merge.
- Alternatives: manually trigger the `base-image-builds` CronWorkflow in Argo (the intended
  mechanism), or wait for the weekly run.
- Verify (build + release promotion takes ~5-10 min):

```bash
skopeo list-tags --tls-verify=false \
  docker://docker-release-artifactory.workday.com/hiredscore/base/<image> | grep vXXX
```

---

## 9. Source Confluence pages

- Release Based Vulnerability Management Program / Approved Docker Images Matrix (TSP 3452129561): https://confluence.workday.com/pages/viewpage.action?pageId=3452129561
- Publishing, Promoting and Installing Docker Content using Artifactory (SAMBTKB 665026242): https://confluence.workday.com/pages/viewpage.action?pageId=665026242
- Migration to Amazon Linux and Google Distroless Base Docker Images (SAMBTKB 1539259437): https://confluence.workday.com/pages/viewpage.action?pageId=1539259437
- Amazon Linux 2023 Base Docker Images (SAMBTKB 3731371217): https://confluence.workday.com/pages/viewpage.action?pageId=3731371217
- Introducing DRDRE: Approval Mechanism for Third-Party Docker Images (SAMBTKB 2035583262): https://confluence.workday.com/pages/viewpage.action?pageId=2035583262
- Docker Security (sec 559005411): https://confluence.workday.com/pages/viewpage.action?pageId=559005411
- Docker Containers Security (sec 625620546): https://confluence.workday.com/pages/viewpage.action?pageId=625620546
- Docker Base container security checklist (sec 635607090): https://confluence.workday.com/pages/viewpage.action?pageId=635607090

HiredScore reference Dockerfiles (the house style this skill emits):

- `base-images` AL2023 builder: https://github.com/HiredScore/base-images/blob/master/python/3-12/builder-al2023.dockerfile
- `base-images` AL2023 final: https://github.com/HiredScore/base-images/blob/master/python/3-12/final-al2023.dockerfile
- `docker-images` ops-wf-toolbox: https://github.com/HiredScore/docker-images/blob/master/devops/ops-wf-toolbox/Dockerfile
