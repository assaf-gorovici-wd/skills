---
name: devops-oncall-karpenter
description: Oncall triage for the Karpenter node-autoscaling/provisioning controller's own health on EKS clusters — detects and diagnoses karpenterControllerDown alerts (no healthy Karpenter controller scrape targets in kube-system for 5+ minutes). Runs deterministic kubectl/jq scripts (check-controller-health.sh, check-nodeclaims.sh) to inspect the karpenter Deployment/pod status, controller logs for panics and IAM/permission errors, and NodePool/EC2NodeClass/NodeClaim readiness and provisioning latency; findings are written to disk as JSON and filtered to P0/P1 before being loaded into context. Use when triaging a karpenterControllerDown alert, checking whether Karpenter is provisioning nodes, or investigating why new nodes aren't appearing. Distinct from devops-oncall-pod-scheduling (generic Pending-pod triage across all causes) — this skill covers only the Karpenter controller's own availability, a precondition for that downstream symptom; cross-linked in references/alert-response.md.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-karpenter" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-karpenter/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Karpenter Controller Health Oncall — Router

You are the **Main Router Agent** for triaging a `karpenterControllerDown`
alert (or a proactive "is Karpenter healthy" check). You run two narrow,
deterministic scripts, protect your own context window by never reading raw
low-priority findings, and produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
`check-controller-health.sh` or `check-nodeclaims.sh` (kubectl/jq — not model
inference). Your job is orchestration, filtering, and triage — not diagnosis.

**Scope boundary:** this skill answers *"is the Karpenter controller itself
healthy and successfully provisioning nodes?"* — the precondition question. It
does **not** diagnose why an individual pod is `Pending` (resource requests,
taints/affinity, PDBs, quota) — that generic root-cause space belongs to the
sibling skill **`devops-oncall-pod-scheduling`**. If this skill finds Karpenter
healthy but pods are still stuck Pending, hand off to that skill instead of
guessing further here. See [references/alert-response.md](references/alert-response.md)
for the full blast-radius note and the exact alert PromQL this skill was built
from.

## Inputs

Accept one of:
- `CLUSTER` / `CONTEXT` — a single kubectl context (or substring), e.g.
  `production-cicd` or the full EKS ARN. The alert always carries an exact
  `cluster` label — use it directly if you have it.
- Neither — ask the caller for a cluster, or, if truly none is given, resolve
  every context whose name contains a cluster that runs Karpenter (in
  practice: any cplane/dplane/services/CI cluster — check
  `k8s_resources/clusters/*/karpenter/` on disk if unsure which clusters have
  it enabled).

The Karpenter controller and its CRDs (`NodePool`, `EC2NodeClass`,
`NodeClaim`) are cluster-scoped / in `kube-system` — there is no
cross-namespace ambiguity like there is for ArgoCD's `argocd` namespace.

## Step 1 — Workspace setup

```bash
CTX_SLUG=$(echo "$CONTEXT" | tr '/:' '__')
mkdir -p "/tmp/karpenter-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently (context names contain `/` and `:`,
unsafe as directory names); record the mapping `CTX_SLUG -> CONTEXT` so the
final report can show the real context name.

## Step 2 — Run the two deterministic checks

Run both scripts for the target context, each writing to its own file. They
are safe to run in parallel (read-only `kubectl get`/`kubectl logs`, distinct
output files):

```bash
bash skills/platform-cloud/devops-oncall-karpenter/scripts/check-controller-health.sh \
  --context "$CONTEXT" \
  --out "/tmp/karpenter-health/${CTX_SLUG}/controller_health.json"

bash skills/platform-cloud/devops-oncall-karpenter/scripts/check-nodeclaims.sh \
  --context "$CONTEXT" --recent-minutes 60 \
  --out "/tmp/karpenter-health/${CTX_SLUG}/nodeclaim_health.json"
```

- `check-controller-health.sh` checks the `karpenter` Deployment/pod state in
  `kube-system` and greps recent logs for panics and IAM/permission errors
  (`--namespace`/`--release` overridable if a cluster deviates from the
  `kube-system` / `karpenter` convention documented in
  [references/alert-response.md](references/alert-response.md)).
- `check-nodeclaims.sh` checks `NodePool`/`EC2NodeClass` readiness and scans
  recent `NodeClaim` objects (default: last 60 minutes) for failed launches or
  stuck bootstrap/registration — this is what confirms the controller is not
  just "Running" but actually succeeding at provisioning nodes.

If a script fails outright (e.g. kubectl auth error, CRDs not installed on
that cluster), it still exits non-zero with a clear stderr message — capture
that as its own P1 finding ("check did not complete for this cluster: <error
text>") rather than silently skipping the cluster.

## Step 3 — Disk-level filtering (context protection)

Do **not** read `controller_health.json` / `nodeclaim_health.json` into your
context directly. Filter on disk first:

```bash
bash skills/platform-cloud/devops-oncall-karpenter/scripts/filter-critical.sh \
  "/tmp/karpenter-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt`
(suppressed P2/P3 counts) into the same directory and prints the summary. The
printed summary (a handful of numbers) is fine to read — the raw P2/P3
finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** file into context:

```bash
cat "/tmp/karpenter-health/${CTX_SLUG}/critical.json"
```

Priority ladder (full detail and remediation snippets in
[references/alert-response.md](references/alert-response.md)):

- **P0 (Critical):** Controller Deployment/pods fully down (scaled to zero,
  no Ready replicas, panic/fatal in logs), or a `NodePool`/`EC2NodeClass` not
  `Ready` — blocks **all** node provisioning through that pool/class.
- **P1 (High):** Degraded controller (partial availability, elevated but
  non-zero readiness), IAM/permission errors in logs, or a recent `NodeClaim`
  that failed to launch or is stuck unregistered for 10+ minutes.
- **P2 (Medium):** Elevated pod restarts or leader-election churn that has
  already self-recovered. *Only reaches this report if mistakenly not
  filtered — verify the filter ran correctly if you see one.*
- **P3 (Low):** Informational only (e.g. no recent NodeClaims — nothing
  needed scaling). *Same caveat as P2.*

Produce a report with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from
   `summary.txt`.
2. **P0 items** — object, exact evidence (from the JSON `evidence` field),
   and the matching remediation snippet from
   [references/alert-response.md](references/alert-response.md).
3. **P1 items** — same structure.
4. **Escalation / handoff note** — if any P0 is present, call out that node
   provisioning is blocked cluster-wide and this needs immediate attention.
   If everything here is healthy (`critical.json` empty) but the caller
   arrived here because pods are stuck Pending, say so explicitly and hand off
   to `devops-oncall-pod-scheduling` for the generic root-cause triage.

Do not editorialize beyond what the JSON evidence supports — cite the
`object`, `reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/karpenter-health/` for the day's run (useful for
follow-up re-inspection). They do not need to be deleted; a re-run for the
same context safely overwrites the same files.
