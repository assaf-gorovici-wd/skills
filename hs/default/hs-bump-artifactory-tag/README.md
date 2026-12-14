# artifactory-bump-tag

Publish a Docker image into HiredScore's release Artifactory in one slash command. Give the agent any `image:tag` and it hands back the pull URLs you can drop into a Helm chart, Dockerfile, or onechart `values.yaml`.

For the full agent specification (every input, edge case, and guardrail), see [`SKILL.md`](SKILL.md).

---

## When to use

- You want to publish a third-party Docker image (e.g. `victoriametrics/victoria-metrics:v1.109.1`, `envoyproxy/envoy:v1.30.0`) so HiredScore services can pull it.
- You want to promote a tag that's already in `docker-public-artifactory.workday.com` (or any other recognized public mirror) into the release registry.
- You're copy-pasting an image reference from a Helm chart, Dockerfile, or onechart `values.yaml` and want it bumped now.

Other cells or other Argo workflows: use [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) directly.

---

## Prerequisites

| Requirement | Notes |
|---|---|
| Workday email (`@workday.com`) | Used for Slack DMs about the run. Defaulted from `git config user.email` (if it ends in `@workday.com`) or `$(id -un)@workday.com`. You can override by appending `use <email>@workday.com` to your invocation, or by replying with a different `@workday.com` address on the confirmation prompt. |
| Capybara MCP connected | The agent will print one-time setup steps if it isn't. |
| `jf` CLI authenticated | The agent uses it to confirm the image landed in Artifactory. Verify with `jf rt ping`. See the sibling [`artifactory-docker-search`](../artifactory-docker-search/SKILL.md) skill. |

---

## Invocation

Invoke from the Cursor chat with the slash command and an `<image>:<tag>` reference (with or without an Artifactory hostname prefix):

```text
/artifactory-bump-tag victoriametrics/victoria-metrics:v1.109.1
```

The agent prints a terse three-line confirmation block (image, tag, email — email defaulted from your shell), waits for `y`, dispatches the bump, and prints the pull references once the image is available in the release registry.

---

## Worked example

> **You** — `/artifactory-bump-tag victoriametrics/victoria-metrics:v1.109.1`

> **Agent** —
>
> ```
> Image:  victoriametrics/victoria-metrics
> Tag:    v1.109.1
> Email:  valeriy.soloviov@workday.com (from shell; reply with your @workday.com email to change)
> ```
>
> Proceed? (y/n)

> **You** — `y`

> **Agent** — Dispatched via Capybara. Waiting for the image to land in the release registry…
>
> Done. `victoriametrics/victoria-metrics:v1.109.1` is now in the release registry.

---

## Output you get

Use the reference that matches where the image will be pulled from:

```text
# Laptop / local dev (outside WD prod network)
docker pull docker-release-artifactory.workday.com/victoriametrics/victoria-metrics:v1.109.1

# In-cluster (Helm / onechart / K8s manifests / prod CI)
docker-images-release.wdpipeline.com/victoriametrics/victoria-metrics:v1.109.1
```

```yaml
# onechart values
image:
  repository: docker-images-release.wdpipeline.com/victoriametrics/victoria-metrics
  tag: v1.109.1
```

`docker-images-release.wdpipeline.com` only resolves from inside the Workday production network — always use `docker-release-artifactory.workday.com` for laptop pulls.

---

## Related

- [`SKILL.md`](SKILL.md) — full reference for every input the skill accepts.
- [`hs-trigger-cell-events`](../hs-trigger-cell-events/SKILL.md) — for bumps targeting other cells or running other Argo workflows.
- [`artifactory-docker-search`](../artifactory-docker-search/SKILL.md) — find available tags before bumping.
