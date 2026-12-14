# Worked migrations

Before/after pairs showing the target output of `hs-apply-wd-docker-standard`. They follow the
real HiredScore `base-images` AL2023 files and the `ops-wf-toolbox` image.

---

## Example 1 - Python builder: Debian `slim-bookworm` -> AL2023

### Before (not compliant: Debian base, `apt`)

```dockerfile
FROM docker-public-artifactory.workday.com/library/python:3.12.12-slim-bookworm

ENV PDM_VERSION=2.22.1
ENV PDM_NO_CACHE=1

RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    build-essential git gnupg2 \
    libc6-dev libffi-dev libpq-dev libxmlsec1-dev libyaml-dev \
    libgomp1 pkg-config openssh-client wget zlib1g-dev && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
WORKDIR /home/app
```

### After (compliant: AL2023 from Artifactory, `dnf`, labels, pinned NVRs)

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}

LABEL maintainer.teamname=hsplatformcloud@workday.com
LABEL teamname.imagename=python-3-12-al2023-builder

ARG PYTHON_MINOR=3.12
ARG PYTHON_NVR=3.12.12-2.amzn2023.0.5
ARG PYTHON_PIP_NVR=23.2.1-4.amzn2023.0.9

ENV PDM_VERSION=2.22.1
ENV PDM_NO_CACHE=1

RUN dnf update -y && dnf install -y --allowerasing --setopt=install_weak_deps=False \
    shadow-utils gcc gcc-c++ make git gnupg2 wget tar xz \
    glibc-devel libffi-devel libpq-devel xmlsec1-devel libyaml-devel \
    libgomp pkgconfig openssh-clients zlib-devel \
    "python${PYTHON_MINOR}-${PYTHON_NVR}" \
    "python${PYTHON_MINOR}-libs-${PYTHON_NVR}" \
    "python${PYTHON_MINOR}-devel-${PYTHON_NVR}" \
    "python${PYTHON_MINOR}-pip-${PYTHON_PIP_NVR}" && \
    dnf clean all && rm -rf /var/cache/dnf

RUN ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python && \
    ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python3

RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
WORKDIR /home/app
ENV PATH="/home/app/.local/bin:$PATH"
```

What changed: approved AL2023 base from `docker-dev-artifactory`; `apt` -> `dnf` with weak
deps off + cache clean; Debian `-dev` packages -> AL2023 `-devel`; `shadow-utils` added for
`useradd`; image labels; pinned Python NVRs for controlled uptake; non-root UID `10001`
retained.

---

## Example 2 - Python final/runtime stage with Workday Root CA

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}

LABEL maintainer.teamname=hsplatformcloud@workday.com
LABEL teamname.imagename=python-3-12-al2023-final

ARG PYTHON_MINOR=3.12
ARG PYTHON_NVR=3.12.12-2.amzn2023.0.5
ARG PYTHON_PIP_NVR=23.2.1-4.amzn2023.0.9

# Runtime libs only (no -devel / compilers in the final image)
RUN dnf update -y && dnf install -y \
    shadow-utils \
    "python${PYTHON_MINOR}-${PYTHON_NVR}" \
    "python${PYTHON_MINOR}-libs-${PYTHON_NVR}" \
    "python${PYTHON_MINOR}-pip-${PYTHON_PIP_NVR}" \
    libffi libpq xmlsec1 libyaml && \
    dnf clean all && rm -rf /var/cache/dnf

RUN ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python && \
    ln -sf /usr/bin/python${PYTHON_MINOR} /usr/bin/python3

# Workday Root CA (AL2023 trust path)
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/eng/*.crt /etc/pki/ca-trust/source/anchors/
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/prod/*.crt /etc/pki/ca-trust/source/anchors/
RUN update-ca-trust extract

RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
WORKDIR /home/app
ENV PATH="/home/app/.venv/bin:$PATH"
```

Contrast with the Debian version, which used
`COPY ... /usr/local/share/ca-certificates/` + `update-ca-certificates`. AL2023 uses the
`/etc/pki/ca-trust/source/anchors/` path with `update-ca-trust extract`.

---

## Example 3 - Multi-stage tool image (ops-wf-toolbox style), non-root, helper from Artifactory

A runtime that builds a tool in a `builder` stage and copies it into a clean AL2023
runtime. Note the `USER 10001:10001` and that everything is sourced from Artifactory.

```dockerfile
ARG BASE=docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:latest

FROM ${BASE} AS builder
ARG SKOPEO_VERSION=v1.20.1
RUN dnf install -y --setopt=install_weak_deps=False \
        git make gcc golang glibc-devel \
 && dnf clean all
WORKDIR /src
RUN git clone --depth 1 --branch ${SKOPEO_VERSION} https://github.com/containers/skopeo.git . \
 && CGO_ENABLED=0 make bin/skopeo BUILDTAGS="containers_image_openpgp" DISABLE_DOCS=1 \
 && install -m 0755 bin/skopeo /usr/local/bin/skopeo

FROM ${BASE}
RUN dnf install -y --setopt=install_weak_deps=False awscli-2 python3.12 python3.12-pip \
 && dnf clean all && rm -rf /var/cache/dnf
COPY --from=builder /usr/local/bin/skopeo /usr/local/bin/skopeo
USER 10001:10001
```

---

## Example 4 - Third-party image via DRDRE / docker-public

### Before (not compliant: direct Docker Hub pull, short name)

```dockerfile
FROM redis:7.2-alpine
```

### After (compliant: official repo path via docker-public-artifactory)

```dockerfile
FROM docker-public-artifactory.workday.com/library/redis:7.2
```

MANUAL follow-ups reported to the user:

1. Submit `library/redis:7.2` for **DRDRE** approval (Throg Slack -> "Proxy a Docker
   Image") if not already approved; it won't pull until approved.
2. Alpine is **not FIPS-140-2** - drop the `-alpine` variant; not allowed in public cloud
   (without Security approval) or Fedramp. Prefer a non-Alpine official tag.
3. For production, **promote** the approved image to
   `docker-release-artifactory.workday.com` (preserve the manifest; don't re-tag
   single-arch).
4. Keep the version current and re-scan with Xray.

---

## Example 5 - Node base image: Alpine -> AL2023 (builder root, final non-root)

From the real `base-images` Node migration. As with python, the **builder** and **final**
are **separate base images** (`base/node-<ver>-builder-al2023`,
`base/node-<ver>-final-al2023`), published as the phased `-al2023` variant alongside the
legacy Alpine ones and keeping the `v0.2.0` tag. AL2023 has no `apk`; Node comes from the
namespaced `dnf` package (`nodejs20` / `nodejs22`), whose patch floats (e.g. `nodejs22` ->
`v22.22.2`). The builder below is the `node-22-20` variant (the one smoke-tested); the
`node-20-5` variant is identical but installs `nodejs20`.

### Builder image (AL2023, stays root at `/root`)

The builder is **kept root with `WORKDIR /root`** because consuming Dockerfiles do
`COPY --from=builder /root/...`; forcing non-root here would break those copies.

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}

LABEL maintainer.teamname=hsplatformcloud@workday.com
LABEL teamname.imagename=node-22-20-al2023-builder

# nodejs22 patch level floats with AL2023 (resolves to node v22.22.2); yarn via npm
RUN dnf update -y && dnf install -y --allowerasing --setopt=install_weak_deps=False \
        shadow-utils git gnupg2 tar xz openssh-clients nodejs22 \
 && dnf clean all
RUN npm i -g yarn@1.22.22

# Pre-trust GitHub's host key for private git+ssh deps (replaces the Alpine apk/ssh setup)
RUN mkdir -p /root/.ssh && ssh-keyscan github.com >> /root/.ssh/known_hosts

WORKDIR /root
```

### Final image (AL2023, non-root `app` UID 10001, Workday Root CA)

```dockerfile
ARG AL2023_TAG=latest
FROM docker-dev-artifactory.workday.com/ambt/amazonlinux-2023-multiarch:${AL2023_TAG}

LABEL maintainer.teamname=hsplatformcloud@workday.com
LABEL teamname.imagename=node-22-20-al2023-final

RUN dnf update -y && dnf install -y --setopt=install_weak_deps=False \
        shadow-utils nodejs22 \
 && dnf clean all

COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/eng/*.crt /etc/pki/ca-trust/source/anchors/
COPY --from=docker-release-artifactory.workday.com/hiredscore/devops/wd-root-ca \
  /output/prod/*.crt /etc/pki/ca-trust/source/anchors/
RUN update-ca-trust extract

RUN useradd --create-home -u 10001 --shell /bin/bash app
USER app
WORKDIR /home/app
```

### Consumer repoint (delete the `apk` line; builder `WORKDIR /root` stays)

```dockerfile
# before (Alpine base + apk)
FROM docker-release-artifactory.workday.com/hiredscore/base/node-20-5-builder:v0.2.0 AS builder
RUN apk add --no-cache git            # <- delete: no apk on AL2023 (base ships git + openssh-clients)

# after (AL2023 -al2023 variant, same v0.2.0 tag)
FROM docker-release-artifactory.workday.com/hiredscore/base/node-20-5-builder-al2023:v0.2.0 AS builder
# COPY --from=builder /root/dist & /root/node_modules still resolve (WORKDIR /root unchanged)
```

Verified from the local build smoke-test (`docker build` of builder then final): builder
gives **node v22.22.2** + **yarn 1.22.22** as **root** at **`/root`**; final runs as
**`app` (uid 10001)** at **`/home/app`** with the **Workday Root CA trust store extracted
(202 certs)**. This proves the AL2023 logic end-to-end - far stronger than a premature
`[build]`, which is a no-op until the cicd `-al2023` metadata is merged to `master`.

---

## Worked precedent

This skill's AL2023 / Node guidance is grounded in a real, end-to-end migration:

- **base-images** PR [#66](https://github.com/HiredScore/base-images/pull/66) - the new
  `node-*-builder-al2023.dockerfile` / `final-al2023.dockerfile` variants.
- **cicd** PR [#658](https://github.com/HiredScore/cicd/pull/658) - the matching
  `buildImages` entries in `repository-meta-data/base-images/metadata-multi.yaml`.
- **admin-center** PR [#43](https://github.com/HiredScore/admin-center/pull/43) - the
  consumer repoint to the `-al2023:v0.2.0` images (deleting the `apk` line).
- **base-images** PR [#67](https://github.com/HiredScore/base-images/pull/67) - the
  follow-up `master -> v0.2.0` `[build]` (squash) merge that actually published the
  `:v0.2.0` tag for the new AL2023 images (per-push CI only tags SHA + branch name, so this
  step was required).
- Tickets: **HSDEV-46088** (base-images + cicd) and its child **HSDEV-46089**
  (admin-center repoint).
