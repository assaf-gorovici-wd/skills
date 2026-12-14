# GitOps Deployment

Mainline step 6. The deep work belongs to the **`gitops-new-service-onboarding`** skill — this
file is the umbrella view and the coupling rules that the CD step (step 4) depends on.

## Delegate

Run **`gitops-new-service-onboarding`**. It scaffolds a greenfield service in the
[gitops](https://github.com/HiredScore/gitops) repo using **ApplicationSet from day 1**: no
per-cell folders, all cell config resolved at render time via `tpl` from
`cluster-values/<cell>/extensions-values.yaml` and per-tier `<env>-values.yaml`.

Companion Confluence:
[GitOps: Onboarding a New Service (AppSet from day 1)](https://confluence.workday.com/pages/viewpage.action?pageId=4403857179).

> Existing service with per-cell folders? That is a **migration**, not onboarding — use
> `gitops-appset-migration` instead.

## Pick the variant first

The gitops skill asks for one variant before scaffolding: **regular**, **stateless-only**,
**bg** (blue-green), **dovah only**, or **bg + dovah**. Its reference services, the value-layer
shapes, and the latest-chart rule (`onechart` / `extensions`) all live in
`gitops-new-service-onboarding` — not duplicated here.

If the service talks to Workday (the gate), pick a **dovah** variant so the sidecar wiring
(track step W6) lines up.

## Coupling with the CD step (step 4)

The CD `yqScript` in `cd/{service}/values.yaml` edits a specific path in the gitops chart.
These MUST agree, or the image tag bump silently no-ops:

| CD `yqScript` target | gitops chart |
|----------------------|--------------|
| `onechart.containers.<camelCaseService>.image.tag` | the container key in `values.yaml` |
| folder `{repo}/helm/values.yaml` | the gitops folder = repo name |

For BG variants, confirm whether the CD bump targets the primary container, the `-bg`
container, or both — match the actual container keys the gitops skill produced.

## Definition of done

- `argo-application-set.yaml` + `helm/` + per-env values merged to gitops `master`.
- Argo CD shows the Application(s) Synced/Healthy.
- A test merge to the service `master` flows: build -> CD tag bump -> Argo CD redeploy.
