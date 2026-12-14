---
name: devops-oncall-wiz-sensor
description: Oncall health check for the Wiz security-sensor DaemonSet's node coverage on EKS clusters, reproducing the WizSensorMissingOnNode PromQL rule (Ready node with no Running wiz-sensor-* pod for 30m+) via deterministic kubectl/jq scripts that write JSON findings to /tmp/wiz-sensor-health/<cluster>/, then filter on disk before loading only P0/P1 findings into context. Use when investigating or triaging a WizSensorMissingOnNode alert, checking Wiz security sensor coverage across nodes/clusters, or asked to verify the wiz-sensor DaemonSet is running on every node in a region or cluster list.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-wiz-sensor" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-wiz-sensor/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Wiz Security Sensor Coverage Oncall — Router

You are triaging the `WizSensorMissingOnNode` alert class: an EKS node that
has been `Ready` for 30+ minutes with no `Running` `wiz-sensor-*` pod on it
(security-agent coverage gap, not a functional-availability incident).
Protect your own context window and never guess a root cause — every
finding must trace back to a JSON object written by a deterministic
kubectl/jq script, not model inference.

## Background (what this alert detects)

The production PromQL rule (source of truth:
`k8s_resources/infra-references/wiz-sensor/helm/values.yaml`,
`prometheusRule.groups.wiz-sensor.rules.WizSensorMissingOnNode`) is:

```promql
kube_node_status_condition{condition="Ready", status="true"} == 1
unless on (cluster, node)
(
  kube_pod_info{namespace="wiz-sensor", pod=~"wiz-sensor-.*"}
  and on (cluster, namespace, pod)
  kube_pod_status_phase{phase="Running"} == 1
)
```

`for: 30m`, `severity: critical`, `owner: ops`, `alertgroup: wiz-sensor.rules`.
The `scripts/` in this skill reproduce the same set-difference logic
directly against a live cluster via `kubectl`, so you can triage without
depending on the observability pipeline being queryable.

## Inputs

Accept one of:
- `REGION` — e.g. `us-east-1`, `eu-central-1`. Resolves to matching contexts.
- `CLUSTERS` — space-separated list of context substrings, e.g.
  `"production-0002 preprod-shared-network"`.
- Neither — defaults to **all** contexts found in the local kubeconfig.

Unlike ArgoCD-focused oncall skills, the wiz-sensor DaemonSet runs on
**every** cluster targeted by the `wiz-sensor` ApplicationSet — cplane
clusters, dplane cell clusters, `shared-network` clusters, and legacy
`services-*` clusters alike (see `references/remediation.md` for the exact
ApplicationSet selector). Do not filter to `cplane` contexts here.

## Step 1 — Workspace and scoping setup

Resolve target contexts:

```bash
bash skills/platform-cloud/devops-oncall-wiz-sensor/scripts/resolve-clusters.sh \
  --region "$REGION"        # or: --clusters "$CLUSTERS"   (omit both for "all contexts")
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/wiz-sensor-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently, and record the mapping
`CTX_SLUG -> CTX` so the final report can show the real context name.

## Step 2 — Coverage check per cluster

For each resolved context, run the coverage script directly — it is
self-contained and safe to run in parallel across contexts (it only reads
from the cluster and writes to a distinct file per context):

```bash
bash skills/platform-cloud/devops-oncall-wiz-sensor/scripts/check-wiz-sensor-coverage.sh \
  "$CTX" "/tmp/wiz-sensor-health/${CTX_SLUG}/findings.json"
```

This script:
1. Lists `Ready` nodes (`kubectl get nodes`).
2. Lists `Running` `wiz-sensor-*` pods in the `wiz-sensor` namespace and maps
   them to node names.
3. Computes the node set difference (mirroring the PromQL `unless on
   (cluster, node)` clause).
4. For every gap node, fetches its taints and any (non-Running) wiz-sensor
   pod object present, then classifies:
   - **P0** — the `wiz-sensor` DaemonSet object itself is missing from the
     namespace, or has `numberMisscheduled > 0` (deployment-level failure).
   - **P1** — node is `Ready`, no wiz-sensor pod object exists on it at all
     (true scheduling gap — matches the alert's fired condition).
   - **P2** — a wiz-sensor pod object exists on the node but isn't
     `Running` (e.g. `ImagePullBackOff`, `CrashLoopBackOff`, `Pending`) —
     usually transient rollout/image-pull noise.
5. Writes the full result to the given path, **always** (even a kubectl auth
   failure produces a valid JSON file with `error` set and empty findings),
   so downstream filtering never breaks on a missing file.

The script does not itself enforce the alert's `for: 30m` grace period — if
you need to distinguish "gap just appeared" from "persisted 30+ minutes",
re-run the same command against the same context ~15–30 minutes apart and
compare; a gap present in both runs should be treated as real.

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the file
on disk — do **not** read `findings.json` into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-wiz-sensor/scripts/filter-findings.sh \
  "/tmp/wiz-sensor-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only, plus the DaemonSet status
block) and `summary.txt` (suppressed P2/P3 counts) into the same directory
and prints the summary. The printed summary is fine to read — the raw P2
finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context:

```bash
cat /tmp/wiz-sensor-health/*/critical.json
```

Order findings P0 → P1 (P2/P3 should not appear here unless the filter
mistakenly let one through — verify the filter ran correctly if you see
one). For each finding, cite the remediation steps from
[references/remediation.md](references/remediation.md) matching its
priority — do not editorialize beyond what the JSON `reason`, `taints`, and
`pod` fields support.

Produce a report per context with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from `summary.txt`.
2. **P0 items** — DaemonSet-level failures, exact `reason` from the JSON, and the matching remediation section from `references/remediation.md`.
3. **P1 items** — per-node scheduling gaps, node name, taints (if any), and the matching remediation section.
4. **Escalation note** — frame this as a **security coverage gap** (per `references/remediation.md`'s general escalation note), not a functional outage, unless a P0 DaemonSet-level failure is present across multiple clusters simultaneously (which would suggest a broader ArgoCD/ApplicationSet or Artifactory registry problem worth its own investigation).

## Cleanup

Findings persist under `/tmp/wiz-sensor-health/` for the run (useful for a
follow-up re-check to confirm the `for: 30m` persistence window). They do
not need to be deleted; a re-run for the same context safely overwrites the
same files.
