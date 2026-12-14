# Jenkins Controller Restart-Loop — Response Reference

Covers the three root-cause categories the alert's own troubleshooting hint calls out
for `jenkinsControllerPodRestartLooping` (`sum(increase(kube_pod_container_status_restarts_total{namespace=~"jenkins.*"}[15m])) > 3`,
`for: 5m`, severity `critical`, owner `ops`, alertgroup `jenkins-infra-rules`).

Deployment reference (production `jenkins-production` cluster, cell `0000`, us-east-1):
- ArgoCD `Application`: `clusters/jenkins-production/jenkins/jenkins-argo-application.yaml` (k8s_resources)
- Chart source: `infra-references/jenkins/helm` (official `jenkins/jenkins` chart)
- Values (resources, `installPlugins`, JCasC `configScripts`): `clusters/jenkins-production/jenkins/helm/values.yaml`
- Namespace: `jenkins`; StatefulSet/pod: `jenkins-production` / `jenkins-production-0`

## OOMKill

**Signal:** `lastState.terminated.reason == "OOMKilled"` on the `jenkins` container.

**Why it happens:** The controller JVM heap plus plugin footprint exceeds
`jenkins.controller.resources.limits.memory` (currently `12Gi`, request `8Gi` in
`clusters/jenkins-production/jenkins/helm/values.yaml`). Common triggers: a new plugin
with a large in-memory cache, a spike in concurrent pipeline/build-queue size, or a
Groovy script/job holding references that prevent GC.

**Remediation:**
1. Confirm via `kubectl --context <ctx> -n jenkins describe pod jenkins-production-0`
   (look for `OOMKilled` in the last termination state) and cross-check the companion
   `jenkinsControllerMemoryNearLimit` warning alert if it fired first.
2. Short-term: raise `jenkins.controller.resources.limits.memory` (and `requests`) in
   `clusters/jenkins-production/jenkins/helm/values.yaml`, commit, let ArgoCD sync.
3. Longer-term: check `jobConfigHistory` / recently added plugins for memory-heavy
   changes; consider `-XX:+UseG1GC` tuning or trimming plugin footprint (see the
   `jenkinsControllerMemoryNearLimit` rule's own hint in
   `infra-references/jenkins/helm/templates/prometheusRule.yaml`).

## Plugin install failure

**Signal:** Previous-container logs contain `AggregatePluginPrerequisitesNotMetException`,
`VersionCompatibilityException`, `Failed to install plugin`, or `Failed to load plugin`.

**Why it happens:** `installLatestPlugins: false` and `installPlugins` is a pinned list
in `clusters/jenkins-production/jenkins/helm/values.yaml` — but a *transitive*
dependency of a pinned plugin can still resolve to a version that requires a newer
Jenkins core than the pinned `controller.tag` (currently `2.332.4-jdk11`), or a plugin
entry itself can reference an incompatible/removed version after a values.yaml edit.

**Remediation:**
1. `kubectl --context <ctx> -n jenkins logs jenkins-production-0 -c jenkins --previous`
   and extract the plugin name + required-vs-installed Jenkins version from the
   `Plugin prerequisite not met:` / `VersionCompatibilityException` line.
2. Pin the offending (transitive) plugin to a compatible version by adding/editing an
   entry under `installPlugins` in
   `clusters/jenkins-production/jenkins/helm/values.yaml`. This is the same fix pattern
   as the `jenkins-plugin-compat` skill (k8s_resources) uses for the separate
   `jenkins-ng` cluster/namespace — same technique, different cluster/values file here.
3. Commit and push; ArgoCD syncs `jenkins-production` Application; verify the pod
   reaches `Running` with `kubectl get pods -w`.
4. If the failure was introduced by a very recent `installPlugins` edit, reverting that
   commit is the fastest mitigation while a proper pin is worked out.

## JCasC (configuration-as-code) parse error

**Signal:** Previous-container logs contain `ConfiguratorException`,
`configuration-as-code`, or a `casc`-related error during startup.

**Why it happens:** `jenkins.controller.JCasC.configScripts` in
`clusters/jenkins-production/jenkins/helm/values.yaml` defines several YAML blocks
(`credentails`, `global-env`, `global-lib`) rendered through Helm templating (e.g.
`{{ .Values.env.mail_user_name }}`) before being fed to the JCasC plugin. A syntax
error, an unresolved secret placeholder (`${jenkins_slack_token}` etc.), or a schema
mismatch against the currently pinned `configuration-as-code` plugin version
(`configuration-as-code:1.55`) causes the plugin to reject the config at startup,
crashing the controller before it can serve traffic.

**Remediation:**
1. `kubectl --context <ctx> -n jenkins logs jenkins-production-0 -c jenkins --previous`
   and extract the exact `ConfiguratorException`/YAML-path error line.
2. Diff the current `jenkins.controller.JCasC.configScripts` block in
   `clusters/jenkins-production/jenkins/helm/values.yaml` against the last known-good
   commit (`git log -p -- clusters/jenkins-production/jenkins/helm/values.yaml`); revert
   or fix the offending block (check YAML indentation, Helm template variables, and
   secret placeholder names against `${...}` conventions used elsewhere in the file).
3. If a secret placeholder is unresolved, verify the corresponding
   External Secret / secret key still exists (`clusters/jenkins-production/external-secrets/`).
4. Commit and push; ArgoCD syncs; verify with `kubectl get pods -w` and
   `kubectl logs -f jenkins-production-0 -c jenkins` for a clean JCasC apply message.

## Unclassified

If the audit script's grep patterns for plugin/JCasC don't match and
`lastState.terminated.reason != OOMKilled`, escalate manually:

1. `kubectl --context <ctx> -n jenkins describe pod jenkins-production-0`
2. `kubectl --context <ctx> -n jenkins logs jenkins-production-0 -c jenkins --previous`
3. Check the PVC (`jenkins-production-snapshot`) is healthy/mounted — a stuck or
   corrupted `$JENKINS_HOME` can also cause repeated crashes unrelated to the three
   known categories.
4. If still unresolved, open/update a ticket referencing the
   [Jenkins Operations Runbook](https://confluence.workday.com/display/HSINFRA/Jenkins+Operations+Runbook#jenkinsControllerPodRestartLooping)
   and loop in `owner: ops`.

## Related skills (job-level hygiene, not controller infra)

- `jenkins-confluence-care` and `jenkins-job-deprecation-msg` (platform-cloud) cover
  Jenkins **job** deprecation/hygiene and Confluence documentation — no overlap with
  controller pod health.
- `jenkins-plugin-compat` (k8s_resources `.cursor/skills/`) covers the same
  plugin-prerequisite-mismatch failure mode, but scoped to the separate `jenkins-ng`
  cluster/namespace (`clusters/cplane-production/jenkins-ng/`). Use its diagnosis
  script as a reference pattern if you need a deeper plugin-version dependency trace.
