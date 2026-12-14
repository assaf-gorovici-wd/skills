---
name: hs-search-artifactory-docker
description: Search for Docker image tags in Workday Artifactory using JFrog CLI. Use when the user asks to find available image versions, check if a Docker image tag exists in Artifactory, or needs to pick an image version from the registry.
---

# Artifactory Docker Search

Search for Docker image tags in Workday Artifactory via the **JFrog CLI** (`jf rt s`). Useful for picking a version before pinning a deployment, verifying a tag is published, or auditing what's available in a Docker repo.

## When to Use

- The user asks to **find available tags** for a Docker image in Workday Artifactory (e.g. *"what `aws-cli` versions do we have?"*, *"list tags for `envoyproxy/envoy`"*).
- The user wants to **verify a specific tag exists** before pinning it (e.g. *"is `2.15.0` published?"*).
- The user needs to **pick a Docker image version** from the registry — typically as a precursor to bumping or promoting it via [`artifactory-bump-tag`](../artifactory-bump-tag/SKILL.md).

## Prerequisites

- `jf` CLI authenticated (run `jf rt ping` to verify)

## Finding available tags for a Docker image

To list all tagged versions of an image in a Docker Artifactory repo, search for `list.manifest.json` or `manifest.json` files under the image path and extract the `docker.manifest` property:

```bash
jf rt s "<repo>/<image-path>/*/list.manifest.json" --limit=50 2>&1 \
  | grep -A1 '"docker.manifest"'
```

### Example: find aws-cli versions

```bash
jf rt s "docker-images-release/amazon/aws-cli/*/list.manifest.json" --limit=50 2>&1 \
  | grep -A1 '"docker.manifest"'
```

Output:

```
      "docker.manifest": [
        "2.0.52"
--
      "docker.manifest": [
        "2.15.0"
--
      "docker.manifest": [
        "latest"
```

## Common Artifactory Docker repos

| Repo | Purpose |
| --- | --- |
| `docker-images-release` | Production images (proxied from Docker Hub and internal builds) |
| `docker-hub-cache` | Docker Hub pull-through cache |
| `docker-remote-cache` | Remote Docker registry cache |

## Checking if a specific tag exists

```bash
jf rt s "docker-images-release/<image-path>/<tag>/manifest.json" 2>&1
```

If the result array is non-empty, the tag exists.

## Image path conventions

Images referenced in HiredScore ops-workflows and onechart values use the format:

```
docker-images-release.wdpipeline.com/<image-path>:<tag>
```

The Artifactory search path strips the registry hostname:

| Image reference | Search path |
| --- | --- |
| `docker-images-release.wdpipeline.com/amazon/aws-cli:2.0.52` | `docker-images-release/amazon/aws-cli/2.0.52/...` |
| `docker-images-release.wdpipeline.com/hiredscore/ops-workflows/argo-workflow-creator:tag` | `docker-images-release/hiredscore/ops-workflows/argo-workflow-creator/tag/...` |

## Tips

- Use `--limit=N` to cap results for large repos
- Multi-arch images have `list.manifest.json`; single-arch images have `manifest.json` directly under the tag folder — search both if unsure
- The `docker.manifest` property on the manifest file holds the human-readable tag name
- Always check the repo that matches the image's registry hostname (e.g. `docker-images-release` for `docker-images-release.wdpipeline.com`)

## See also

- [`artifactory-bump-tag`](../artifactory-bump-tag/SKILL.md) — once you've identified the desired tag, use that skill to trigger the `devops-artifactory-bump-tag` Argo workflow that bumps/promotes it.
