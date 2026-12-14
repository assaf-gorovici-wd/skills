# Worked example: queue-aid `:master` (HSDEV-49114)

Ticket: [HSDEV-49114](https://jira2.workday.com/browse/HSDEV-49114) — Enforce RBVM: WD-approved base OS images <30 days.

This is the RCA that produced `devops-image-enforce-30d`. Use it as a pattern, not as a second playbook.

## Symptom

image-tag-tracker merged a Dockerfile bump on **queue-aid** master:

- Commit: [`629d316`](https://github.com/HiredScore/queue-aid/commit/629d3162e51d5400350a1cd6b41558cbe149073e) (`629d3162e51d5400350a1cd6b41558cbe149073e`)
- File: `periodic_deduplication.Dockerfile` (listed in cicd metadata; not a generic repo-root `Dockerfile`)
- cicd metadata: `cicd/repository-meta-data/queue-aid/metadata-multi.yaml` (onboarded in [cicd#297](https://github.com/HiredScore/cicd/pull/297) / HSDEV-31725)

RBVM still saw Artifactory `hiredscore/queue-aid:master` dated **2025-06-30**. It looked like “the Dockerfile rebuild did not happen.”

## What actually ran

Groundcover **`prod-us-east-1`**, cluster **`production-cicd`**, namespace **`image-build-push`**, around 2026-08-16 08:17 UTC:

| Workflow | Result |
|----------|--------|
| `github-queue-aid-629d316` | Succeeded (sensor) |
| `build-queue-aid-queue-aid-629d316` | Succeeded |

Kaniko amd64 + arm64, image-index, Artifactory copy, RELEASE of `queue-aid:629d3162e51d5400350a1cd6b41558cbe149073e`.

**`post-process-steps-trigger` did not run.** At the time, `postProcess.enabled` was `false`, so tag-creator never wrote `:master`.

queue-aid has no `cd/queue-aid/`; consumers (queue-deduplication) pin `:master`. CD was correctly off; tagging was incorrectly off.

## Blind alley: `[build]` on a feature branch (before tagging)

[queue-aid#25](https://github.com/HiredScore/queue-aid/pull/25) — `[build]` commit [`0afa40e`](https://github.com/HiredScore/queue-aid/commit/0afa40e85bfada6476744e3952785f5fdc90a1e0) (`0afa40e85bfada6476744e3952785f5fdc90a1e0`) on a feature branch **while `postProcess.enabled` was still false**:

- `github-queue-aid-0afa40e` and `build-queue-aid-queue-aid-0afa40e` succeeded
- RELEASE: `queue-aid:0afa40e85bfada6476744e3952785f5fdc90a1e0`
- `:master` stayed **2025-06-30**

`[build]` only retriggers the branch it lands on. A feature-branch success is not an RBVM `:master` refresh.

## Fix

1. [cicd#746](https://github.com/HiredScore/cicd/pull/746) — enable tagging, keep CD off (merged **2026-08-23 06:59:45Z**):

```yaml
postProcess:
  enabled: true
  cd:
    enabled: false
  tag:
    enabled: true
    githubTag: false
```

2. Merge cicd **first** (done).
3. Merge a **master** queue-aid build so tag-creator runs with the new cicd config:
   - #25 merged to master at **07:00:17Z** (first `:master` move after tagging; skopeo baseline **07:06:51Z**).
   - Tracker PR [queue-aid#24](https://github.com/HiredScore/queue-aid/pull/24) merge SHA `d34d4bf32e44a5632280edef7d1a1087a05c08fd` at **07:35:05Z** — this is the digest RBVM should age from.

## Verification

```bash
skopeo inspect --raw docker://docker-release-artifactory.workday.com/hiredscore/queue-aid:master
skopeo inspect --raw docker://docker-release-artifactory.workday.com/hiredscore/queue-aid:d34d4bf32e44a5632280edef7d1a1087a05c08fd
```

After ~9 minutes (image created **2026-08-23T07:43:47Z**):

| | Pre-wait baseline | After #24 |
|---|-------------------|-----------|
| Created (amd64) | 2026-08-23T07:06:51Z | **2026-08-23T07:43:47Z** |
| Index digest | `sha256:7f79a905…` | **`sha256:a3a86956…`** |
| Merge SHA on this digest | no | **yes — `:master` matches `:d34d4bf32e44a5632280edef7d1a1087a05c08fd`** |

`:master` is an OCI index (linux/arm64 + linux/amd64). RBVM age follows the new created time, not the SHA that landed on 2026-08-16.

## Takeaways

- cicd builds only the Dockerfiles named in `metadata-multi.yaml`.
- SHA RELEASE ≠ published `:master`.
- `postProcess.tag` (defaults false) is what moves the branch tag; CD is unrelated.
- `[build]` on a feature branch cannot satisfy RBVM if the scanner reads `:master`.
- Merge the cicd tagging fix before the source-repo master build; then wait and skopeo-compare digest + created time.
