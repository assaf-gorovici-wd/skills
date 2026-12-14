---
name: devops-oncall-jenkins-controller
description: Oncall triage for the jenkinsControllerPodRestartLooping alert (Jenkins controller pod restarting >3 times in 15 minutes, e.g. jenkins-production-0 in namespace jenkins). Runs a deterministic kubectl/jq script that inspects pod restart state and previous-container logs to classify the root cause into OOMKilled, plugin-install failure, or JCasC (configuration-as-code) parse error, writes findings to disk, then reports the matching remediation. Use when this alert fires, when a Jenkins controller pod is CrashLoopBackOff/restart-looping, or when asked to triage Jenkins controller instability.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-jenkins-controller" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-jenkins-controller/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Jenkins Controller Restart-Loop Oncall — Router

Triage for the `jenkinsControllerPodRestartLooping` alert
(`alertgroup: jenkins-infra-rules`, `severity: critical`, `owner: ops`) — the Jenkins
controller pod (e.g. `jenkins-production-0` in namespace `jenkins` on cluster
`jenkins-production`) has restarted more than 3 times in 15 minutes and cannot stay up
long enough to serve CI/CD traffic.

**Determinism rule:** do not guess the root cause yourself. Every finding comes from
`scripts/jenkins-controller-audit.sh`, which inspects pod status and previous-container
logs with fixed `kubectl`/`jq`/`grep` checks — your job is to run it, read the filtered
output, and map each finding to the matching section of
[references/alert-response.md](references/alert-response.md).

**Not in scope:** Jenkins **job**-level deprecation/hygiene (use `jenkins-job-deprecation-msg`
or `jenkins-confluence-care`) or plugin-version pinning on the separate `jenkins-ng`
cluster (use `jenkins-plugin-compat` in k8s_resources) — this skill is only about
controller pod restart-loop health on `jenkins-production`.

## Inputs

- `CONTEXT` — kube-context for the affected cluster (e.g. resolve from
  `clusters/jenkins-production/jenkins/jenkins-argo-application.yaml`'s
  `spec.destination.server` in k8s_resources, or `kubectl config get-contexts -o name`).
  Defaults to the alert's own scope: cluster `jenkins-production`, namespace `jenkins`.
- Alert labels (from the firing alert, all useful for confirming scope): `pod`
  (e.g. `jenkins-production-0`), `namespace` (`jenkins`), `cluster` (`jenkins-production`),
  `cell` (`0000`), `region`/`awsRegion` (`us-east-1`).

## Step 1 — Run the deterministic audit

```bash
mkdir -p /tmp/jenkins-controller-health
bash skills/platform-cloud/devops-oncall-jenkins-controller/scripts/jenkins-controller-audit.sh \
  --context "$CONTEXT" \
  --output "/tmp/jenkins-controller-health/findings.json"
  # optional overrides: --namespace jenkins --label-selector app.kubernetes.io/component=jenkins-controller --container jenkins
```

This queries pods matching the label selector in the target namespace and, for any
container with `restartCount > 3`, classifies the crash by inspecting
`lastState.terminated.reason` and `kubectl logs --previous`:

| Check | Root cause tag |
|---|---|
| `lastState.terminated.reason == "OOMKilled"` | `oom_kill` |
| Previous logs match `AggregatePluginPrerequisitesNotMetException` / `VersionCompatibilityException` / `Failed to install plugin` / `Failed to load plugin` | `plugin_failure` |
| Previous logs match `ConfiguratorException` / `configuration-as-code` / `casc` | `jcasc_error` |
| None of the above matched | `unknown` — needs manual `describe`/`logs --previous` |
| `kubectl` error or zero pods found | reported as its own P0 finding (cluster/observability issue) |

All findings are tagged `P0` — this alert always means CI/CD is fully blocked on the
cluster while it's firing (per the alert's own description).

## Step 2 — Read findings (small enough to load directly)

Given the single-alert, single-pod scope here, read the JSON directly rather than
running a separate disk-level filter step (unlike the larger `devops-oncall-argo-apps-health`
orchestration, which fans out across many clusters):

```bash
jq '.findings[] | {object, reason, root_cause, evidence}' /tmp/jenkins-controller-health/findings.json
```

## Step 3 — Map each finding to remediation

For each finding's `root_cause`, jump to the matching section in
[references/alert-response.md](references/alert-response.md):

- `oom_kill` → [OOMKill](references/alert-response.md#oomkill) — raise
  `jenkins.controller.resources.limits.memory` in
  `clusters/jenkins-production/jenkins/helm/values.yaml` (k8s_resources) or trim
  plugin/JVM footprint.
- `plugin_failure` → [Plugin install failure](references/alert-response.md#plugin-install-failure) —
  pin the incompatible (transitive) plugin version under `installPlugins` in the same
  values.yaml.
- `jcasc_error` → [JCasC parse error](references/alert-response.md#jcasc-parse-error) —
  fix/revert the offending `jenkins.controller.JCasC.configScripts` block; check for an
  unresolved secret placeholder.
- `unknown` → [Unclassified](references/alert-response.md#unclassified) — manual
  `describe`/`logs --previous`/PVC-health triage.

Cite the `object`, `reason`, and `evidence` fields verbatim from `findings.json` in the
final report — do not editorialize beyond what the evidence supports.

## Step 4 — Report

Produce a short report: pod name, restart count context, matched root-cause category,
the exact remediation steps from `references/alert-response.md`, and whether a fix was
already applied (e.g. a values.yaml commit) or is still pending. If the alert is a
recurring restart with **no** matched category after two consecutive runs of this
skill, escalate per the
[Jenkins Operations Runbook](https://confluence.workday.com/display/HSINFRA/Jenkins+Operations+Runbook#jenkinsControllerPodRestartLooping).

## Detection reference (from the alert's PromQL)

```
sum by (pod, container, namespace, cluster, cell, region) (
  increase(kube_pod_container_status_restarts_total{namespace=~"jenkins.*"}[15m])
) > 3
```

`for: 5m`, `interval: 1m`, group `jenkins-infra-rules`. Defined in
`infra-references/jenkins/helm/templates/prometheusRule.yaml` (k8s_resources), rendered
from `infra-references/jenkins/helm/values.yaml`'s `prometheusRule.groups.jenkins-infra-rules.rules.jenkinsControllerPodRestartLooping`.
Grafana dashboard: `https://grafana.cplane.omcomcom.com/d/jenkins/jenkins-overview?var-cluster=jenkins-production&var-namespace=jenkins`.

## Scripts

| Script | Purpose |
|---|---|
| `scripts/jenkins-controller-audit.sh` | Deterministic restart-loop root-cause audit (OOMKilled vs plugin failure vs JCasC error) for one context/namespace; writes JSON findings. |
