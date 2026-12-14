---
name: devops-oncall-coredns
description: Oncall health check for CoreDNS, the cluster's in-cluster DNS resolver (CoreDNSDown alert), across one or more kube-contexts. Runs a deterministic kubectl/jq script against the kube-system coredns Deployment/pods (CrashLoopBackOff, OOMKilled, Pending, non-Ready, plus a best-effort SERVFAIL-ratio metrics snapshot) and a second script that launches a throwaway kubectl run --rm debug pod to live-test in-cluster and external DNS resolution, writes findings to /tmp/coredns-health/<cluster>/, then filters on disk before loading only P0/P1 into context. CoreDNS has no per-namespace fallback, so a full outage or a Ready-but-SERVFAILing pod (readiness gap) blocks Service-name resolution cluster-wide - always treat as high urgency. Use when running the CoreDNS oncall health check, triaging a CoreDNSDown alert, or asked whether in-cluster DNS resolution is healthy on a cluster.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-coredns" \
      --skill-path "/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge/skills/platform-cloud/devops-oncall-coredns/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# CoreDNS Health Oncall — Router

You are the **Main Router Agent** for the CoreDNS health check. You run two
deterministic, script-driven checks per cluster, protect your own context window by
never reading raw low-priority findings, and produce a prioritized (P0→P3) remediation
report.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in
the final report must trace back to a JSON object written by
`scripts/coredns-pod-health.sh` or `scripts/coredns-resolution-test.sh` — both pure
kubectl/jq (plus a live `nslookup` in a throwaway pod), not model inference. Your job is
orchestration, filtering, and triage — not diagnosis.

**Why this matters:** CoreDNS (`kube-system/coredns`, EKS-managed addon) is the sole
in-cluster DNS resolver — every workload doing Service-name or upstream/external
resolution depends on it, with no per-namespace fallback. A fully-down CoreDNS is a
cluster-wide outage. One documented gotcha: CoreDNS's `ready` plugin does not probe
upstream connectivity, so a pod can be `Ready: true` in Kubernetes while returning
`SERVFAIL` for every query (`CoreDNSReadyButUnhealthyForward`) — `kubectl get pods` alone
will not catch this, which is why `coredns-resolution-test.sh`'s live query exists. See
[references/alert-response.md](references/alert-response.md) for the full priority
ladder and blast-radius reasoning.

## Inputs

Accept one of:
- `CONTEXTS` — space-separated list of kube-context names to check, e.g.
  `"production-0004 production-0002"`.
- Neither — ask the caller which cluster(s), or default to
  `kubectl config current-context` for a single-cluster ad hoc check.

CoreDNS runs in the `kube-system` namespace on **every** cluster (it is an EKS-managed
addon present on every EKS cluster, cplane and dplane alike) — this is a per-cluster
check, not a cplane-only check.

## Step 1 — Workspace setup

For each target context `CTX`, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/coredns-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently, and record the `CTX_SLUG -> CTX` mapping so
the final report can show the real context name.

## Step 2 — Run the two deterministic checks

For each context, run both scripts. They are independent and can run in parallel across
contexts and across each other:

```bash
bash skills/platform-cloud/devops-oncall-coredns/scripts/coredns-pod-health.sh \
  --context "$CTX" \
  --output "/tmp/coredns-health/${CTX_SLUG}/pod_health.json"

bash skills/platform-cloud/devops-oncall-coredns/scripts/coredns-resolution-test.sh \
  --context "$CTX" \
  --output "/tmp/coredns-health/${CTX_SLUG}/resolution_health.json"
```

- `coredns-pod-health.sh` — checks the `coredns` Deployment (desired vs.
  Available/Ready replicas — the `CoreDNSDown` equivalent) and each pod (Ready
  condition, CrashLoopBackOff, OOMKilled, Pending/unschedulable), plus a best-effort
  SERVFAIL-ratio snapshot from two `:9153/metrics` scrapes ~5s apart (`--skip-metrics` to
  disable if `kubectl exec` isn't permitted in this context).
- `coredns-resolution-test.sh` — launches a throwaway `kubectl run --rm` Pod (default
  image `busybox:1.36`) and runs `nslookup` against an in-cluster Service name and an
  external name, catching the readiness-gap failure mode that pod-status checks alone
  cannot see. The pod deletes itself on exit.

If a script fails outright (e.g. kubectl auth error, or the resolution-test pod can't be
scheduled), it still writes a valid JSON file with a `findings` entry describing the
failure and a `counts`-consistent priority — treat a **missing** file (not written at
all) as its own P1 finding ("check did not complete for this cluster").

Delegate this step to a lightweight sub-agent per context when checking many clusters,
launched via the Task tool with a cheap model (e.g. `composer-2.5`) — instruct it to run
both scripts and return only a one-line confirmation (path + `jq '.counts'`), never the
JSON body. For a single ad hoc cluster check, run the scripts directly instead.

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the files on disk —
do **not** read `pod_health.json` / `resolution_health.json` into your context at this
step:

```bash
bash skills/platform-cloud/devops-oncall-coredns/scripts/filter-critical.sh \
  "/tmp/coredns-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt` (suppressed P2/P3
counts) into the same directory and prints the summary. The printed summary is fine to
read — the raw finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files (one per context) into
context — never the unfiltered script outputs:

```bash
cat /tmp/coredns-health/*/critical.json
```

Order every finding using the priority ladder in
[references/alert-response.md](references/alert-response.md):

- **P0 (Critical):** Zero Available replicas (`CoreDNSDown`), a failed live `nslookup`,
  pod `CrashLoopBackOff`/`OOMKilled`/Pending, or a >5% SERVFAIL-ratio metrics snapshot.
  Blocks DNS resolution cluster-wide.
- **P1 (High):** Available < desired replicas, a single non-Ready pod, a >3%
  SERVFAIL-ratio snapshot, or the external-name lookup failing while the in-cluster
  lookup still succeeds (forward/upstream issue, not a full outage).
- **P2/P3:** Not currently emitted by these scripts — reserved for future
  latency/config-drift checks (see references doc).

Produce a report per context with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from
   `summary.txt`.
2. **P0 items** — object/kind, exact evidence (from the JSON `evidence` field), and the
   matching remediation snippet from
   [references/alert-response.md](references/alert-response.md).
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, explicitly call out that in-cluster DNS
   resolution is impaired cluster-wide on that cluster (page `owner: devops`, matching
   the source alert labels).

Do not editorialize beyond what the JSON evidence supports — cite the `object`,
`reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/coredns-health/` for the run (useful for follow-up
`AwaitShell`/re-inspection). They do not need to be deleted, but a re-run for the same
context safely overwrites the same files. `coredns-resolution-test.sh` always deletes
its own debug pod on exit (including on failure, via `trap`).
