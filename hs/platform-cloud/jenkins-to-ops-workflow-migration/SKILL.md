---
name: jenkins-to-ops-workflow-migration
scope: platform-cloud
description: >-
  Migrate a HiredScore Jenkins job to an Argo Workflow in the ops-workflows
  repo. Given a Jenkins job URL, fetches the job definition across all Jenkins
  servers (jenkins-ng/US, EU preprod, EU production, dev) to determine
  repo/branch, scheduler type (cron vs manual), and target environments; finds
  or creates a Jira migration ticket; then orchestrates scaffolding
  workflows/<job> (Chart.yaml, CronWorkflow, dev-values, ops-wf-toolbox/AL2023
  images), disabling the Jenkins agent, applying the ApplicationSet with manual
  gates, and triggering/validating runs via Groundcover logs. Use when the user
  wants to migrate a Jenkins job or pipeline to Argo Workflows, convert Jenkins
  to ops-workflows, or mentions Jenkins-to-Argo migration.
---

# Jenkins -> OPS Workflow Migration

Orchestrates migrating a single **Jenkins job** into an **Argo Workflow** in the
[`ops-workflows`](https://github.com/hiredscore/ops-workflows) repo. The skill
gathers where and how the Jenkins job runs, tracks the work in Jira, and drives
the migration through gated subagent steps.

**Tracking / PR prefix:** All Cursor PRs and branches created by this skill use
the Jira prefix **`HSDEV-48283`** unless the user provides a different umbrella
ticket. Per-migration work is tracked under the `<Jira ID>` resolved in Input (b).

> **Complements, does not replace:** For scaffolding a brand-new workflow via the
> Capybara wizard use `new-argoworkflow`; for ECR->Artifactory of an existing
> workflow use `ops-workflows-migration`. For batch deprecation banners and
> disabling Jenkins jobs use `jenkins-job-deprecation-msg`. This skill is
> specifically Jenkins-job -> Argo-Workflow conversion.

Always load the ops-workflows authoring rules before editing workflow files:
`.agent/argo-workflows.mdc`, `.agent/helm-embedding.mdc`,
`.agent/argocd-applicationset.mdc`, `.agent/conventions-validation.mdc`,
`.agent/wd-approved-os-images.mdc`.

---

## Inputs

### (a) Jenkins job URL

Run the bundled fetcher to gather the job definition and where it runs. The
hs-ai-knowledge repo pins Python >=3.13, so run with `--no-project`:

```bash
source  ~/.myzshrc
cd skills/platform-cloud/jenkins-to-ops-workflow-migration/scripts
uv run --no-project --with requests --python 3.12 \
  python fetch_jenkins_job.py "<jenkins job url>"
# or: ... python fetch_jenkins_job.py --server jenkins-ng --job "<job name>"
```

The JSON output provides:

- `repo`, `repo_url`, `branch`, `jenkinsfile_path`, `jenkinsfile_url`
- `scheduler_type` (`cron` or `manual`) and `cron_specs`
- `parameters` (name / type / default / choices)
- `environments[]` — per-server `present` / `reachable` / `has_token`, mapped to
  HiredScore cells (see table below)

Requires per-server tokens in the environment: `HIREDSCORE_JENKINS_NG_TOKEN`,
`HIREDSCORE_JENKINS_EU_PREPROD_TOKEN`, `HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN`,
`HIREDSCORE_JENKINS_US_PREPROD_TOKEN`, `HIREDSCORE_JENKINS_US_PRODUCTION_TOKEN`,
`HIREDSCORE_JENKINS_US_WEST_DEV_TOKEN`. Servers without a token are reported, not
fatal.

**Environment mapping (Jenkins server -> HiredScore environments):**

| Jenkins host | Environments |
|---|---|
| `jenkins-ng.cplane.omcomcom.com` | legacy + US cells (preprod/production) |
| `jenkins.eu-central-1.preprod.cplane.omcomcom.com` | EU preprod cells (incl. stateless) |
| `jenkins.eu-central-1.production.cplane.omcomcom.com` | EU production cells (incl. stateless) |
| `jenkins.us-west-2.dev.cplane.omcomcom.com` | dev cells (incl. stateless) |

### (b) Jira ticket

Search Jira (via the `user-jira` MCP) for a ticket by the Jenkins job name:

- **Found** -> reuse it. Store its key as `<Jira ID>`.
- **Not found** -> create one: `Title: Migrate <jenkins job> to argo workflow`.
  Store the new key as `<Jira ID>`.

`<Jira ID>` is used for the ops-workflows migration branch and per-repo PR
branches below.

---

## Steps

Use subagents for Preparation, Step 1, and Step 3. Steps 2 and 4 are manual
gates driven by the **AskQuestion** tool. Do not skip a gate.

### Preparation (subagent)
0. Prepare worktree folder: `mkdir -p ~/hiredscore/worktrees`
1. From the Jenkins job definition (fetcher output) read the Jenkinsfile and get
   `repo` / `branch`.
2. Record `<Job scheduler Type>` = `scheduler_type` (`cron` | `manual`).
3. Record `<Environments>` = the servers where the job is `present` (use the
   mapping table). Note whether **dev** is included.
4. Clone the source repo to a worktree:
   `git -C <repo clone> worktree add ~/hiredscore/worktrees/<repo>-<branch> <branch>`
   (or clone fresh into that path if no local clone exists).
5. In `ops-workflows`, create a worktree branch off `master`:
   `git -C <ops-workflows> worktree add ~/hiredscore/worktrees/ops-workflows-<Jira ID>-<job> -b <Jira ID>-<jenkins job> origin/master`

Sanitize `<jenkins job>` for the branch/dir: lowercase, non-alphanumerics -> `-`.

### Auditing Implicit Jenkins Setup (subagent)

Argo Workflow pods start from a bare container image — they get **none** of the
implicit environment setup a Jenkins agent pod template / init script provides
(repo clones, env var exports, credential wiring). Missing this is a **silent**
failure mode: the code degrades to a broken default instead of crashing, so the
workflow can look "successful" (or fail much later, far from the real cause).

**Case study — [HSDEV-48364 / ops-workflows#2898](https://github.com/HiredScore/ops-workflows/pull/2898):**
`create-sso-settings` was migrated with only the `HSAccountSettings` git artifact
mounted (matching the Jenkinsfile's checkout step), but the Jenkins agent
(`python-gimme-3.12` shared-library agent) also silently ran
[`ops/scripts/jenkins_python_job_init.sh`](https://github.com/HiredScore/ops/blob/master/scripts/jenkins_python_job_init.sh),
which clones `HSConfiguration` to `$HS_CONFIGURATION_FOLDER`. Without that clone
in Argo:

1. `hs_gimme.env_config` fails to `import config_loader` and logs an
   easy-to-miss warning, then falls back to a no-op `hs_config()` that always
   returns `None`:
   ```
   .../hs_gimme/env_config.py:24: UserWarning: Could not import config_loader, make sure HSConfiguration is cloned
   ```
2. `hs_gimme/db_facade/redis/factory.py`'s `get_redis_url()` resolves the
   `conf_serve` Redis connection via
   `hs_config('redis_connection_conf_serve', environment)` — since that call now
   always returns `None`, it silently falls back to `DEFAULT_REDIS_CONNECTION`
   (`redis://localhost:6379/`) instead of raising.
3. The workflow only fails much later, far from the real cause:
   ```
   redis.exceptions.ConnectionError: Error 111 connecting to localhost:6379. Connection refused.
   ```

The fix mounted `HSConfiguration` as a second git input artifact and set
`HS_CONFIGURATION_FOLDER` to its mount path — see
`workflows/create-sso-settings/helm/values.yaml`.

**Required workflow — perform this for every migrated job, before writing
`values.yaml`:**

1. **Check the `Jenkinsfile`** to see which agent template (pod template /
   shared-library agent, e.g. `python-gimme-3.12`) is invoked
   (`agent { label ... }` / `podTemplate(...)`).
2. **Read and simulate the agent's init script(s)** (e.g.
   `jenkins_python_job_init.sh` for `python-gimme-3.12`) line by line, as if you
   were the shell running it. For each line, ask "what implicit state does this
   leave behind that the job's Python/shell code later depends on?" Capture
   every:
   - `git clone` / `git checkout` of a repo not already checked out by the
     Jenkinsfile itself (e.g. `HSConfiguration` cloned to
     `$HS_CONFIGURATION_FOLDER` / `~/HSConfiguration`).
   - Exported/defaulted environment variable (`: "${VAR:=default}"`,
     `export VAR=...`) that downstream code reads.
3. **Translate each implicit clone into an explicit git input artifact** in the
   workflow's `helm/values.yaml`, mirroring the existing artifact block pattern
   (same `sshPrivateKeySecret`, `singleBranch`, `depth: 1`):

   ```yaml
   - name: sync_hs_configuration
     path: /opt/HSConfiguration
     mode: 0775
     recurseMode: true
     git:
       repo: ssh://git@github.com/HiredScore/HSConfiguration.git
       branch: "master"
       singleBranch: true
       depth: 1
       sshPrivateKeySecret:
         name: git-ssh
         key: ssh-privatekey-github-robot
   ```

4. **Map every implicit env var to its new artifact mount path** in the
   container/script `env:` block, e.g.:

   ```yaml
   env:
     - name: HS_CONFIGURATION_FOLDER
       value: "/opt/HSConfiguration"
   ```

   See `workflows/brain-company-db-update/helm/values.yaml` for another
   workflow that already does this correctly.

**Known implicit setups by agent template** (extend this as you audit new
agent templates — treat any Jenkins shared-library / pod-template init script
as a candidate source of implicit clones or env vars, not just this one):

| Jenkins agent / shared lib | Init script | Implicit clone | Env var to set |
|---|---|---|---|
| `python-gimme-3.12` (and other `python-gimme-*`) | `ops/scripts/jenkins_python_job_init.sh` | `HSConfiguration` -> `$HS_CONFIGURATION_FOLDER` (default `~/HSConfiguration`) | `HS_CONFIGURATION_FOLDER` |

**Smell test before declaring the migration done:**

- Grep the workflow's Step 4 pod logs (Groundcover) for `UserWarning` /
  `Could not import config_loader` / any `"make sure ... is cloned"` message —
  these indicate a missing implicit clone that degraded silently instead of
  failing loudly.
- Never treat a run as green solely because it didn't crash; a run that
  silently uses `localhost` defaults, empty config, or `None` values can still
  exit `0` on some code paths.

### Step 1 (subagent): build the workflow

Work in `workflows/<jenkins job name>/` on the ops-workflows worktree branch
`<Jira ID>-<jenkins job>`. Go over the Jenkinsfile and migrate its stages into
WorkflowTemplate steps. Before writing `values.yaml`, complete **Auditing
Implicit Jenkins Setup** above for this job's agent template.

**a. Scheduler**

- If `<Job scheduler Type> == cron`, enable the CronWorkflow in
  `workflows/<jenkins job name>/helm/values.yaml`:

  ```yaml
  cronWorkflow:
    enabled: true
  ```

  Set the schedule from `cron_specs` (convert Jenkins cron to standard 5-field
  cron; strip Jenkins `H` hashing to a fixed minute/hour).

- If **dev** is in `<Environments>`, add a `dev` generator in
  `workflows/<jenkins job name>/argo-application-set.yaml` and create
  `workflows/<jenkins job name>/dev-values.yaml` with the image and
  parameter overrides for dev (dev registry
  `docker-release-artifactory.workday.com/hiredscore/...`).

  New AppSets use this 3-file `valueFiles` order (Helm last-wins). Count of
  `../` on the cluster-values line MUST equal `spec.source.path` segments
  (`workflows/<name>/helm` → 3; nested `workflows/platform-cloud/<name>/helm`
  → 4):

  ```yaml
          ignoreMissingValueFiles: true
          valueFiles:
            - ../../../cluster-values/{{.name}}/extensions-values.yaml
            - ../{{.metadata.labels.environment}}-values.yaml
            - "../{{.name}}/values.yaml"
  ```

  Env overlays live at `<env>-values.yaml` (`preprod-values.yaml`,
  `production-values.yaml`, `dev-values.yaml`). Legacy QA/DE hardening lives
  in per-cell files (`services-qa/values.yaml`,
  `services-production-de/values.yaml`) because the cluster `environment`
  label is `legacy`, not `production_qa`. Do not create `legacy-values.yaml`.

**b. Chart.yaml** — create `workflows/<jenkins job name>/helm/Chart.yaml` with the
**latest** chart versions. Confirm first:

```bash
helm search repo hiredscore/extensions --versions
helm search repo hiredscore/workflows  --versions
```

Depend on `extensions` (alias `hiredscore`) and `workflows` (alias `hiredscore`).
`workflows.serviceAccountName` must equal `extensions.serviceAccount.name`.

**c. AWS CLI / shell utility steps** — in `helm/values.yaml`, use the toolbox
image:

```yaml
        container:
          image: '{{workflow.parameters.image_registry_host}}/hiredscore/devops/ops-wf-toolbox:master'
```

Keep `ops-wf-toolbox` on `:master` (per `wd-approved-os-images`).

**d. Python steps** — use a WD-approved AL2023 base, e.g.
`docker-images-release.wdpipeline.com/hiredscore/python-*-agent-al2023:master`.

**e. Email -> Slack notifications** — if the Jenkinsfile calls
`sendEmail('FAILED', 'ops@hiredscore.com')` (or an equivalent failure-email call
targeting `ops@hiredscore.com`), it means: on failure, notify the **`#ops`**
Slack channel (**Channel ID: `C02LCCZPU`**). Translate it into a step that calls
the ops-workflows cluster-scoped `slack-notification-template`
(`cluster-workflow-templates/slack-notification/slack-notification.yaml`,
entrypoint `send-slack-notification`), wired as an exit-handler / failure-path
step (see `workflows/ps-client-offboarding/helm/templates/wft-offboard-account-slack-workflow-exit.yaml`
for the pattern), e.g.:

```yaml
- name: notify-ops-on-failure
  when: "{{workflow.status}} != 'Succeeded'"
  templateRef:
    name: slack-notification-template
    template: send-slack-notification
    clusterScope: true
  arguments:
    parameters:
      - name: channel_id
        value: "C02LCCZPU"
      - name: message
        value: "*<jenkins job>* failed. See the Argo UI for details."
```

`channel_id` takes precedence over `user_email` / `channel_name` in that
template; `hsbot` must already be a member of `#ops` (it is, by convention, for
this channel). This is a general pattern — apply the same Jenkins
`sendEmail(...)` -> `slack-notification-template` translation whenever a
Jenkinsfile's email notification target is known to map to a Slack channel.

**If (and only if) a NEW image is required**, create these PRs (branch prefix
`HSDEV-48283`, e.g. `HSDEV-48283-<jenkins job>`):

1. **`<repo>`** — add a `Dockerfile` (e.g. `ops/Dockerfile`).
2. **`cicd`** — add the image metadata for CI.
3. After PR (2) merges — trigger ECR repo creation.
4. Trigger a build:
   `git commit --allow-empty -m "[build][force-build] manual trigger"`.

**f. Disable the Jenkins job agent (AskQuestion)** — ask whether to open a PR to
`<repo>` that disables the Jenkins job agent so it no longer runs on the agent we
will reuse for the Argo workflow:

| Answer | Action |
|---|---|
| **Yes** | Create the PR for the default agent (Dev => QA => preprod agent) |
| **SKIP** | No PR needed |
| **Change Agent** | Ask which agent/environment(s) from `<Environments>`, then PR accordingly |

Track this PR; it is gated for merge in Step 2 / the post-Step-2 gate.

**g. Enforce templating variables** — every `WorkflowTemplate` /
`CronWorkflow` must expose its key `arguments.parameters` on
`workflowMetadata.labels` using the `{{ workflow.parameters.PARAMETER_NAME }}`
syntax, so runs are filterable/traceable in the Argo UI and via `kubectl`
without opening each run:

```yaml
workflowMetadata:
  labels:
    account-id: "{{ workflow.parameters.account_id }}"
    mode: "{{ workflow.parameters.mode }}"
```

- `{{ workflow.parameters.PARAMETER_NAME }}` dynamically injects the parameter
  value provided at submission time — always reference the parameter by its
  exact `arguments.parameters[].name`.
- **Label key naming:** Kubernetes label keys don't allow underscores in the
  optional `prefix/` portion but **do** allow them in the name portion
  (`[A-Za-z0-9]([-A-Za-z0-9_.]*[A-Za-z0-9])?`). So a bare key with no
  prefix/domain — e.g. `account_id` — is a valid label key; you don't have to
  rewrite it to `account-id`. This is the same pattern already used for the
  `hiredscore_cell` / `hiredscore_environment` parameters elsewhere in
  `ops-workflows`. Prefer matching the parameter's own name (underscore or
  hyphen) verbatim as the label key rather than silently converting case.

**h. Secrets Manager IAM permissions** — check whether the Jenkins job / migrated
Argo Workflow performs **secret discovery**: resolves secrets by name at
runtime, or reads secrets outside its own cell (shared infra, cross-cell,
linked-tenant credentials). A cell-only, statically-named secret read can keep
the narrow single-ARN form; secret discovery needs the full multi-scope list.

In the workflow's `helm/values.yaml`, under `extensions.aws.iam.policies[]`,
the discovery statement's single `Resource` string:

```json
"Resource": "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/{{ .Values.global.hiredscore.cell }}/*"
```

becomes the multi-scope list:

```json
"Resource": [
  "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/{{ .Values.global.hiredscore.cell }}/*",
  "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/0000/*",
  "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/shared/*",
  "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/shared-network/*",
  "arn:aws:secretsmanager:{{ .Values.aws.region }}:{{ .Values.aws.accountId }}:secret:{{ .Values.global.hiredscore.environment }}/linked/{{ .Values.global.hiredscore.cell }}/*"
]
```

- Each line scopes a different secret namespace: the job's own cell, the
  `0000` core cell, `shared`, `shared-network`, and `linked/<cell>` (linked
  tenant credentials). Keep the existing actions (`GetSecretValue`,
  `DescribeSecret`, `GetResourcePolicy`, `ListSecretVersionIds`) on that
  statement — `secretsmanager:ListSecrets` / `BatchGetSecretValue` stay on the
  separate `"Resource": ["*"]` statement since they aren't resource-scopable.
- Live example: `workflows/api-hub-mtls-onboarding/helm/values.yaml`, policy
  `hs-service-discovery-secret-manager` (statement
  `HsServiceDiscoveryAccess1`).
- Failure symptom if this is missed: `AccessDeniedException` on
  `secretsmanager:GetSecretValue` for a secret outside the job's own cell.

Validate before finishing Step 1:

```bash
helm lint    workflows/<jenkins job name>/helm
helm template <release> workflows/<jenkins job name>/helm -f workflows/<jenkins job name>/helm/values.yaml
conftest test --policy .github/rules/ workflows/<jenkins job name>/argo-application-set.yaml
```

### Step 2 (manual gates: AskQuestion)

**a. Kubernetes context** — list contexts and ask which to use:

```bash
kubectl config get-contexts -o name
```

Present the list via AskQuestion; store the choice as `<CONTEXT>`.

**b. Apply the AppSet** — ask whether to apply:

```bash
kubectl --context <CONTEXT> apply -f workflows/<jenkins job>/argo-application.yaml
```

Options: **Yes** / **Hold** / **Change context** (re-run 2a).

**c. Disable-agent PR gate** — ask what to do with the disable-agent PR from
Step 1e:

| Answer | Action |
|---|---|
| **Yes, merge (automatically)** | Merge the PR now |
| **Yes, wait for approvals** | Request review; wait for approvals, then merge |
| **Hold** | Leave the PR open, continue |
| **SKIP** | No action (e.g. it was skipped in Step 1e) |

### Step 3 (subagent): apply

1. Apply the AppSet to `<CONTEXT>` (the command confirmed in Step 2b).
2. Validate it applied without errors: the ApplicationSet and generated
   Application(s) exist and are not `Error`/`Degraded`:

   ```bash
   kubectl --context <CONTEXT> -n argocd get applicationset wf-<jenkins job>
   kubectl --context <CONTEXT> -n argocd get applications -l ... -o wide
   ```

   Surface any sync/render errors.

### Step 4 (AskQuestion: trigger)

Ask whether to **Trigger** the Ops Workflow: **Yes** / **Manual** / **Skip**.

If **Yes**:

1. Trigger the workflow (Argo Workflows UI, `argo submit`, or the
   `hs-trigger-cell-events` skill for cell-scoped runs).
2. Use the **Groundcover MCP** to gather logs for the runs (query the workflow
   pods / namespace; follow the `groundcover-mcp-backend` skill for backend
   selection).
3. On errors: fix in the PR, commit & push, wait ~5 minutes for ArgoCD to sync,
   then recheck logs. Repeat until the run is green.

---

## Quick Reference

- **New workflow conventions** (serviceAccount match, `goTemplateOptions:
  ["missingkey=error"]`, `preserveResourcesOnDeletion: false`, `syncOptions`
  `ApplyOutOfSyncOnly=true` + `CreateNamespace=true`, pinned images, `podGC` +
  `ttlStrategy`, `runAsUser: 10001`, `activeDeadlineSeconds`): see
  `new-argoworkflow` and the ops-workflows `.agent/` rules.
- **Values layering** (`helm.valueFiles` order, last wins):
  `../../../cluster-values/{{.name}}/extensions-values.yaml` (depth = `source.path`
  segments), then `../{{.metadata.labels.environment}}-values.yaml` (env overlay),
  then `../{{.name}}/values.yaml` (per-cell; required for legacy `services-*`).
- **Registries:** default/release -> `docker-images-release.wdpipeline.com/hiredscore/`;
  dev overlays -> `docker-release-artifactory.workday.com/hiredscore/`. Never use
  `docker-public-artifactory.workday.com` as a direct image ref; never drop the
  `hiredscore/` namespace.
- **Images:** keep `ops-wf-toolbox` on `:master`; never invent a tag — STOP and
  report if unsure (`wd-approved-os-images`).
- **Email -> Slack:** `sendEmail('FAILED', 'ops@hiredscore.com')` in a
  Jenkinsfile means notify Slack `#ops` (Channel ID `C02LCCZPU`) on failure via
  the `slack-notification-template` ClusterWorkflowTemplate — see Step 1e.
- **Implicit Jenkins setup:** always simulate the agent's init script (e.g.
  `python-gimme-3.12`'s `jenkins_python_job_init.sh` cloning `HSConfiguration`)
  and translate every implicit git clone / env var into an explicit artifact +
  `env:` entry — see **Auditing Implicit Jenkins Setup**. Missing this caused a
  silent Redis-localhost-fallback incident
  ([ops-workflows#2898](https://github.com/HiredScore/ops-workflows/pull/2898)).
- **Templating variables:** mirror key `arguments.parameters` onto
  `workflowMetadata.labels` with `{{ workflow.parameters.PARAMETER_NAME }}`
  (e.g. `account-id: "{{ workflow.parameters.account_id }}"`). Bare
  underscored keys like `account_id` are valid Kubernetes label keys (no
  prefix/domain portion) — see Step 1g.
- **Secrets Manager IAM:** jobs that do secret discovery (resolve secrets by
  name at runtime, or read outside their own cell) need the full multi-scope
  `Resource` list (own cell, `0000`, `shared`, `shared-network`,
  `linked/<cell>`), not the single cell-scoped ARN — see Step 1h.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/fetch_jenkins_job.py` | Fetch a job's repo/branch/Jenkinsfile, scheduler type, parameters, and per-server environment presence. |
| `scripts/jenkins_client.py` | Self-contained Jenkins REST client + config.xml parsers + server registry (imported by the fetcher). |

Run with `uv run --no-project --with requests --python 3.12 python <script>`.
