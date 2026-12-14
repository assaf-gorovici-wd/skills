---
name: devops-oncall-argo-apps-health
description: Daily oncall health check for ArgoCD Applications, ApplicationSets, and the argocd-application-controller across one or more regions/cplane clusters. Orchestrates three sub-skills (argo-health-app-rca, argo-health-appset-render, argo-health-controller) that write deterministic JSON findings to /tmp/argo-health/<cluster>/, then runs disk-level jq/grep filtering to load only P0/P1 critical findings into context before producing a prioritized remediation report. Use when running the daily ArgoCD health oncall, triaging ArgoCD sync/health issues across clusters, or asked to check ArgoCD Applications/ApplicationSets/controller health for a region or cluster list.
---

# ArgoCD Apps Health Oncall — Router

You are the **Main Router Agent** for the daily ArgoCD health oncall. You orchestrate
three narrow sub-skills, protect your own context window by never reading raw
low-priority findings, and produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in
the final report must trace back to a JSON object written by one of the three
sub-skills, which in turn was produced by a deterministic script (kubectl/jq), not by
model inference. Your job is orchestration, filtering, and triage — not diagnosis.

## Inputs

Accept one of:
- `REGION` — e.g. `us-east-1`, `eu-central-1`. Resolves to all cplane contexts in that region.
- `CLUSTERS` — space-separated list of context substrings, e.g. `"cplane-production-us-east-1 cplane-preprod-eu-central-1"`.
- Neither — defaults to **all** cplane contexts found in the local kubeconfig.

ArgoCD `Application`, `ApplicationSet`, and the `argocd-application-controller` all run
in the `argocd` namespace on **cplane** clusters (not the dplane cell clusters) —
contexts are full EKS ARNs, e.g. `arn:aws:eks:us-east-1:209479307032:cluster/cplane-production-us-east-1`.

## Step 1 — Workspace and scoping setup

Resolve the target contexts and prepare the workspace. Never construct `kubectl`
context lists by hand — always go through the resolver script so empty/malformed
input is handled safely:

```bash
bash skills/platform-cloud/devops-oncall-argo-apps-health/scripts/resolve-contexts.sh \
  --region "$REGION"        # or: --clusters "$CLUSTERS"   (omit both for "all cplane")
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/argo-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` (context names contain `/` and `:`, which are unsafe as
directory names) consistently for the rest of the run, and record the mapping
`CTX_SLUG -> CTX` so the final report can show the real context name.

## Step 2 — Sub-skill orchestration

For **each** resolved context, invoke the three sub-skills. Each sub-skill is
self-contained, cheap-tier, and must be told exactly which context and output path to
use. Launch them via the Task tool with a lightweight/cheap model (e.g.
`composer-2.5`) — do not use your own (reasoning-tier) model for sub-skill execution.
Sub-skills can run in parallel across contexts and across each other since they only
read from the cluster and write to distinct files.

For context `CTX` (slug `CTX_SLUG`), instruct each sub-agent to:
1. Read its own `SKILL.md`:
   - `skills/platform-cloud/argo-health-app-rca/SKILL.md`
   - `skills/platform-cloud/argo-health-appset-render/SKILL.md`
   - `skills/platform-cloud/argo-health-controller/SKILL.md`
2. Run `kubectl config use-context "$CTX"` (or pass `--context "$CTX"` to every kubectl
   call — never rely on ambient context).
3. Run its scripts and write **only** to its designated file:
   - `/tmp/argo-health/${CTX_SLUG}/app_health.json`
   - `/tmp/argo-health/${CTX_SLUG}/appset_health.json`
   - `/tmp/argo-health/${CTX_SLUG}/controller_health.json`
4. Return a one-line confirmation (path + counts) — **not** the JSON body — back to
   you. This is the zero-context-pollution contract: raw findings live on disk only.

If a sub-skill run fails (e.g. kubectl auth error), it must still write a valid JSON
file with an empty `findings` array and a `counts.error` field so downstream filtering
doesn't break on a missing file — treat a missing file (not written at all) as its own
P1 finding ("sub-skill did not complete for this cluster").

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the files on
disk — do **not** read `app_health.json` / `appset_health.json` / `controller_health.json`
into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-argo-apps-health/scripts/filter-critical.sh \
  "/tmp/argo-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt` (suppressed P2/P3
counts) into the same directory and prints the summary. The printed summary (a handful
of numbers, e.g. `P3: 14 items suppressed`) is fine to read — the raw P2/P3 finding
objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files (one per context) into
context — never the unfiltered sub-skill outputs:

```bash
cat /tmp/argo-health/*/critical.json
```

Order every finding using the hierarchy in
[references/triage-hierarchy.md](references/triage-hierarchy.md):

- **P0 (Critical):** Controller outage (OOM, CrashLoop, starvation). Blocks all syncs.
- **P1 (High):** ApplicationSet template rendering failure. Blocks spec updates/creation.
- **P2 (Medium):** Child Application sync failures (missing resources, deleted branches). *Only reaches this report if a P2 finding was mistakenly not filtered — verify the filter ran correctly if you see one.*
- **P3 (Low):** Expected diffs (e.g. Kyverno mutating webhook patches). *Same caveat as P2.*

Produce a report per context with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from `summary.txt`.
2. **P0 items** — pod/object, exact evidence (from the JSON `evidence` field), and the
   matching remediation snippet from `references/triage-hierarchy.md`.
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, explicitly call out that all syncs are
   blocked on that cluster and this needs immediate attention.

Do not editorialize beyond what the JSON evidence supports — cite the `object`,
`reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/argo-health/` for the day's run (useful for follow-up
`AwaitShell`/re-inspection). They do not need to be deleted, but a re-run for the same
context safely overwrites the same files (scripts always write, never append, a fresh
JSON document per invocation).
