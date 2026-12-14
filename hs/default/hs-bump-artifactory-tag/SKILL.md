---
name: hs-bump-artifactory-tag
description: >-
  Bump or promote an image tag in Workday Artifactory. Use when the user asks to bump an artifactory
  docker image tag, promote an image tag, or run devops-artifactory-bump-tag.
---

# Artifactory Bump Tag

Trigger the **`devops-artifactory-bump-tag`** Argo workflow to bump (or promote) an image tag in Workday Artifactory. This skill is a thin wrapper around [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) — it normalizes the image reference, validates inputs, and dispatches the workflow on the legacy `production / us-east-1 / 0000` routing.

**Prerequisite skill:** Read [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) for MCP setup, server routing, Slack requirements, and general execution flow. This skill covers only the workflow-specific details.

---

## When to Use

- The user asks to "bump an artifactory tag", "promote an image tag", or "run `devops-artifactory-bump-tag`".
- The user provides an `<image>:<tag>` (with or without the Artifactory registry hostname) and wants it bumped on the legacy production cell.

---

## Prerequisites — collect from the user

| Input | Required | Notes |
|-------|----------|-------|
| `<image>:<tag>` | Yes | E.g. `docker-dev-artifactory.workday.com/envoyproxy/envoy:v1.30.0` or `envoyproxy/envoy:v1.30.0`. |
| User email | No — defaulted from shell | Default lookup: `git config user.email` (if it ends in `@workday.com`), otherwise `$(id -un)@workday.com`. Used for Slack DM and as the workflow `slack-channel`. User can override by appending `use <email>@workday.com` to their invocation, or by replying with a different `@workday.com` address on the confirmation prompt. |

If `<image>:<tag>` is missing or malformed, ask for it before proceeding. Reject any **user-supplied or overridden** email that does not end with `@workday.com`; the shell-defaulted value is trusted as long as it has the `@workday.com` suffix.

---

## Step 1 — Normalize the image name

Strip the Artifactory registry hostname if present:

1. Split `<image>:<tag>` on the **last** `:` to separate `<image>` and `<tag>`.
2. If `<image>` contains a `/` **and** the first path segment contains a `.` (i.e. it is a registry hostname), drop that first segment.
3. Anything left is the normalized `image_name`.

| Input | Normalized `image_name` | `tag` |
|-------|------------------------|-------|
| `docker-dev-artifactory.workday.com/envoyproxy/envoy:v1.30.0` | `envoyproxy/envoy` | `v1.30.0` |
| `docker-public-artifactory.workday.com/library/python:3.12-slim` | `library/python` | `3.12-slim` |
| `envoyproxy/envoy:v1.30.0` | `envoyproxy/envoy` | `v1.30.0` |
| `python:3.12-slim` | `python` | `3.12-slim` |

Proceed straight to **Step 1.5** to confirm with the user. Do **not** add any prose between Step 1 and the confirmation block — no commentary about which registry was detected, what was stripped, or what normalization did.

### Recognized registry prefixes

Workday Artifactory mirrors the following public registries. If the registry hostname in `<image>` matches one of these, the strip is safe and the resulting `image_name` will resolve in Artifactory. If it does not match, **stop and ask the user to confirm** the image is already published in Artifactory before continuing.

| Registry prefix | Notes |
|---|---|
| `docker-dev-artifactory.workday.com` | HiredScore-internal images (kept as-is, just strip the hostname) |
| `docker-release-artifactory.workday.com` | Release-promoted images (laptop-facing view of `docker-images-release`; strip the hostname) |
| `docker-public-artifactory.workday.com` | Workday public mirror (strip the hostname) |
| `docker-images-release.wdpipeline.com` | In-cluster view of `docker-images-release` — users may paste this back when re-bumping or copy-pasting from onechart values (strip the hostname) |
| `registry-1.docker.io` | Docker Hub (e.g. `library/nginx`, `prom/statsd-exporter`) |
| `registry.gradle.com` | strip prefix, keep path |
| `wiziopublic.azurecr.io` | strip prefix, keep path |
| `*.dkr.ecr.*.amazonaws.com` | if path starts with `base/` -> use `docker-dev-artifactory.workday.com/hiredscore/base/<image>`; otherwise strip prefix |
| `registry.mergify.com` | strip prefix, keep path |
| `specs-docker.packages.broadcom.com` | strip prefix, keep path |
| `quay.io` | strip prefix, keep path |
| `gcr.io` | strip prefix, keep path |
| `docker.elastic.co` | strip prefix, keep path |
| `ghcr.io` | strip prefix, keep path |
| `releases-docker.jfrog.io` | strip prefix, keep path |
| `public.ecr.aws` | strip prefix, keep path |
| `registry.redhat.io` | strip prefix, keep path |
| `gke.gcr.io` | strip prefix, keep path |
| `cr.fluentbit.io` | strip prefix, keep path |
| `registry.twistlock.com` | strip prefix, keep path |
| `us.gcr.io` | strip prefix, keep path |
| `mcr.microsoft.com` | strip prefix, keep path |
| `registry.k8s.io` | strip prefix, keep path |
| `docker.bintray.io` | strip prefix, keep path |
| `nvcr.io` | strip prefix, keep path |
| `us-central1-docker.pkg.dev` | strip prefix, keep path |
| `us-docker.pkg.dev` | strip prefix, keep path |
| `cp.icr.io` | strip prefix, keep path |

Artifactory also exposes these as virtual/remote repositories (use as-is if explicitly required):

- `docker-3rdparty-local`
- `docker-gitlab-local`
- `docker-ecr.amazonaws.com-local`
- `docker-cp.icr.io-local`

> **ECR special case:** for `*.dkr.ecr.*.amazonaws.com/base/<image>`, the bump-tag workflow expects `image_name=hiredscore/base/<image>` (not just `base/<image>`). The corrected path appears in the Step 1.5 confirmation block (no extra prose needed).

---

## Step 1.5 — Confirm with the user (terse format)

The target user is a customer-success engineer or junior developer who just wants the bump to happen. **Be terse.** No explanations of registry mirrors, hostname detection, or what normalization did.

### Email lookup (default)

If the user did not supply an email in their invocation, look one up once per session in a single shell call:

```bash
GIT_EMAIL=$(git config user.email 2>/dev/null || true)
case "$GIT_EMAIL" in
  *@workday.com) echo "$GIT_EMAIL" ;;
  *)             echo "$(id -un)@workday.com" ;;
esac
```

- If `git config user.email` already returns a `@workday.com` address, use it as-is.
- Otherwise fall back to `$(id -un)@workday.com`.
- The shell-defaulted value is **trusted** — do not prompt to re-enter it. The user can override on the confirmation prompt by replying with a different `@workday.com` address instead of `y`.

### Confirmation block (exact format)

Print **only** these four lines, fenced in a code block, then a blank line and a single one-line question. Nothing else:

```
Image:  <normalized image_name>
Tag:    <tag>
Email:  <email><suffix>
```

`Proceed? (y/n)`

- `<suffix>` is empty when the user supplied the email themselves (in the invocation or on a previous prompt reply).
- `<suffix>` is exactly ` (from shell; reply with your @workday.com email to change)` when the email was defaulted by the lookup above.

### Banned phrases

Do **not** wrap, precede, or follow the confirmation block with any of the following styles of prose. The block must stand alone:

- "The image has no registry hostname prefix..."
- "it resolves from Docker Hub..."
- "which is a recognized mirror in Workday Artifactory..."
- "I detected / stripped / normalized..."
- "the normalized name is..."
- Any sentence describing what Step 1 just did, what registry was recognized, or what was kept/stripped.

### Accepting the response

- `y` / `yes` / `Y` / a thumbs-up reaction → proceed to Step 2.
- A new `@workday.com` email (with or without surrounding text) → replace the email, re-print the confirmation block once, wait for `y` again.
- `n` / `no` / anything else → stop. Do not retry, do not dispatch.

---

## Step 2 — Verify the Capybara MCP is connected

The workflow runs on the **prod** Capybara tier (`environment=production`), so the **`capybara`** (or `user-capybara`) MCP server must be loaded.

If the MCP is **not** available (no `cell_event_router_trigger_event` tool listed, or the call fails with an auth/connection error), show the user this exact block and **stop until they confirm** it is connected:

````markdown
## How to connect the Capybara MCP

1. **Log in to Capybara** at https://capybara.us-east-1.production.cplane.omcomcom.com/
2. **Open Settings** (top navigation in the Capybara UI).
3. **Click "Generate agent token"** — this produces an MCP configuration block tied to your user.
4. **Copy the resulting MCP configuration into Cursor** — paste it into your `~/.cursor/mcp.json` (or merge it via your `~/.mcpzshrc` setup if you use the shared MCP flow).
5. **Restart Cursor** and verify the `capybara` server appears under **Cursor Settings → Tools & MCP** with tools loaded.
````

For full token rotation / multi-tier setup details, see [`capybara-cell-event-router`](../hs-trigger-cell-events/SKILL.md#mcp-setup).

---

## Step 3 — Trigger the workflow via `hs-trigger-cell-events`

Call the [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) skill with these **fixed** parameters:

### Routing (legacy / production-cicd)

| Field | Value |
|-------|-------|
| `environment` | `production` |
| `region` | `us-east-1` |
| `cell` | `0000` (auto-rewrites to `legacy` per capybara routing rules) |

### Workflow

| Field | Value |
|-------|-------|
| `event_type` | `argo_workflow` |
| `namespace` | `wf-devops-artifactory-bump-tag` |
| `name` | `devops-artifactory-bump-tag` |

### Workflow parameters

| Parameter | Value |
|-----------|-------|
| `image_name` | `<normalized image>` (from Step 1) |
| `tag` | `<tag>` (from Step 1) |
| `slack-channel` | `<user email>` |
| `argo-ui-url` | `https://argoworkflows-prod.omcomcom.com` |

### MCP-level notification

| Field | Value |
|-------|-------|
| `slack_user_email` | `<user email>` |

### Concrete trigger example

```json
{
  "event_type": "argo_workflow",
  "name": "devops-artifactory-bump-tag",
  "namespace": "wf-devops-artifactory-bump-tag",
  "environment": "production",
  "region": "us-east-1",
  "cell": "0000",
  "parameters": {
    "image_name": "envoyproxy/envoy",
    "tag": "v1.30.0",
    "slack-channel": "user@workday.com",
    "argo-ui-url": "https://argoworkflows-prod.omcomcom.com"
  },
  "slack_user_email": "user@workday.com"
}
```

> Note: `slack-channel` (workflow parameter, used by the workflow itself for in-job notifications) and `slack_user_email` (MCP-level notification, used by the Cell Event Router to DM the user about event acceptance) are intentionally both set to the user's email. Do not omit either.

---

## Step 4 — Acknowledge event acceptance

After `cell_event_router_trigger_event` returns:

1. Tell the user the event was **accepted** by Capybara (not "succeeded" — see [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) guardrails).
2. Surface the **trace ID** from the response and the live Argo UI link: `https://argoworkflows-prod.omcomcom.com` (filter namespace `wf-devops-artifactory-bump-tag`).
3. Mention they will receive a Slack DM at `<user email>` from both Capybara (event accepted) and the workflow itself (status updates).

**Do not stop here.** Proceed to Step 5 to wait for the bump to actually land in Artifactory.

---

## Step 5 — Wait for the bump to land in `docker-images-release`

The workflow takes **~4 minutes on average** to copy the source image into `docker-images-release`. Poll Artifactory with the **JFrog CLI** (`jf`) until the tag appears, then stop.

### Prerequisites

- `jf` CLI installed and authenticated. Verify:

```bash
jf rt ping
```

If `jf` is not configured, tell the user to set it up (and pause). See the local [`artifactory-docker-search`](../artifactory-docker-search/SKILL.md) skill if available on their machine.

### Poll loop (every 30s, up to 10 min)

Run this in a single shell call (do not spam multiple `jf rt s` calls in parallel):

```bash
IMAGE="<normalized image_name>"
TAG="<tag>"
DEADLINE=$(( $(date +%s) + 600 ))   # 10 minutes
while [ "$(date +%s)" -lt "$DEADLINE" ]; do
  HIT=$(jf rt s "docker-images-release/${IMAGE}/${TAG}/manifest.json" 2>/dev/null | grep -c '"path"' || true)
  HIT_LIST=$(jf rt s "docker-images-release/${IMAGE}/${TAG}/list.manifest.json" 2>/dev/null | grep -c '"path"' || true)
  if [ "${HIT:-0}" -gt 0 ] || [ "${HIT_LIST:-0}" -gt 0 ]; then
    echo "FOUND: ${IMAGE}:${TAG} is in docker-images-release"
    break
  fi
  echo "Not yet, sleeping 30s..."
  sleep 30
done
```

Both `manifest.json` (single-arch) and `list.manifest.json` (multi-arch) are checked — bump-tag may produce either.

### If found (success path)

Confirm to the user the bump completed successfully and continue to Step 6.

### If timeout (10 min, still missing)

Stop and report:

- The Argo run may still be running, queued, or failed.
- Direct the user to the Argo UI (filter by namespace `wf-devops-artifactory-bump-tag`, find the run with their `image_name`/`tag` parameters) and the Slack DM for failure context.
- **Do not** retry the trigger automatically — re-running can stomp a slow-but-successful run. Ask the user before re-dispatch.

---

## Step 6 — Output the consumer-ready reference

Once Step 5 confirms the tag is in `docker-images-release`, give the user the canonical pull references. The bumped image lives in the single `docker-images-release` Artifactory repo, but that repo is exposed under **two different hostnames** depending on where the consumer runs:

| Consumer | Hostname | Use for |
|---|---|---|
| Laptop / local dev (outside WD prod network) | `docker-release-artifactory.workday.com/<image>:<tag>` | `docker pull`, local Dockerfile builds |
| In-cluster (K8s nodes, prod CI, Argo workflows) | `docker-images-release.wdpipeline.com/<image>:<tag>` | Helm values, onechart, K8s manifests, in-cluster Dockerfile FROM |

> `docker-images-release.wdpipeline.com` only resolves from inside the Workday production network. On a laptop it will fail — always use `docker-release-artifactory.workday.com` for local pulls.

### Laptop login (one-time)

Laptop pulls require a `docker login` with the **encrypted** Artifactory password (not your AD password):

```bash
docker login docker-release-artifactory.workday.com
# Username: <your-wd-username>
# Password: <encrypted password from https://artifactory.workday.com → Edit Profile → Unlock>
```

Full encrypted-password setup steps live in [`dovah-sidecar`](../../platform-cloud/dovah-sidecar/SKILL.md#docker-image--login) — do not duplicate them here.

### Example output to the user

```
Bumped successfully. You can now use:

Laptop / local dev:
  docker pull docker-release-artifactory.workday.com/envoyproxy/envoy:v1.30.0
  # Dockerfile (local build):
  FROM docker-release-artifactory.workday.com/envoyproxy/envoy:v1.30.0

In-cluster (Helm / onechart / K8s manifests):
  image.repository=docker-images-release.wdpipeline.com/envoyproxy/envoy
  image.tag=v1.30.0
  # Dockerfile (built in-cluster / prod CI):
  FROM docker-images-release.wdpipeline.com/envoyproxy/envoy:v1.30.0
```

For the ECR `base/` special case (Step 1), the references become:

- Laptop: `docker-release-artifactory.workday.com/hiredscore/base/<image>:<tag>`
- In-cluster: `docker-images-release.wdpipeline.com/hiredscore/base/<image>:<tag>`

---

## Guardrails

- **Always** print the Step 1.5 confirmation block (Image / Tag / Email) and require `y`/`yes` (or a replacement `@workday.com` email) before dispatch. No prose around the block — no Docker Hub explanations, no "I detected" / "the normalized name is" commentary.
- **Never** accept a user-supplied or overridden email that does not end with `@workday.com` — ask for correction. The shell-defaulted email (from `git config user.email` or `$(id -un)@workday.com`) is trusted as long as it has the `@workday.com` suffix.
- **Never** change `environment`, `region`, `cell`, `namespace`, or `name` from the values above. This skill is intentionally locked to the legacy production routing for `devops-artifactory-bump-tag`. If the user asks for a different cell/env, stop and tell them this skill does not support that — they should use [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) directly.
- **Never** claim the bump succeeded based solely on the trigger response — only a positive `jf rt s` hit in `docker-images-release` (Step 5) or a Slack success message confirms completion.
- **Never** auto-retry the trigger after a poll timeout — ask the user first; the workflow may simply be slow.

---

## Related Skills

- [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) — underlying MCP, routing, and Slack rules

---

## References

- **Argo UI (prod):** https://argoworkflows-prod.omcomcom.com
- **Capybara UI (prod):** https://capybara.us-east-1.production.cplane.omcomcom.com
- **Workflow namespace:** `wf-devops-artifactory-bump-tag`
- **WorkflowTemplate name:** `devops-artifactory-bump-tag`
- **Destination registry:** Artifactory repo `docker-images-release`, exposed via two hostnames:
  - `docker-release-artifactory.workday.com/<image>:<tag>` — laptop / local dev (outside WD prod network)
  - `docker-images-release.wdpipeline.com/<image>:<tag>` — in-cluster / prod CI / Helm / onechart
- **JFrog CLI verify:** `jf rt s "docker-images-release/<image_name>/<tag>/manifest.json"`
