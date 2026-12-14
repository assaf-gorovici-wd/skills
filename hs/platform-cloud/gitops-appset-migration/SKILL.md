---
name: gitops-appset-migration
scope: platform-cloud
description: >-
  Migrate a gitops service from per-cell argo-application.yaml files to a single
  argo-application-set.yaml using a safe 3-PR zero-downtime approach. Use when
  migrating a service to ApplicationSet, creating an AppSet for a service,
  consolidating per-cell ArgoCD Applications, or the user mentions AppSet
  migration, ApplicationSet migration, or cell-to-appset conversion.
---

# GitOps ApplicationSet Migration

Migrate onechart-based services from per-cell `argo-application.yaml` to a single
`argo-application-set.yaml`, one cell at a time, using 3 sequential PRs.

## Prerequisites

- **Chart versions**: `onechart >= 0.6.9`, `extensions >= 0.5.1` (required for `tpl` support)
- **Tools**: `helm`, `kubectl`, `argocd` CLI, `python3 + pyyaml`
- **Validation scripts**:
  - `scripts/compare-helm-changes.sh` (gitops repo) -- diff legacy per-env renders
  - [`appset-diff.py`](https://github.com/HiredScore/scripts/blob/master/victor.swed/argocd/appset-diff.py) -- diff AppSet-rendered manifests vs live; requires `argocd login`

## Legacy Environments -- DO NOT TOUCH

These directories are legacy shared-cluster deployments and must never be modified or deleted
during an AppSet migration:

- `<service>/preprod/`
- `<service>/production/`
- `<service>/production-de/`
- `<service>/production-qa/`
- plus their `-bg` variants if the service is multi-variant
  (`<service>/preprod-bg/`, `production-bg/`, `production-de-bg/`)

They use their own `argo-application.yaml` and override base values via Helm merge.
Base `tpl` changes are safe because explicit overrides in these files always win.

---

## Value Layering Strategy

```
┌─────────────────────────────────────────────────────┐
│ cluster-values/<cell>/extensions-values.yaml        │  Global vars (cell, env, AWS)
├─────────────────────────────────────────────────────┤
│ <service>/helm/values.yaml                          │  Base: all-env config + tpl
├─────────────────────────────────────────────────────┤
│ <service>/<env>-values.yaml                         │  Env tier: scaling, secrets, flags
├─────────────────────────────────────────────────────┤
│ <service>/<cell>/values.yaml                        │  Cell: image.tag + cell-unique (kept only if needed)
└─────────────────────────────────────────────────────┘
```

### Where does each value go?

| Condition | Target file |
|-----------|-------------|
| Same across ALL environments | `helm/values.yaml` with `tpl` |
| Same within env tier, differs between tiers | `<env>-values.yaml` (e.g. `preprod-values.yaml`) |
| Per-cell `image.tag` (incl. null `{}` placeholder) or cell-unique (Redis URL, SSL cert ARN, LB name, per-cell scaling) | `<cell>/values.yaml` (kept) |
| None of the above for a cell | delete that `<cell>/values.yaml` |

### Per-cell `values.yaml` — keep ONLY if it carries cell-unique data

The per-cell file is **not** mandatory. Decide per service (look at every cell in the tier):

**KEEP `<cell>/values.yaml`** when it contains either:

- **An `image.tag` reference — CRITICAL.** The CI/Jenkins image-bump writes the deployed image
  **per cell** here (`onechart.containers.<c>.image.tag: <sha>`), and some services
  intentionally ship it as a **null/empty placeholder** (`image: {}` / `image: { tag: null }`)
  awaiting the first bump. If an `image`/`image.tag` key is present, **keep it exactly as-is** —
  never delete it, never relocate it to `<env>-values.yaml` or `helm/values.yaml`. Removing it
  breaks the deploy pipeline. See `admin-center/production-0001/values.yaml`,
  `teams-template/preprod-0003/values.yaml`. **OR**
- **A genuinely cell-unique value with no `cluster-values` source** that is not tier-identical
  and not `tpl`-derivable — per-cell Redis URLs, ACM/SSL cert ARNs, load-balancer
  names/annotations, per-cell autoscaling. See
  `configuration-api-factory/{preprod,production}-0001/values.yaml`.

**REMOVE (clean up) `<cell>/values.yaml`** when it has **none** of the above — i.e. every value
is already provided by `cluster-values/<cell>/extensions-values.yaml`, is identical across the
tier (→ move to `<env>-values.yaml`), or is `tpl`-derivable from globals (e.g.
`CLUSTER_NAME: '{{ .Values.global.hiredscore.environment }}-{{ .Values.global.hiredscore.cell }}'`).
`user-management-worker` is exactly this case — no `image.tag`, nothing cell-unique — so all its
per-cell files were removed.

**AppSet wiring follows the decision:**

- If per-cell files are kept, reference `../{{ .name }}/values.yaml` as the **last**
  (highest-precedence) `valueFiles` entry. If presence is **mixed** across cells, also set
  `ignoreMissingValueFiles: true` on the Helm source.
- If every per-cell file is removed, **omit** the per-cell `valueFiles` entry entirely.

Always trim first: push tier-identical values up to `<env>-values.yaml` and `tpl`-derivable
values to `helm/values.yaml`, then keep the per-cell file only for the genuinely-unique
remainder (or the `image.tag`).

### Using tpl expressions

With `onechart >= 0.6.9` / `extensions >= 0.5.1`, values are processed through `tpl`.
Use Go template expressions for cell/env-specific values:

```yaml
# Ingress host
host: 'my-service-{{ .Values.global.hiredscore.cell }}.{{ .Values.global.hiredscore.environment }}.omcomcom.com'

# Secret paths
key: 'default/{{ .Values.global.hiredscore.environment }}/0000/my_service/secret_name'
```

These resolve at render time using values from `cluster-values/<cell>/extensions-values.yaml`.

---

## Secret Migration Rules

| Scenario | Action |
|----------|--------|
| Secret paths follow `default/<env>/...` pattern | Move to base `helm/values.yaml` with `tpl` |
| Secret is env-specific (different structure per tier) | Put in `<env>-values.yaml` |
| Secret is unused (e.g. old Percona mongo after Atlas migration) | Remove it and its `secretRef` from `envFrom` |
| PS secret can be converted to SM | Convert in `<env>-values.yaml` |

Legacy envs (`preprod/`, `production/`) override `secretManager.secrets` entirely via Helm merge,
so adding secrets to base values is safe -- legacy overrides win.

---

## ApplicationSet Template

Create `<service>/argo-application-set.yaml`. Use a single generator with `matchExpressions`
to match multiple environment tiers. Start with one tier, expand by adding values to the list.

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: <SERVICE>
  namespace: argocd
spec:
  goTemplate: true
  goTemplateOptions: ["missingkey=error"]
  generators:
    - clusters:
        selector:
          matchLabels:
            role: dplane
          matchExpressions:
            - key: environment
              operator: In
              values:
                - preprod            # start with one tier
                # - production       # add after preprod is stable
            - key: cellArgocdEnabled
              operator: NotIn
              values:
                - "true"
  template:
    metadata:
      name: '<SERVICE>-{{.name}}'
      namespace: argocd
      annotations:
        argocd.argoproj.io/manifest-generate-paths: '.;../{{.name}}/'
    spec:
      project: '{{.name}}'
      source:
        repoURL: https://github.com/HiredScore/gitops.git
        path: <SERVICE>/helm
        targetRevision: master
        helm:
          releaseName: <RELEASE_NAME>
          valueFiles:
            - ../../cluster-values/{{.name}}/extensions-values.yaml
            - ../{{ .metadata.labels.environment }}-values.yaml
            # Include the next line ONLY if per-cell values.yaml are kept (image.tag /
            # cell-unique values). Omit it if all per-cell files were removed.
            # Add `ignoreMissingValueFiles: true` (below) if presence is mixed across cells.
            - ../{{.name}}/values.yaml
          # ignoreMissingValueFiles: true   # only if some cells keep and some drop values.yaml
      destination:
        server: '{{.server}}'
        namespace: <NAMESPACE>
      revisionHistoryLimit: 0
      syncPolicy:
        automated:
          prune: true
          selfHeal: true
        syncOptions:
          - ApplyOutOfSyncOnly=true
```

Replace `<SERVICE>`, `<NAMESPACE>`, `<RELEASE_NAME>` with actual values.
Check the existing `argo-application.yaml` for `releaseName` and `destination.namespace`.

Key notes:
- `cellArgocdEnabled: NotIn: ["true"]` excludes clusters managed by per-cell ArgoCD
- `{{ .metadata.labels.environment }}-values.yaml` dynamically selects `preprod-values.yaml` or `production-values.yaml`
- `../{{.name}}/values.yaml` is the per-cell override layer — reference it **only if** per-cell files are kept (see "Per-cell `values.yaml` — keep ONLY if it carries cell-unique data")

Reference implementations: `internal-tools/argo-application-set.yaml`,
`hsbackoffice/argo-application-set.yaml`,
`recommendations-events/argo-application-set.yaml`.

---

## Multi-Variant Services (background / `bg`, or any 2nd deployment per cluster)

Some services deploy **two Applications per cluster** — e.g. a regular variant in
namespace `<service>` and a "background" (`bg`) variant in namespace `<service>-bg`
(separate broker/queues, often `cronjob.enabled: true`). The bg variant is **not**
blue-green; it is a parallel deployment for background tasks.

Detect this when a service has both `<cell>/` and `<cell>-bg/` (or similar) cell dirs,
each with its own `argo-application.yaml` pointing at the **same** `destination.name`
(same cluster) but a different `namespace`.

Use **two unioned `clusters` generators** distinguished by a `values.bg_suffix`
(pattern proven in `smith/argo-application-set.yaml` and `grading/argo-application-set.yaml`):

```yaml
  generators:
    - clusters:                       # regular variant
        selector:
          matchLabels: { role: dplane }
          matchExpressions:
            - { key: environment, operator: In, values: [preprod, production] }
            - { key: cellArgocdEnabled, operator: NotIn, values: ["true"] }
        values: { bg_suffix: "" }
    - clusters:                       # background variant
        selector:
          matchLabels: { role: dplane }
          matchExpressions:
            - { key: environment, operator: In, values: [preprod, production] }
            - { key: cellArgocdEnabled, operator: NotIn, values: ["true"] }
        values: { bg_suffix: "-bg" }
  template:
    metadata:
      # NOTE: use environment + cell labels, NOT {{.name}} — the suffix must sit
      # in the MIDDLE: user-management-worker-preprod-bg-0001
      name: '<SERVICE>-{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-{{ .metadata.labels.cell }}'
      annotations:
        argocd.argoproj.io/manifest-generate-paths: '.;../{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-values.yaml'
    spec:
      source:
        helm:
          valueFiles:
            - ../../cluster-values/{{ .name }}/extensions-values.yaml
            - ../{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-values.yaml
            # per-cell layer — suffix is MID, matching the dir name. Include ONLY if those
            # per-cell values.yaml are kept (image.tag / cell-unique); omit otherwise.
            - ../{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-{{ .metadata.labels.cell }}/values.yaml
      destination:
        server: '{{ .server }}'
        namespace: '<SERVICE>{{ .values.bg_suffix }}'
```

Each cluster now yields two same-named Applications matching the existing per-cell apps
(`<service>-preprod-0001` + `<service>-preprod-bg-0001`) → clean in-place adoption, no rename.
Provide **four** env-tier files: `<env>-values.yaml` (regular) and `<env>-bg-values.yaml`
(bg: broker type, `cronjob.enabled: true`, bg queue name) per tier. Apply the per-cell
keep/remove decision (see "Per-cell `values.yaml` …") to each `<env>-000X/` and
`<env>-bg-000X/` dir independently. `user-management-worker` had no `image.tag` and nothing
cell-unique, so its per-cell files were removed and the per-cell `valueFiles` line dropped.
`smith`/`grading` are legacy shared-cluster (no numbered cell dirs), so the question never
arises for them.

## Conditional Fields → `templatePatch` (per-variant metadata)

A structured AppSet `template` only renders string **values**; it **cannot conditionally
add/remove a key**. So you cannot wrap an annotation in `{{- if }}` inside
`template.metadata.annotations` (the repo only uses `{{- if }}` inside `helm.values: |`
strings). When one variant needs an extra field (e.g. only `production-bg` carries
`notifications.argoproj.io/subscribe.on-health-degraded.slack`), use `spec.templatePatch`,
which is rendered as raw text → full Go-template control flow, then merged onto the template.
Make the **whole block conditional** so non-matching variants render **empty** (a true no-op —
never emit a bare `annotations:` that could null out existing keys):

```yaml
spec:
  template: { ... }                   # structured template as usual
  templatePatch: |
    {{- if and (eq .metadata.labels.environment "production") (eq .values.bg_suffix "-bg") }}
    metadata:
      annotations:
        notifications.argoproj.io/subscribe.on-health-degraded.slack: solaris_critical_alerts
    {{- end }}
```

`templatePatch` requires ArgoCD ApplicationSet controller >= ~2.10 (verify, e.g.
`kubectl --context <cell> -n argocd get deploy argocd-applicationset-controller -o jsonpath='{.spec.template.spec.containers[0].image}'`).

---

## 3-PR Migration (per environment tier)

Migrate all cells of an environment tier (e.g. all preprod cells, then all production cells)
in a single 3-PR cycle. Start with preprod, then repeat for production.

### Branch / PR workflow

Two equivalent workflows — pick per the owner's preference:

- **Sequential** (skill default): branch each PR from `master`, merge + validate before
  opening the next.
- **Stacked, all-upfront** (preferred by some owners, e.g. for a single approval round):
  create all PRs at once, each branched from the previous (`pr2` off `pr1`, `pr3` off `pr2`,
  prod `pr4` off `pr3`, ...), so every PR shows a clean self-contained diff. Set each PR's
  base to its parent branch in `gh pr create --base <parent-branch>`. Owner approves all,
  then merges 1-by-1 with verify before/after each. **After each squash-merge, rebase the
  next PR onto `master`** to drop the now-redundant parent commits:
  ```bash
  git rebase --onto origin/master <old-parent-branch> <next-branch>
  git push --force-with-lease
  gh pr edit <next-pr> --base master
  ```

### PR1 -- Prepare (chart bump + secrets refactor + remove finalizer + fix destination)

Reference: [internal-tools preprod PR1](https://github.com/HiredScore/gitops/pull/4411)

1. Create branch: `HSDEV-<ticket>-<service>-pr1`
2. Bump `<service>/helm/Chart.yaml`:
   ```yaml
   dependencies:
     - name: onechart
       version: "0.6.9"
       repository: alias:hiredscore
     - name: extensions
       version: 0.5.1
       repository: alias:hiredscore
   ```
3. Run `helm dependency update <service>/helm`
4. Add `tpl` expressions to `<service>/helm/values.yaml`:
   - Ingress host, env vars with cell/env in the value
   - Secret paths that follow `default/<env>/...` pattern
   - Move shared secrets (google-oidc, github-tokens, sentry-dsn) to base with tpl keys
5. Refactor per-cell `values.yaml` for ALL cells in the target tier (trim now; whether the
   file is deleted or kept is decided in PR3 — see "Per-cell `values.yaml` …"):
   - **Never touch `image` / `image.tag`** — it is the deploy pipeline's per-cell target;
     keep concrete SHAs and intentional null `image: {}` placeholders exactly as-is. A cell
     with an `image.tag` will be **kept** in PR3.
   - Remove `parameterStore` (dead Percona mongo references)
   - Remove `mongodb` from `envFrom` secretRefs
   - Keep `secretManager` with correct keys (google-oidc, github-tokens)
   - Add `sentry-dsn` to `secretManager` using `data` (not `dataFrom.extract` -- sentry DSN is plain text, not JSON)
   - Keep concrete `ingress.host` and `INTERNAL_TOOLS_REDIRECT_URL` overrides (required for conftest DNS validation)
6. Remove `finalizers` block from ALL target cell `argo-application.yaml` files
7. Change `destination.name: <cell>` to `destination.server: https://kubernetes.default.svc` in ALL target cell `argo-application.yaml` files
8. **Validate**:
   ```bash
   # All legacy envs still render
   helm template <release> <service>/helm -f <service>/preprod/values.yaml > /dev/null
   helm template <release> <service>/helm -f <service>/production/values.yaml > /dev/null

   # All cell envs still render
   for cell in <service>/*/values.yaml; do
     helm template <release> <service>/helm \
       -f cluster-values/$(basename $(dirname $cell))/extensions-values.yaml \
       -f "$cell" > /dev/null && echo "OK: $cell" || echo "FAIL: $cell"
   done
   ```
9. Create PR, merge after CI passes

**Common pitfalls in PR1:**
- Conftest DNS validation fails if per-cell values don't override `ingress.host` (raw `{{ .Values... }}` is invalid DNS)
- `dataFrom.extract` fails on plain text secrets (use `data` with explicit `secretKey` instead)
- Conftest ArgoCD check fails on missing finalizer (expected -- ignore this check)

### PR2 -- AppSet + env-values + disable auto-sync (the switchover)

Reference: [internal-tools preprod PR2](https://github.com/HiredScore/gitops/pull/4412)

1. Create branch from master: `HSDEV-<ticket>-<service>-pr2`
2. Create `<service>/argo-application-set.yaml` matching the target environment tier
   (two generators if multi-variant — see above)
3. Create `<service>/<env>-values.yaml` (and `<env>-bg-values.yaml` if multi-variant)
   with shared env-tier config:
   - Whatever was identical across all per-cell `values.yaml` in the tier (env vars,
     scaling/`scaledObject`, `logging.enabled`, `metrics.prometheusRule`, `cronjob`)
   - **`image` — leave it in the per-cell file, do NOT touch it.** Each cell's `image.tag`
     (a concrete SHA, or a deliberate null `image: {}` / `image: { tag: null }` placeholder)
     is owned by the CI/Jenkins deploy pipeline and lives in `<cell>/values.yaml`. Do **not**
     move it to `<env>-values.yaml`, do **not** add an `image` block to `<env>-values.yaml`,
     and do **not** strip the placeholder. The env-tier file holds only the **non-image**
     values that are identical across the tier.
4. **Offline byte-identical render check** — prove adoption is a no-op before merging.
   For every target cell, render the OLD inputs vs the NEW AppSet inputs and diff:
   ```bash
   rel=<release>; svc=<service>
   # dir name is <env>[-bg]-<NNNN>; the matching cluster-values dir is <env>-<NNNN> (no -bg)
   for d in $svc/<env>-[0-9][0-9][0-9][0-9] $svc/<env>-bg-[0-9][0-9][0-9][0-9]; do
     [ -d "$d" ] || continue
     dir=$(basename "$d"); bgs=""; envtier="<env>"
     if [[ "$dir" == *-bg-* ]]; then bgs="-bg"; envtier="<env>-bg"; fi
     cellnum=${dir##*-}; cv=cluster-values/<env>-$cellnum/extensions-values.yaml
     # OLD = pre-migration inputs (cluster-values + per-cell values.yaml)
     helm template "$rel" "$svc/helm" -f "$cv" -f "$d/values.yaml" -n <ns>$bgs > /tmp/old.yaml
     # NEW = exactly what the AppSet passes: cluster-values + env-tier + KEPT per-cell values
     helm template "$rel" "$svc/helm" -f "$cv" -f "$svc/$envtier-values.yaml" -f "$d/values.yaml" -n <ns>$bgs > /tmp/new.yaml
     echo "== $dir =="; diff /tmp/old.yaml /tmp/new.yaml
   done
   ```
   The per-cell `values.yaml` is on **both** sides (it still exists at PR2 time; the
   keep/remove decision happens in PR3), so the only diffs come from what you moved up into
   `<env>-values.yaml` plus the chart bump. Acceptable diffs: chart-label / `checksum/config` /
   `imagePullSecrets` (see "Expected Diff" below). Anything else → STOP.
5. Comment out `automated` sync in ALL target cell `argo-application.yaml` files so the
   AppSet (not the standalone Application) owns sync. If the file already has `syncOptions`,
   just comment the `automated` block; if `syncPolicy` had **only** `automated`, leave a
   `syncOptions: [ApplyOutOfSyncOnly=true]` behind so the key stays valid:
   ```yaml
   syncPolicy:
     # automated:    # disabled: AppSet owns sync (PR2 of HSDEV-<ticket>)
     #   prune: true
     #   selfHeal: true
     syncOptions:
       - ApplyOutOfSyncOnly=true
   ```
6. Create PR, merge after CI passes

### PR3 -- Remove per-cell `argo-application.yaml` (and per-cell `values.yaml` where unneeded)

Reference: [internal-tools production PR3](https://github.com/HiredScore/gitops/pull/4463)

1. Create branch from master: `HSDEV-<ticket>-<service>-pr3`
2. **Always** delete the per-cell `argo-application.yaml` from every target cell dir
   (`<service>/<cell>/argo-application.yaml`, plus `<cell>-bg/` if multi-variant) — the AppSet
   replaces it.
3. For the per-cell `values.yaml`, apply the keep/remove rule (see "Per-cell `values.yaml` …"):
   - **Keep** it (dir then holds only `values.yaml`, like `configuration-api-factory/preprod-0001/`)
     if it has an `image.tag` or any cell-unique value. Ensure the AppSet references
     `../{{ .name }}/values.yaml`.
   - **Delete** the whole cell dir if its `values.yaml` has no `image.tag` and nothing
     cell-unique (the `user-management-worker` case). Ensure the AppSet has **no** per-cell
     `valueFiles` entry.
4. Create PR, merge
5. **Post-merge validation**:
   ```bash
   kubectl --context <cell> -n <namespace> get pods
   argocd app get <service>-<cell> --show-operation
   ```

---

## Expected Diff (what is OK vs what is NOT)

### Expected (OK)

- `helm.sh/chart: onechart-0.6.6` -> `onechart-0.6.9` (chart label bump)
- `helm.sh/chart: extensions-0.2.0` -> `extensions-0.5.1` (chart label bump)
- `checksum/config` value change (configmap content changed)
- `imagePullSecrets: artifactory-docker-auth` added (new chart feature)
- Removed ExternalSecrets for unused secrets (e.g. mongodb PS if Percona is decommissioned)
- Quoting differences: `key: preprod/...` vs `key: 'preprod/...'` (YAML equivalent)

### Unexpected (STOP and investigate)

- Ingress host resolved to wrong value or still has literal `{{ .Values... }}`
- Secret paths not resolving (tpl not working -- check chart versions)
- Namespace changed unexpectedly (pass `-n <namespace>` to `helm template`)
- Resources removed that should still exist
- IAM policy ARNs changed unexpectedly

---

## Expanding to Production

After preprod is validated and stable, repeat the 3-PR cycle for production:

1. **PR1**: Prepare production cells (chart bump if not already, refactor values, remove
   finalizers, fix `destination`) — same pattern as preprod PR1
2. **PR2**: Add `production` to **every** generator's `environment` values list (both
   generators if multi-variant) + create `production-values.yaml` (+ `production-bg-values.yaml`)
   + add any per-variant `templatePatch` (e.g. production-bg Slack annotation) + disable auto-sync
3. **PR3**: Delete the production per-cell `argo-application.yaml` files (regular + `-bg`);
   keep or delete each per-cell `values.yaml` per the keep/remove rule (image.tag / cell-unique)

---

## Guard Rails

- **Never modify** legacy dirs (`preprod/`, `production/`, `production-de/`, `production-qa/`)
- **One cell at a time** for the first service (preprod-0001 recommended)
- **Merge each PR** and validate before proceeding to the next
- **If diff shows unexpected changes**, STOP and investigate before merging
- **Chart bumps must be validated** against ALL existing envs (cells + legacy) before merge
- **Do not add `ignoreMissingValueFiles`** unless strictly necessary
- **Do not skip PR1** -- finalizer removal is required before AppSet can adopt the Application

## Reference Implementations (deployed)

These services have been fully migrated to ApplicationSet:

- `internal-tools/` -- preprod + production cells migrated ([PR1](https://github.com/HiredScore/gitops/pull/4411), [PR2](https://github.com/HiredScore/gitops/pull/4412), [PR3](https://github.com/HiredScore/gitops/pull/4463))
- `hsbackoffice/` -- preprod + production cells migrated
- `recommendations-events/` -- preprod + production cells migrated
- `configuration-api-factory/` -- **per-cell `values.yaml` KEPT** (cell-unique Redis URLs,
  SSL cert ARNs, per-cell scaling) and referenced via `../{{ .name }}/values.yaml`; per-cell
  dirs hold only `values.yaml` after migration. The "keep" branch of the rule.
- `user-management-worker/` -- **per-cell `values.yaml` REMOVED** (no `image.tag`, nothing
  cell-unique — all values came from cluster-values, tier-identical, or `tpl`). The "remove"
  branch of the rule. Also the **multi-variant** (regular + `-bg`) exemplar for the
  two-generator + `templatePatch` + stacked-PR patterns (HSDEV-46086).
- `smith/`, `grading/` -- two-generator (`bg_suffix`) AppSet patterns, but legacy
  shared-cluster (no numbered cell dirs), so no per-cell `values.yaml` layer
