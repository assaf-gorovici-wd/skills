---
name: gitops-new-service-onboarding
scope: platform-cloud
description: >-
  Scaffold a brand-new service in the HiredScore gitops repo using
  ApplicationSet-from-day-1. Supports four variants -- regular (hsbackoffice),
  stateless-only cluster role (hs-event-mediator-gos), Blue-Green / BG
  (smith), and BG + Dovah sidecar (enrichment-service). Use when a developer
  wants to add a new service or repo to gitops, onboard a new microservice,
  create a fresh helm/, argo-application-set.yaml, and per-env values, ask
  "how do I add my service to gitops?", or set up a greenfield service
  deployment. Not for migrating existing per-cell services -- for that, use
  the `gitops-appset-migration` skill instead. Covers Dovah sidecar *wiring*
  only (Stage 3); if the service has never been provisioned/registered with
  Workday Alpaca, use `alpaca-dovah-onboarding` first for Stages 1-2.
---

# GitOps -- New Service Onboarding

Scaffold a greenfield service in the gitops repo with **ApplicationSet from day 1**: no
per-cell folders, no per-cell `argo-application.yaml`, all cell config resolved at render
time via `tpl` from `cluster-values/<cell>/extensions-values.yaml` and per-tier
`<env>-values.yaml`.

Companion Confluence guide:
[GitOps: Onboarding a New Service (AppSet from day 1)](https://confluence.workday.com/pages/viewpage.action?pageId=4403857179).

> Existing service with per-cell folders? Use **`gitops-appset-migration`** instead.

## Scope and non-goals

| In scope | Out of scope |
|----------|--------------|
| New onechart-based microservice | Migrating per-cell services (use `gitops-appset-migration`) |
| Multi-cell deployments via AppSet | Legacy shared-cluster `preprod/`, `production/` apps |
| BG (blue-green) parallel variants | Provisioning new cells (use `create-cell`) |
| Dovah sidecar **wiring** (values + IAM, Stage 3 only) | Provisioning Alpaca keystores/truststores or the Workday CERT authorized-services allowlist -- run **`alpaca-dovah-onboarding`** Stages 1-2 first |
| Stateless cluster role (`role In [dplane, stateless]`) | Cluster-side `stateless` nodepool / IaC |

## Variants

Pick one **before** scaffolding. All four use the same layered values strategy; they differ only in the `argo-application-set.yaml` shape and a couple of values blocks.

| Variant | Reference service | When to pick it |
|---------|-------------------|-----------------|
| **regular** | `hsbackoffice/` | Standard stateful HTTP service on the dplane cluster role |
| **stateless-only** | `hs-event-mediator-gos/` | Workloads that should run **only** on the `stateless` cluster role (e.g. dev cell `dev-1001`); `role In [stateless]` -- currently the only service in this shape |
| **bg** | `smith/`, `candidate-parsing/` | Two parallel deployments per cell: primary + `-bg` (different namespace, broker, scaling, queue filters) |
| **bg + dovah** | `enrichment-service/` | BG service that also talks to Workday via the Dovah sidecar (Alpaca / Galahad). Requires the keystore/truststore to already be provisioned -- see `alpaca-dovah-onboarding` |
| **dovah only** | `req-service/` | Single-generator service that needs the Dovah sidecar (no BG). Requires the keystore/truststore to already be provisioned -- see `alpaca-dovah-onboarding` |

## Prerequisites

- `onechart` and `extensions` charts -- always pull the **latest** versions; do **not** hard-code older tags. Check the latest with `helm search repo hiredscore/onechart` and `helm search repo hiredscore/extensions`, or look at what a recently-onboarded service is using (e.g. `hsbackoffice/helm/Chart.yaml`, `enrichment-service/helm/Chart.yaml`). `tpl` support is required.
- **WD-approved secure base images** -- this is a **Dockerfile** concern (service repo), not gitops, but confirm it's satisfied before onboarding: the service's `Dockerfile` `FROM` lines must use **AL2023** base images pulled from **Workday Artifactory**: `docker-release-artifactory.workday.com/hiredscore/base/<lang>-<ver>-{builder,final}-al2023:<tag>` (built from the [`base-images`](https://github.com/HiredScore/base-images) repo). Non-AL2023 images are being removed -- do **not** introduce new ones. gitops does **not** set the base image; it only enables Artifactory *pull* of the built service image via `onechart.artifactory.RepositoryEnable: true` (already in the base `values.yaml` below). To migrate an existing Dockerfile, use `al2023-image-migration`; to enable Artifactory pulls, use `gitops-artifactory-migration`.
- Local tools: `helm`, `git`, `python3`
- For Dovah: KMS key UUIDs + SecretsManager `keystore-XXXX` / `truststore-YYYY` keys for each
  environment. **If the service has never been onboarded to Alpaca** (no existing keystore/
  truststore, no approved CERT ticket), **run `alpaca-dovah-onboarding` Stages 1-2 first** to
  provision + register them (terragrunt + `alpaca-publisher` fork PR) and get the Workday
  authorized-services allowlist approved. This skill's Dovah steps are **Stage 3 only**
  (gitops wiring) and assume those ARNs already exist and are registered.

## Chart principles (onechart / extensions)

Both charts are `alias:hiredscore` dependencies pulled with `helm dependency update` -- never
vendored (`<service>/helm/charts/` is gitignored). Two principles drive every values decision.

### Always use the latest charts

- Pull the newest `onechart` and `extensions`; do **not** paste an old tag. Minimums: `onechart
  >= 0.6.6` for Artifactory pulls and `>= 0.6.11` for `tpl` on annotations -- but default to the
  latest (currently `onechart` ~`0.6.16`, `extensions` ~`0.5.2`). Confirm with a recently-onboarded
  service (`fun-service/helm/Chart.yaml`, `screenit/helm/Chart.yaml`) or `helm search repo hiredscore/onechart`.
- Dependabot keeps versions current after onboarding. Never pin an old tag to work around a bug --
  fix forward.

### DRY: resolve cell / env / region at render time, never hardcode

Values merge in this order (last wins), which is exactly what the AppSet `valueFiles` reproduces:

```
<service>/helm/values.yaml                          # cell-agnostic base + tpl
  << cluster-values/<cell>/extensions-values.yaml   # per-cell globals (1st valueFile)
  << <service>/<env>-values.yaml                     # per-tier   (2nd valueFile)
```

| Layer | Owns | Keys (examples) |
|-------|------|-----------------|
| `cluster-values/<cell>/extensions-values.yaml` (platform-cloud; one file per cell) | cell identity + AWS/cluster context | `global.hiredscore.{environment,cell}`, `global.aws.{region,accountId}`, `global.artifactory.environment`, `extensions.aws.{clusterName,clusterId,region,accountId,globalSecretManager.remoteRole}` |
| `<service>/helm/values.yaml` (base) | cell-agnostic structure + `tpl` patterns | containers/probes/volumes, `global.hiredscore.team`, `onechart.artifactory.RepositoryEnable: true`, ingress host + secret paths built via `tpl` |
| `<service>/<env>-values.yaml` (per tier) | differences shared by all cells in the tier | scaling, feature flags, region-indexed maps, `containers.<svc>.image: {}` |

Rules:

- **Reference globals, don't repeat literals.** Anything that varies by cell/env/region comes from
  `global.*` via `tpl`:
  - host: `'<service>-{{ .Values.global.hiredscore.cell }}.{{ .Values.global.hiredscore.environment }}.omcomcom.com'`
  - region-indexed map: `'{{ index .Values.global.<svc>.<map> .Values.global.aws.region }}'`
  - Dovah keyed by region: `'{{- with (index .Values.global.dovah.regions .Values.global.aws.region) -}}{{ .serviceSecretKey }}{{- end -}}'` (reference: `enrichment-service/helm/values.yaml`)
- **Never hardcode per cell** in service values: `accountId`, `region`, `cell`, `environment`,
  `clusterName`/`clusterId`, or literal hostnames / secret paths that embed a cell -- all of these
  come from `cluster-values`.
- **AppSet selects files by label, not by cell:** `../../cluster-values/{{ .name }}/extensions-values.yaml`
  + `../{{ .metadata.labels.environment }}-values.yaml`. Only branch on `.metadata.labels.{environment,cell}`
  or `.name`. No per-cell service folders, no per-cell `valueFiles`.
- Legacy services still carry placeholder literals (`extensions.aws.region: us-east-1`,
  `accountId: "749425658711"`) in base `values.yaml`; `cluster-values` overrides them at deploy time,
  but a **new** service should rely on cluster-values + `tpl` rather than copy those literals.

## Workflow

```
1. Discover requirements (AskQuestion)
2. Scaffold files
3. Validate (helm template per cell)
4. Open one PR against master
```

### 1. Discover

Use `AskQuestion` to gather (or accept verbatim from the user):

| Field | Expected value |
|-------|----------------|
| Service name | folder + release name (e.g. `my-service`) |
| Team | `brain`, `core`, `integration`, `platform`, etc. -- used for `global.hiredscore.team` and Dovah secret paths |
| Namespace | usually same as service name |
| **Variant** | `regular` / `stateless-only` / `bg` / `dovah` / `bg+dovah` -- see Variants table above |
| Env tiers | `preprod`, `production`, optional `dev` |
| Cells per tier | e.g. `preprod-0001..0004`, `production-0001..0007`; for `stateless-only` services the dev cell is `dev-1001` (region `us-west-2`, role `stateless`) |
| Ingress? | yes/no + host pattern (default `'<service>-{{ .Values.global.hiredscore.cell }}.{{ .Values.global.hiredscore.environment }}.omcomcom.com'`) |
| AWS account / region | usually taken from the cluster-values as an additional helm values file |
| Dovah keys | only if Dovah: per-tier `keystore-XXXX`, `truststore-YYYY`, KMS UUIDs (provided by platform-cloud) |

If the user supplied a values file or yaml verbatim, treat it as authoritative for those keys.

### 2. Scaffold

Create exactly this layout under `gitops/<service>/`:

```
<service>/
  helm/
    Chart.yaml
    values.yaml                      # base + tpl
  preprod-values.yaml
  production-values.yaml
  preprod-bg-values.yaml             # only if BG
  production-bg-values.yaml          # only if BG
  dev-values.yaml                    # only if dev tier in scope
  argo-application-set.yaml
```

**Never** create per-cell folders (`<service>/preprod-0001/`, etc.). All cell variation is
resolved at render time.

#### Chart.yaml

```yaml
apiVersion: v2
name: <service>
version: 0.1.0
dependencies:
  - name: onechart
    version: "<latest>"   # see Prerequisites; do not paste an old tag
    repository: alias:hiredscore
  - name: extensions
    version: "<latest>"
    repository: alias:hiredscore
```

Then run `helm dependency update <service>/helm`.

#### helm/values.yaml (base + tpl)

Put everything that is the same across all envs. Use `tpl` for values that mention cell or env.

```yaml
global:
  hiredscore:
    team: '<team>'
  artifactory:
    environment: production
  image:
    registry: "749425658711.dkr.ecr.us-east-1.amazonaws.com"
    imagePullPolicy: IfNotPresent
onechart:
  artifactory:
    RepositoryEnable: true
  nameOverride: <service>
  fullnameOverride: <service>
  serviceAccount:
    create: false
    name: <service>-sa
  namespace:
    create: true
  containers:
    <service>:
      # This is the service's OWN image (built in the service repo on a WD-approved
      # AL2023 base -- see Prerequisites), not the base image. It is pulled via
      # Artifactory (RepositoryEnable: true above).
      image:
        repository: <service>
        tag: <git-sha>
      env:
        OTEL_SERVICE_NAME: "<service>"
        OTEL_RESOURCE_ATTRIBUTES: "service.namespace=<service>"
  ingress:
    enabled: true
    host: '<service>-{{ .Values.global.hiredscore.cell }}.{{ .Values.global.hiredscore.environment }}.omcomcom.com'
  metrics:
    enabled: true
extensions:
  serviceAccount:
    create: true
    name: <service>-sa
    automountServiceAccountToken: true
  aws:
    create: true
    # Placeholder defaults only -- cluster-values/<cell>/extensions-values.yaml overrides
    # region + accountId per cell at deploy time. Do NOT tailor these per cell here.
    region: us-east-1
    accountId: "749425658711"
    secretManager:
      secrets:
        - name: shared
          data:
            - secretKey: SENTRY_DSN
              remoteRef:
                key: 'default/{{ .Values.global.hiredscore.environment }}/0000/<service>/sentry-dsn'
```

#### `<env>-values.yaml` per tier

Holds anything that varies between tiers but is the same within a tier (scaling, env-specific
flags, Dovah constants).

```yaml
onechart:
  containers:
    <service>:
      image: {}                  # MANDATORY -- Jenkins deploy pipeline patches the tag here
      env:
        FEATURE_FLAG_X: "True"
  autoscaling:
    enabled: true
    minReplicas: 2
    maxReplicas: 30
    targetCPUUtilizationPercentage: 60
  logging:
    enabled: true
```

For BG variants, `<env>-bg-values.yaml` overrides scaling, broker, and queue filters:

```yaml
onechart:
  containers:
    <service>:
      image: {}
      env:
        BROKER_TYPE: "bg"
  scaledObject:
    minReplicaCount: 0
    maxReplicaCount: 8
    triggers:
      - type: prometheus
        metadata:
          metricName: rabbitmq_queue_messages
          query: (ceil(sum(avg(avg_over_time(rabbitmq_queue_messages{applicative_environment="<env>_bg", queue=~"<service>_worker.*"}[5m])) by (queue))^ 0.4))
          threshold: '1'
```

#### argo-application-set.yaml

Three shapes: regular single-generator, stateless single-generator (matches `dplane` **and** `stateless` cluster roles), or two-generator Blue-Green.

**4a. Regular single generator (no BG, dplane only) -- reference `hsbackoffice/`:**

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: <service>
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
                - preprod
                - production
            - key: cellArgocdEnabled
              operator: NotIn
              values:
                - "true"
  template:
    metadata:
      name: '<service>-{{ .name }}'
      namespace: argocd
      annotations:
        argocd.argoproj.io/manifest-generate-paths: '.;../{{ .name }}/'
    spec:
      project: '{{ .name }}'
      source:
        repoURL: https://github.com/HiredScore/gitops.git
        path: <service>/helm
        targetRevision: master
        helm:
          releaseName: <service>
          valueFiles:
            - ../../cluster-values/{{ .name }}/extensions-values.yaml
            - ../{{ .metadata.labels.environment }}-values.yaml
      destination:
        server: '{{ .server }}'
        namespace: <service>
      revisionHistoryLimit: 0
      syncPolicy:
        automated:
          prune: true
          selfHeal: true
        syncOptions:
          - ApplyOutOfSyncOnly=true
```

**4b. Stateless-only cluster role -- reference `hs-event-mediator-gos/`:**

Identical to **4a** except the `role` selector targets **only** the dedicated `stateless` cluster role (dedicated nodepools, e.g. arm64). `matchLabels: { role: dplane }` is replaced by `matchExpressions` `In ["stateless"]`. Currently `hs-event-mediator-gos` is the only service in this shape; the dev tier targets cell `dev-1001` (region `us-west-2`). One generator per env tier so `dev` can stay opt-in:

```yaml
generators:
  - clusters:
      selector:
        matchExpressions:
          - key: environment
            operator: In
            values: ["dev"]
          - key: cellArgocdEnabled
            operator: NotIn
            values: ["true"]
          - key: role
            operator: In
            values: ["stateless"]
  - clusters:
      selector:
        matchExpressions:
          - key: environment
            operator: In
            values: ["preprod", "production"]
          - key: cellArgocdEnabled
            operator: NotIn
            values: ["true"]
          - key: role
            operator: In
            values: ["stateless"]
```

The rest of the AppSet (`template`, `destination`, `syncPolicy`) is unchanged from **4a**.

**4c. Two generators (Blue-Green) -- reference `smith/`, `enrichment-service/`:**

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: <service>
  namespace: argocd
spec:
  goTemplate: true
  goTemplateOptions: ["missingkey=error"]
  generators:
    - clusters:
        selector:
          matchLabels: { role: dplane }
          matchExpressions:
            - { key: environment, operator: In, values: [preprod, production] }
            - { key: cellArgocdEnabled, operator: NotIn, values: ["true"] }
        values:
          bg_suffix: ""
    - clusters:
        selector:
          matchLabels: { role: dplane }
          matchExpressions:
            - { key: environment, operator: In, values: [preprod, production] }
            - { key: cellArgocdEnabled, operator: NotIn, values: ["true"] }
        values:
          bg_suffix: "-bg"
  template:
    metadata:
      name: '<service>-{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-{{ .metadata.labels.cell }}'
      namespace: argocd
      annotations:
        argocd.argoproj.io/manifest-generate-paths: '.;../{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-{{ .metadata.labels.cell }}/'
    spec:
      project: '{{ .name }}'
      source:
        repoURL: https://github.com/HiredScore/gitops.git
        path: <service>/helm
        targetRevision: master
        helm:
          releaseName: <service>
          valueFiles:
            - ../../cluster-values/{{ .name }}/extensions-values.yaml
            - ../{{ .metadata.labels.environment }}{{ .values.bg_suffix }}-values.yaml
      destination:
        server: '{{ .server }}'
        namespace: '<service>{{ .values.bg_suffix }}'
      revisionHistoryLimit: 0
      syncPolicy:
        automated:
          prune: true
          selfHeal: true
        syncOptions:
          - ApplyOutOfSyncOnly=true
```

#### Dovah (only if user said yes)

> This is **Stage 3** of the Workday Alpaca onboarding flow (see
> `alpaca-dovah-onboarding`) -- it assumes the keystore/truststore secrets already
> exist and are registered with `alpaca-publisher` (Stage 1) and the service is on
> the Workday authorized-services allowlist (Stage 2). Wiring the sidecar before
> those land doesn't fail at render time -- the secrets stay **empty** and the JWT
> exchange fails silently at runtime. If Stage 1/2 aren't confirmed done, run
> `alpaca-dovah-onboarding` first.

Per-env `<env>-values.yaml` Dovah block:

```yaml
global:
  dovah:
    region: "us-east-1"
    secret:
      serviceKey: "keystore-XXXX"
      rootCertsKey: "truststore-YYYY"
    kms:
      serviceKeyId: "<uuid>"
      rootCertsKeyId: "<uuid>"
```

Add the same block to `<env>-bg-values.yaml` (BG and primary share Dovah keys).

In base `helm/values.yaml`, wire `dovahSidecar.config.alpaca.publisher` and `extensions.aws.dovah.*Arn` via `tpl` + `with` guard. Without the guard, missing `global.dovah` in a tier produces `nil pointer evaluating interface {}.region`:

```yaml
onechart:
  dovahSidecar:
    enabled: true
    config:
      alpaca:
        authorizedServices: "HIREDSCORE"
        publisher:
          region: '{{- with .Values.global.dovah -}}{{ .region }}{{- end -}}'
          serviceSecretKey: '{{- with .Values.global.dovah -}}arn:aws:secretsmanager:{{ .region }}:{{ $.Values.global.aws.accountId }}:secret:{{ $.Values.global.hiredscore.environment }}/0000/<team>/alpaca/{{ .secret.serviceKey }}{{- end -}}'
          rootCertsSecretKey: '{{- with .Values.global.dovah -}}arn:aws:secretsmanager:{{ .region }}:{{ $.Values.global.aws.accountId }}:secret:{{ $.Values.global.hiredscore.environment }}/0000/<team>/alpaca/{{ .secret.rootCertsKey }}{{- end -}}'
extensions:
  aws:
    dovah:
      serviceSecretKmsKeyArn: '{{- with .Values.global.dovah -}}arn:aws:kms:{{ .region }}:{{ $.Values.global.aws.accountId }}:key/{{ .kms.serviceKeyId }}{{- end -}}'
      rootCertsSecretKmsKeyArn: '{{- with .Values.global.dovah -}}arn:aws:kms:{{ .region }}:{{ $.Values.global.aws.accountId }}:key/{{ .kms.rootCertsKeyId }}{{- end -}}'
      serviceSecretArn: '{{- with .Values.global.dovah -}}arn:aws:secretsmanager:{{ .region }}:{{ $.Values.global.aws.accountId }}:secret:{{ $.Values.global.hiredscore.environment }}/0000/<team>/alpaca/{{ .secret.serviceKey }}-*{{- end -}}'
      rootCertsSecretArn: '{{- with .Values.global.dovah -}}arn:aws:secretsmanager:{{ .region }}:{{ $.Values.global.aws.accountId }}:secret:{{ $.Values.global.hiredscore.environment }}/0000/<team>/alpaca/{{ .secret.rootCertsKey }}-*{{- end -}}'
```

Add IAM `inlinePolicies` for `DovahSidecarKms` (action `kms:Decrypt`) and `DovahSidecarSecretManager` (action `secretsmanager:GetSecretValue`), each wrapping the `*Arn` via `{{ tpl ... | default (printf ...) }}` so the policy stays syntactically valid when Dovah is disabled. Attach `arn:aws:iam::aws:policy/SecretsManagerReadWrite` via `policyAttachments`. Full snippet: see `req-service/helm/values.yaml` (`extensions.aws.iam.inlinePolicies` block) and the `dovah-sidecar` skill.

For tiers without Dovah (e.g. `dev-values.yaml`):

```yaml
onechart:
  containers:
    <service>:
      image: {}
    dovah-sidecar: null
  dovahSidecar:
    enabled: false
```

### 3. Validate

Render every cell the AppSet will produce. Iterate and fix until all OK.

```bash
helm dependency update <service>/helm

# Primary cells
for cell in <list-of-cells>; do
  env=$(echo $cell | sed -E 's/-[0-9]+$//')
  helm template <service> <service>/helm \
    -f cluster-values/$cell/extensions-values.yaml \
    -f <service>/${env}-values.yaml \
    -n <service> > /dev/null \
    && echo "OK: $cell" || echo "FAIL: $cell"
done

# BG cells (only if BG)
for cell in <list-of-bg-cells>; do
  base_cell=${cell/-bg-/-}
  env=$(echo $cell | sed -E 's/-bg-[0-9]+$//')
  helm template <service> <service>/helm \
    -f cluster-values/$base_cell/extensions-values.yaml \
    -f <service>/${env}-bg-values.yaml \
    -n <service>-bg > /dev/null \
    && echo "OK: $cell" || echo "FAIL: $cell"
done
```

Common render failures:

- `nil pointer evaluating interface {}.region` -- Dovah block missing the `{{- with .Values.global.dovah -}}` guard
- `map has no entry for key "cell"` -- AppSet template references `.metadata.labels.cell` but the cluster has no `cell` label; check `cluster-values/<cell>/extensions-values.yaml`
- Ingress host renders to a literal `{{ .Values... }}` -- the pinned `onechart` / `extensions` chart versions are too old to support `tpl`; bump both to the latest (see Prerequisites) and re-run `helm dependency update`
- `goTemplateOptions: ["missingkey=error"]` complaints -- a `tpl` expression references a key the cell file does not provide; either add the key or fall back via `with`

Dovah wiring can render clean and still fail at runtime (empty secret / JWT exchange
never succeeds) if Stage 1 (provisioning + `alpaca-publisher` registration) or Stage 2
(Workday CERT allowlist) weren't completed first -- see `alpaca-dovah-onboarding`'s
pitfalls table and verify steps.

### 4. PR

1. Branch from `master`: `git checkout master && git pull && git checkout -b HSDEV-<ticket>-<service>-onboarding`
2. Stage the new `<service>/` tree.
3. Commit: `<JIRA-ID>: onboard <service> with AppSet (BG=<yes|no>, Dovah=<yes|no>)`
4. Push and open one PR against `master`.
5. After kubechecks + helm-validation pass, merge.
6. Verify in ArgoCD: `<service>-<env>-<cell>` apps appear and sync clean.

## Anti-patterns

| Don't | Do instead |
|-------|------------|
| Create per-cell folders for new services | One `argo-application-set.yaml` + per-tier values |
| Hardcode `accountId` / `region` / `cell` / `environment` / hostnames in service values | Reference `global.*` via `tpl`; cell/account/region come from `cluster-values` |
| Pin an old `onechart` / `extensions` tag | Always pull the latest (see Chart principles); let Dependabot keep it current |
| Duplicate a value per cell across `<env>-values.yaml` | Put it once in base `helm/values.yaml` (or a region-indexed map) and resolve via `tpl` |
| Skip `image: {}` in `<env>-values.yaml` | Always include the placeholder; Jenkins patches it |
| Hard-code Dovah / KMS / SM ARNs | `tpl` + `with` guard; `default` fallback in IAM |
| Add `ignoreMissingValueFiles` | Resolve the missing path; AppSet should always find both files |
| Modify legacy `<service>/preprod/` or `<service>/production/` | Out of scope -- those are owned by the legacy setup |
| Use `matchLabels: { role: dplane }` for stateless-only workloads | Use `matchExpressions` `In` on `role` with `["stateless"]` (replace `matchLabels` since the new value is not `dplane`) |
| Mix the BG `applicative_environment` label between primary and BG | Primary uses `<env>`, BG uses `<env>_bg` in queue-filter PromQL |
| Migrate primary without BG (or vice versa) | Always ship primary + BG together |
| Add a `cell` matchExpression to the AppSet | Cell scoping comes from `cluster-values/<cell>/extensions-values.yaml`; only constrain by `environment` (rare exception: `brain-agents` pinned to `cell "0001"`) |

## Reference services

| Service | Variant | Notes |
|---------|---------|-------|
| `hsbackoffice/` | regular | Cleanest single-generator reference; HTTP + ingress + envFrom secrets |
| `internal-tools/` | regular | Even simpler, no ingress |
| `recommendations-events/` | regular | Worker service |
| `hs-event-mediator-gos/` | stateless-only | `role: In [stateless]`; only service deployed exclusively on the stateless cluster role; dev cell `dev-1001` |
| `req-service/` | dovah only | Dovah sidecar + IAM (KMS / SM); dev tier disables Dovah explicitly |
| `smith/`, `candidate-parsing/` | bg | Two-generator BG; no Dovah |
| `enrichment-service/` | bg + dovah | Full reference: BG + Dovah + per-tier `global.dovah` block |
| `brain-agents/` | regular | Multi-generator example pinning preprod/production to `cell "0001"` plus a separate `dev` generator |

## Related

- Confluence user guide: [GitOps: Onboarding a New Service (AppSet from day 1)](https://confluence.workday.com/pages/viewpage.action?pageId=4403857179)
- Skill: `gitops-appset-migration` -- migrate existing per-cell services
- Skill: `create-cell` -- provision a new cell (prereq for `cluster-values/<cell>/extensions-values.yaml`)
- Skill: `gitops-artifactory-migration` -- enabling Artifactory image pulls
- Skill: `al2023-image-migration` -- migrate a service's Dockerfile to WD-approved AL2023 base images from Artifactory
- Skill: `dovah-sidecar` -- Dovah configuration deep dive
- Skill: `alpaca-dovah-onboarding` -- **run this first** for a service new to Alpaca: provisions
  + registers the keystore/truststore (Stage 1) and tracks the Workday CERT authorized-services
  allowlist (Stage 2); this skill only covers Stage 3 (gitops wiring)
- Skill: `alpaca-keystore-onboarding` -- knowledge map for the terragrunt + `alpaca-publisher` mechanics
- Skill: `hs-alpaca` -- Alpaca/Dovah architecture reference
