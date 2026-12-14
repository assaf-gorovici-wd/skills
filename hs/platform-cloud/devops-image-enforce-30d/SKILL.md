---
name: devops-image-enforce-30d
description: "Diagnose why an RBVM 30-day image rebuild did not refresh the published Artifactory branch tag (usually `:master`) even when image-build-push built and RELEASE-promoted the SHA. Covers the SHA vs branch-tag split, `cicd/repository-meta-data/<repo>/metadata-multi.yaml` `postProcess.tag`, Groundcover logs on production-cicd/image-build-push, `[build]` retrigger, and skopeo verification. Use when image-tag-tracker rebuilt a Dockerfile but `:master` is still old, RBVM image age is stale, a `[build]` retrigger did not move the branch tag, or postProcess/metadata-multi.yaml tagging is in question."
---

# DevOps 30-day image enforcement RCA

RBVM (and consumers that pin `hiredscore/<image>:master`) inspect the **Artifactory branch tag**, not the SHA Kaniko just built. A successful image-build-push of commit `abc123` can RELEASE `hiredscore/<image>:abc123` while `:master` stays months old.

Do **not** rewrite Dockerfiles here. Delegate:

| Need | Skill |
|------|--------|
| Rebase/harden the Dockerfile to the WD AL2023 standard | `hs-apply-wd-docker-standard` |
| List/search Artifactory tags | `hs-search-artifactory-docker` |
| New-service `metadata-multi.yaml` / `postProcess` layout | `hs-onboard-new-service` (`references/cicd-onboarding.md`) |
| Groundcover MCP backend (`prod-us-east-1`) | `hs-switch-groundcover-backend` (and the workspace Groundcover MCP backend skill) |

Worked example (queue-aid / HSDEV-49114): [references/queue-aid-hsdev-49114.md](references/queue-aid-hsdev-49114.md).

## Mental model

```mermaid
flowchart TD
  tracker[imageTagTracker Dockerfile bump]
  sensor[GitHub sensor on master or build]
  build[imageBuildPush Kaniko plus SHA promote]
  post{postProcess.enabled and tag.enabled}
  shaTag[Artifactory SHA tag only]
  branchTag[tagCreator writes branch tag e.g. master]
  rbvm[RBVM inspects hiredscore image master]
  tracker --> sensor --> build --> post
  post -->|no| shaTag
  post -->|yes and ref is master| branchTag
  shaTag --> rbvm
  branchTag --> rbvm
```

Kaniko always publishes the **commit SHA** tag. The **branch** tag (`master` / `main` / feature branch name) is extra: `postProcess.enabled` and `postProcess.tag.enabled` must both be true, then tag-creator writes the ref name in ECR and `wft-artifactory-branch-promotion` copies it to Artifactory RELEASE. Defaults for both switches are **false**. `postProcess.cd.enabled` is a separate GitOps webhook; leave it false when there is no `cd/<repo>/`.

On-disk field names in `cicd/repository-meta-data/<repo>/metadata-multi.yaml`:

```yaml
buildImages:
  - name: <image>
    enabled: true
    postProcess:
      enabled: true          # master switch; false skips all post-process
      cd:
        enabled: false       # keep false unless cd/<repo>/ exists
      tag:
        enabled: true        # required for :master / :main / branch tags
        githubTag: false
    imageRegistry: <image>
    contextPath: "."
    architectures:
      - name: amd64
        enabled: true
        dockerfile: "path/relative/to/contextPath"
```

Some cicd docs still say `buildImages` / `dockerfile`; trust the YAML on disk. Schema: cicd `docs/metadata-multi-yaml-reference.md` (tagging behavior).

## Playbook

Copy and track:

```
RCA:
- [ ] 1. metadata-multi.yaml lists the Dockerfile that changed
- [ ] 2. SHA RELEASE vs branch tag (split the outcome)
- [ ] 3. postProcess.enabled and postProcess.tag.enabled
- [ ] 4. Groundcover: production-cicd / image-build-push
- [ ] 5. [build] only retriggers that branch
- [ ] 6. cicd tag fix merged BEFORE a master source-repo build
- [ ] 7. skopeo :master vs :full-sha
```

### 1. cicd does not scan Dockerfiles

Source of truth is `cicd/repository-meta-data/<repo>/metadata-multi.yaml` (`buildImages[].architectures[].dockerfile`), not a repo-root `Dockerfile`. image-build-push builds **only** those paths.

If image-tag-tracker bumped a file that is not listed, no image rebuild happens. If several `buildImages` exist, confirm which `name` / `imageRegistry` RBVM is aging.

### 2. Split SHA build from branch tag

A green workflow is not RBVM-complete.

| Outcome | Meaning |
|---------|---------|
| Kaniko amd64+arm64, image-index, Artifactory copy, RELEASE of `<image>:<full-sha>` | SHA path worked |
| No `post-process-steps-trigger` / tag-creator | Branch tag did not move |
| Feature-branch tag exists (`:HSDEV-…`) | Tagging works, but RBVM still looks at `:master` |

Inspect both tags (this skill uses skopeo for created time + digest; use `hs-search-artifactory-docker` if you only need to list tags):

```bash
skopeo inspect --raw docker://docker-release-artifactory.workday.com/hiredscore/<image>:master
skopeo inspect --raw docker://docker-release-artifactory.workday.com/hiredscore/<image>:<full-sha>
```

### 3. Read `postProcess`

| `postProcess.enabled` | `tag.enabled` | After a **master** build |
|-----------------------|---------------|--------------------------|
| `false` (default) | anything | SHA only; no `post-process-steps-trigger` |
| `true` | `false` (default) | SHA only |
| `true` | `true` | tag-creator adds the branch name (`master`/`main`) in ECR, then Artifactory RELEASE |

Keep `postProcess.cd.enabled: false` unless `cd/<repo>/` exists. Do not enable CD just to move a tag.

`tag.githubTag: true` only adds tags for Git **tag** refs (`v123`), not for `master`.

Optional path `filters.paths`: a Dockerfile bump that does not match the globs will not build. `[force-build]` / `[force build]` bypasses path filters; `[build]` does not.

### 4. Groundcover logs

Follow `hs-switch-groundcover-backend` / the workspace Groundcover skill. Target backend **`prod-us-east-1`**. Never hand-edit `~/.cursor/mcp.json` or `~/.claude.json`. Release the backend lock when done.

Then query:

| Field | Value |
|-------|--------|
| Backend | `prod-us-east-1` |
| Cluster | `production-cicd` |
| Namespace | `image-build-push` |
| Workflows | `github-<repo>-<sha>`, `build-<repo>-<image>-<sha>` (short SHA in the name) |

Confirm: Kaniko amd64 **and** arm64 (if both arches enabled), image-index, Artifactory copy, RELEASE of the SHA, and whether **`post-process-steps-trigger`** ran. SHA RELEASE without that step is the usual `:master` miss.

### 5. `[build]` retrigger

An empty commit whose message contains `[build]` (or `build:`) retriggers the GitHub sensor on **that branch**. tag-creator names the extra tag after the **git ref that was built**.

- `[build]` on a **feature branch** RELEASE-promotes that SHA and may write `:<branch>`. It does **not** write `:master` until that commit is on `master`/`main` **and** step 3 is already true in **cicd master**.
- `[build]` on **master** / **main** writes `:master` only if step 3 is already true in cicd master (image-build-push reads cicd at workflow time).
- `[skip-build]` skips.

### 6. Durable fix

1. cicd PR: set `postProcess.enabled: true` and `postProcess.tag.enabled: true`. Leave `postProcess.cd.enabled: false` if there is no `cd/<repo>/`.
2. **Merge cicd first.**
3. Merge a **master** (or `main`) commit in the source repo so tag-creator runs against the branch RBVM inspects. The image-tag-tracker Dockerfile PR is enough once tagging is on; a `[build]` on master also works.
4. Wait ~10–30 minutes after the merge (Kaniko + index + Artifactory copy + branch promotion). Then verify (step 7).

### 7. Verify with skopeo

Compare `:master` to `:<full-sha>` of the merge commit:

- OCI index (linux/amd64 + linux/arm64 when dual-arch).
- Index digest changed vs the pre-merge inspect.
- Manifest created time moved (RBVM age).
- `:master` and `:<full-sha>` share the same index digest.

If SHA RELEASE is new but `:master` digest/created time are unchanged after 30 minutes, tagging still did not run — re-check cicd master `postProcess` and whether `post-process-steps-trigger` appears on the **master** `build-*` workflow.

## Do not

- Enable `postProcess.cd` only to move a tag.
- Treat a SHA RELEASE as RBVM-compliant when consumers pin `:master`.
- Hand-edit Groundcover MCP config.
- Assume a feature-branch `[build]` updates `:master`.
- Assume cicd discovers Dockerfiles by scanning the source repo.
- Open a mass rebuild of unrelated images from this skill (that is ticket work, not this RCA).
