---
name: devops-oncall-pod-scheduling
description: Oncall triage for the CriticalPendingPods alert (min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0) across one or more kubectl contexts. Runs a deterministic kubectl/jq script per cluster that lists all Pending pods, inspects each one's FailedScheduling/FailedMount events and container waiting reasons, and buckets it into a root-cause category (insufficient-cpu, insufficient-memory, taints, affinity, pvc-unbound, image-pull, resource-quota, node-capacity-other, unknown), writing findings to /tmp/pod-scheduling-health/<cluster>/ with P0-P2 severity before filtering on disk. Use when triaging a CriticalPendingPods alert, investigating pods stuck in Pending phase, or running a pod-scheduling oncall sweep across clusters. Distinct from devops-oncall-karpenter (Karpenter controller/autoscaler health) — this skill categorizes the Pending-pod symptom across ALL causes and cross-references the Karpenter skill only when root cause is capacity-related.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-pod-scheduling" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-pod-scheduling/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Pod Scheduling Oncall — Router

You are the **Main Router Agent** for `CriticalPendingPods` triage. You
protect your own context window by never reading raw low-priority findings,
and you produce a prioritized (P0→P2) root-cause report.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
`scripts/check-pending-pods.sh`, which classifies real `kubectl` scheduling
events/container states, not model inference. Your job is orchestration,
filtering, and triage — not diagnosis.

**Background (read once, do not re-derive):** the alert
(`min(kube_pod_status_phase{phase='Pending'}) by (namespace) > 0`) fires
whenever any pod in any namespace is Pending — it carries **zero root-cause
information**. "Pending" can mean insufficient node capacity, taints,
affinity rules, unbound PVCs, image-pull failures, or namespace resource
quotas. Full alert definition, dashboard/silence URLs, and the remediation
playbook per category are in
[references/alert-response.md](references/alert-response.md) — cite that
file, do not re-derive thresholds or URLs from memory.

**Relationship to `devops-oncall-karpenter`:** that sibling skill diagnoses
the **Karpenter controller/autoscaler itself** (NodePool/NodeClaim
provisioning health). This skill diagnoses the **Pending-pod symptom** across
every possible cause. Only hand off to `devops-oncall-karpenter` when this
skill's own categorization points at node capacity (`insufficient-cpu`,
`insufficient-memory`, `node-capacity-other`) and you need controller-level
RCA beyond what `kubectl describe pod` shows.

## Inputs

Accept one of:
- `REGION` — e.g. `us-east-1`, `eu-central-1`, `us-west-2`.
- `ENV` — e.g. `production`, `preprod`, `dev`.
- `CLUSTERS` — space-separated list of context substrings, e.g.
  `"cplane-dev-us-west-2 production-0001"`.
- `NAMESPACE` — optionally scope to one namespace (matches the alert's
  per-namespace grouping); omit to sweep the whole cluster.
- Any combination of the above (filters AND together).
- Neither — defaults to **all** contexts in the local kubeconfig. Warn the
  user this may be slow across dozens of clusters; prefer a `REGION`/`ENV`
  scope when the alert payload names a specific `cluster`/`environment`
  label (the common case — triage the cluster the alert actually fired on,
  not the whole fleet).

The alert is namespace-agnostic and can fire on **any** cluster role
(cplane, dplane cells, shared, legacy `services-*`) — do not assume it's
cplane-only.

## Step 1 — Workspace and scoping setup

Resolve target contexts:

```bash
bash skills/platform-cloud/devops-oncall-pod-scheduling/scripts/resolve-contexts.sh \
  --region "$REGION" --env "$ENV" --clusters "$CLUSTERS"   # omit any you don't have
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/pod-scheduling-health/${CTX_SLUG}/"
```

Record the `CTX_SLUG -> CTX` mapping so the final report can show the real
context/cluster name.

## Step 2 — Deterministic check per cluster

For **each** resolved context, run the check script directly (pure
kubectl/jq — no model inference for this step):

```bash
bash skills/platform-cloud/devops-oncall-pod-scheduling/scripts/check-pending-pods.sh \
  "$CTX" "/tmp/pod-scheduling-health/${CTX_SLUG}" "$NAMESPACE"   # omit NAMESPACE for cluster-wide
```

This lists every Pending pod, inspects its `FailedScheduling`/`FailedMount`
events and container `waiting` reasons, categorizes each, and writes
`/tmp/pod-scheduling-health/${CTX_SLUG}/pending_pods.json` (always, even with
zero Pending pods or on partial tooling failure).

Contexts are independent — run this across multiple contexts in parallel
(background shells or parallel Task subagents with a lightweight/cheap
model) since each only reads its own cluster and writes to its own
directory.

If a check fails to produce any output file at all, treat that as its own
P1 finding ("check script did not complete for this cluster") in Step 4.

## Step 3 — Disk-level filtering (context protection)

For each context directory, filter directly on disk — do **not** read
`pending_pods.json` into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-pod-scheduling/scripts/filter-critical.sh \
  "/tmp/pod-scheduling-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt`
(category breakdown + suppressed P2 count) into the same directory and
prints the summary. The printed summary is fine to read — the raw P2
finding objects (normal scheduling queueing, or pods needing manual
`describe` follow-up) are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context
— never the unfiltered `pending_pods.json`:

```bash
cat /tmp/pod-scheduling-health/*/critical.json
```

For every finding, look up its `category` in
[references/alert-response.md](references/alert-response.md) for the exact
remediation steps — do not invent remediation not covered there.

- **P0 (Critical):** 3+ Pending pods on the same cluster hit a capacity
  category (`insufficient-cpu`, `insufficient-memory`,
  `node-capacity-other`) — likely cluster-wide capacity exhaustion, not one
  misconfigured pod. Check for a stuck Karpenter `NodeClaim`; hand off to
  `devops-oncall-karpenter` if the autoscaler itself looks unhealthy.
- **P1 (High):** a concrete root cause identified on one or a few pods
  (any single category, or a capacity category on fewer than 3 pods).
- **P2 (Low):** *Only reaches this report if mistakenly not filtered —
  verify the filter ran correctly if you see one.*

Produce a report per context with:
1. **Summary line** — total P0/P1 count, category breakdown, and suppressed
   P2 count from `summary.txt`.
2. **P0 items** — namespace/pod, category, exact evidence (from the JSON
   `evidence`/`reason` fields), and the matching remediation section from
   `references/alert-response.md`.
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, call out that this looks like
   cluster-wide capacity exhaustion and name the specific next diagnostic
   command (from the reference doc) rather than a generic "investigate
   further".

Do not editorialize beyond what the JSON evidence supports — cite the
`namespace`, `pod`, `category`, `reason`, and `evidence` fields verbatim from
`critical.json`.

## Cleanup

Findings persist under `/tmp/pod-scheduling-health/` for the run (useful for
follow-up inspection). They do not need to be deleted; a re-run for the same
context safely overwrites the same files.
