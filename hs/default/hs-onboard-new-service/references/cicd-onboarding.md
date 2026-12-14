# CI/CD Onboarding (build + CD)

Everything needed to get a new service building images and auto-deploying. Companion to the
mainline steps 0-5 in `SKILL.md`.

Pipeline background: cicd `docs/build-and-push-flow.md`, `docs/metadata-multi-yaml-reference.md`,
`docs/cd-sensors-and-gitops.md`. Confluence:
[Image Multi-Arch Build and Push Solution](https://confluence.workday.com/display/HSTECHOPS/Image+Multi-Arch+Build+and+Push+Solution).

## 0. GitHub repository

- Request the repo in `#ask-platform-admin`, named after the service.
- Add `it-observer-hs` (it@hiredscore.com) as a **read** collaborator. The build clones via
  `git-sync` using that account's read-only SSH key; without it every build fails at clone.

## 1. Base image — AL2023 from Artifactory

- Workday policy: base images must be **AL2023-based** and pulled from **Workday Artifactory**.
- Example: `docker-release-artifactory.workday.com/hiredscore/base/python-3-12-final-al2023:v0.2.0`.
- Source of compliant images: [base-images](https://github.com/HiredScore/base-images).
- Non-AL2023 images are being removed; do not introduce new ones.

## 2. ECR creation — `wft-ecr-repository-creator`

The build fails if ECR repos do not exist, so do this **before** the first build. This is an
**Argo workflow submission**, not a manual endpoint call.

- Template:
  [`wft-ecr-repository-creator`](https://argoworkflows-cicd.omcomcom.com/workflow-templates/image-build-push/wft-ecr-repository-creator)
  in namespace `image-build-push`. Open it in the Argo UI and click **Submit**.
- Inputs:

| Input | Value |
|-------|-------|
| `ecr_base_name` | must equal `imageRegistry` in `metadata-multi.yaml` |
| `create_base_repository` | `"true"` |
| `create_cache_mode` | `"ALL_ARCH_CACHE"` |
| `create_mutable_repository` | `"true"` |
| `scan_on_push` | `"true"` |

- Cache repos are created as `{base}-cache-{arch}` (e.g. `my-svc-cache-amd64`, `my-svc-cache-arm64`).
- The ECR creator uses the `ecr-creator-sa` ServiceAccount (`ecr:CreateRepository`, etc.).

## 3. Webhook — `wft-github-webhook-creator`

Same pattern: hand the developer the template link with inputs prefilled and ask them to
**Submit**.

- Template:
  [`wft-github-webhook-creator`](https://argoworkflows-cicd.omcomcom.com/workflow-templates/image-build-push/wft-github-webhook-creator)
  in namespace `image-build-push`.
- Inputs:

| Input | Value |
|-------|-------|
| `repository_name` | the repo name |
| `operation` | `"CREATE_HOOK"` |
| `hook_endpoint_url` | `"https://image-build-push-cicd.omcomcom.com/push"` |
| `github_webhook_events` | `"push"` |

## 4. cicd PR — build metadata + CD config (ONE PR)

Open a single PR to [cicd](https://github.com/HiredScore/cicd) (commit message tagged
`[build]`) containing both files below. Worked example (both `metadata-multi.yaml` and `cd/`):
[cicd#461](https://github.com/HiredScore/cicd/pull/461/files).

### 4a. `repository-meta-data/{repo}/metadata-multi.yaml`

The folder name **MUST** match the GitHub repo name. Minimal working example
(`continuity-planning-service`):

```yaml
buildImages:
  - name: continuity-planning-service
    enabled: true
    postProcess:
      enabled: true
      cd:
        enabled: true
      tag:
        enabled: true
        githubTag: false
    imageRegistry: continuity-planning-service
    contextPath: "."
    architectures:
      - name: amd64
        enabled: true
        dockerfile: "ops/docker/Dockerfile"
        cacheImageRegistry:
      - name: arm64
        enabled: true
        dockerfile: "ops/docker/Dockerfile"
        cacheImageRegistry:
```

Key fields:

| Field | Meaning |
|-------|---------|
| `name` | logical image name (used in workflow names) |
| `enabled` | image is built only when `true` |
| `imageRegistry` | ECR repo name — must equal the ECR creator `ecr_base_name` |
| `contextPath` | Docker build context (repo root = `"."`) |
| `architectures[]` | per-arch `dockerfile` + optional `cacheImageRegistry`; disable an arch with `enabled: false` |
| `postProcess.cd.enabled` | send the CD trigger after the build |
| `postProcess.tag.enabled` | tag the image in ECR with the branch name |
| `filters.paths` | optional glob filters; only build when matching files change |

Full schema: cicd `docs/metadata-multi-yaml-reference.md`.

### Build triggers

The GitHub sensor builds on **any** of: commit message contains `[build]` or `build:`; branch
is `master`/`main`; ref is a tag. Modifiers: `[skip-build]` skips, `[force-build]` bypasses
path filters.

### 4b. `cd/{service}/application.yaml` + `cd/{service}/values.yaml`

The Argo CD Application points at `charts/cd-sensors` and loads the service `values.yaml`:

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: continuity-planning-service-cd
  namespace: argocd
spec:
  destination:
    namespace: continuity-planning-service
    server: https://kubernetes.default.svc
  project: image-build-push
  source:
    helm:
      releaseName: continuity-planning-service
      valueFiles:
        - ../../cd/continuity-planning-service/values.yaml
    path: charts/cd-sensors
    repoURL: https://github.com/HiredScore/cicd.git
    targetRevision: master
  syncPolicy:
    managedNamespaceMetadata:
      labels:
        use-artifactory: "true"
    automated: { prune: true, selfHeal: true }
    syncOptions: [ApplyOutOfSyncOnly=true, CreateNamespace=true]
```

The `values.yaml` defines the CD sensors. The `deploy` sensor bumps the image tag in gitops;
the `configuration` sensor (with `jitter: true`) tracks the HSConfiguration dependency:

```yaml
sensors:
  gitops:
    - name: deploy
      notify: true
      event:
        repoURL: https://github.com/HiredScore/continuity-planning-service.git
        branches: [master]
      destination:
        repoURL: https://github.com/HiredScore/gitops.git
        branch: master
        yqScript: |-
          yq e -i '(.onechart.containers.continuityPlanningService.image.tag) = "{{workflow.parameters.revision}}"' continuity-planning-service/helm/values.yaml
    - name: configuration
      jitter: true
      event:
        repoURL: https://github.com/HiredScore/HSConfiguration.git
        branches: [master]
      destination:
        repoURL: https://github.com/HiredScore/gitops.git
        branch: master
        yqScript: |-
          yq e -i '(.onechart.initContainers.hsConfiguration.image.tag) = "{{workflow.parameters.revision}}"' continuity-planning-service/helm/values.yaml
```

### Auto-derive, then confirm with the developer

The CD `yqScript` must match the gitops layout from step 5. Derive and confirm:

- **gitops folder** = repo name (e.g. `continuity-planning-service/helm/values.yaml`).
- **onechart container key** = camelCase of the service (e.g. `continuityPlanningService`).
- **branch** = `master` for branch-based deploys.

`repoURL` is **case-sensitive** — use `HiredScore` (capital H, S); the CD sensors filter on it.

### CODEOWNERS

PRs to cicd default to `@HiredScore/hsops` review unless a team owns its `cd/` +
`repository-meta-data/` paths in `.github/CODEOWNERS`. Fill the PR template (Summary, Jira,
Tests, Docs).

## 5. Workday Artifactory — onboard the repo path with Throg

Tier deploys pull images from `docker-images-release` (Workday Artifactory). Images are promoted
`docker-images-dev` -> `docker-images-release` by `devops-sync-tags` / `promote-image3`, and that
promotion only works once the **repo path** (e.g. `hiredscore/{repo}`) has been onboarded **once**
with the **Throg** Slack bot.

**Order matters — do this after the first dev build:**

1. **Trigger the first build first** (merge to `master` or a `[build]` commit) so the image is
   pushed to **dev** artifactory (`docker-dev-artifactory.workday.com` / `docker-images-dev`).
2. Wait — Throg's Slack modal only lists images it has **already discovered**. It takes a **few
   hours** after that first dev push for the image to appear; before then the modal has **nothing
   to select**.
3. Once the image shows up, request Throg onboarding for the repo path in **`#devtools-console`**.
   One-time per repo; existing HiredScore repos are already onboarded.

Symptom if skipped: `promote-tag` / `promote-image3` fails with a Throg-approval error even
though the dev image exists — the fix is the Throg onboarding, not a pipeline change.

> Note: the 101 doc calls this "create exemption for manual promotion approval" but its inline
> guide link is unresolved. The authoritative reference is
> [Artifactory image lifecycle: validate (GHA) and sync-tags](https://confluence.workday.com/pages/viewpage.action?pageId=4427550657)
> (section 4, "Throg bot — one-time onboarding per repo"). Confirm the exact channel/owner with
> platform-cloud if Throg rejects the request.

## Onboarding order (from cicd docs)

1. GitHub repo with a Dockerfile
2. ECR repos (`wft-ecr-repository-creator`)
3. Webhook (`wft-github-webhook-creator`)
4. `metadata-multi.yaml`
5. gitops chart (see `gitops-deployment.md`)
6. `cd/{service}/` (application.yaml + values.yaml)
7. Test by merging to master

## Gotchas

- Missing ECR repos -> build fails. Do step 2 first.
- `metadata-multi.yaml` folder name must equal the repo name, and `imageRegistry` must equal
  the ECR `ecr_base_name`.
- gitops folder + camelCase container key in the `yqScript` must match the real gitops chart,
  or the tag bump silently no-ops.
- Missing `it-observer-hs` read access -> `git-sync` clone fails on every build.
