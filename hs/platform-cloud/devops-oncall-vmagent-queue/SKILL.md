---
name: devops-oncall-vmagent-queue
description: Oncall triage for VictoriaMetrics vmagent's on-disk persistent (remote-write) queue -- the buffer used when a remote-write destination is slow or unreachable. Runs deterministic kubectl/curl/jq scripts to check queue-drop counters, pending bytes, and disk usage on the vmagent-victoria-metrics pod, writes findings to disk, then filters before loading into context. Use when responding to a PersistentQueueIsDroppingData or PersistentQueueRunsOutOfSpaceIn4Hours alert, or when asked to check vmagent/VictoriaMetrics remote-write queue health, backpressure, or disk usage.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-vmagent-queue" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-vmagent-queue/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# vmagent Persistent-Queue Oncall — Router

You are triaging VictoriaMetrics `vmagent-victoria-metrics`'s on-disk **persistent
queue** — the remote-write buffer it uses when a downstream destination (vmsingle,
Groundcover sensor, or the Workday Pharos ingestion endpoint) is slow or unreachable.
Two real production alerts monitor this: `PersistentQueueIsDroppingData` (active data
loss, P0) and `PersistentQueueRunsOutOfSpaceIn4Hours` (early warning, P1). Full alert
detail, exact PromQL, and remediation guidance: [references/vmagent-queue-alerts.md](references/vmagent-queue-alerts.md)
— read it once per session before triaging, it is short and authoritative.

**Determinism rule:** do not guess the queue's health from vibes or logs alone. Every
verdict must trace back to a JSON file written by one of the scripts below, which pull
real numbers via `kubectl exec` / `curl` against the pod's own `/metrics` endpoint and
filesystem — not model inference.

## Inputs

Accept one of:
- `CONTEXT` — a kubectl context (cluster) to check, e.g. `cplane-dev-us-west-2`,
  `production-cicd`, `dev-1001`. This is the primary input — vmagent runs in the
  `victoria-metrics` namespace on essentially every cluster (dev/preprod/production,
  cplane/dplane/shared).
- Nothing — if you were invoked directly off a live alert, extract `cluster` and
  `instance` from the alert's labels/fallback text instead of asking; that already
  tells you the context and the specific pod IP.

## Step 1 — Set context and find the pod

```bash
kubectl config use-context "$CONTEXT"
mkdir -p "/tmp/vmagent-queue/${CONTEXT}"
bash skills/platform-cloud/devops-oncall-vmagent-queue/scripts/find-vmagent-pods.sh \
  "/tmp/vmagent-queue/${CONTEXT}"
```

This writes `pods.json` and prints the pod count. If it reports 0 pods, stop and report
that vmagent is not running on this cluster (or the namespace differs) — do not proceed
to guess metrics.

If you already know the exact pod name (e.g. from an alert's `pod` label), you can skip
straight to Step 2 with that name.

## Step 2 — Collect queue metrics and disk usage (deterministic, writes to disk)

For each pod name `POD` found in `pods.json`:

```bash
bash skills/platform-cloud/devops-oncall-vmagent-queue/scripts/check-queue-metrics.sh \
  "$POD" "/tmp/vmagent-queue/${CONTEXT}"

bash skills/platform-cloud/devops-oncall-vmagent-queue/scripts/check-disk-usage.sh \
  "$POD" "/tmp/vmagent-queue/${CONTEXT}"
```

These `kubectl exec` into the pod's `vmagent` container to `curl`/`wget` its own
`/metrics` endpoint (port `8429`) and to run `df`/`du` against the queue directory
(`/tmp/vmagent-remotewrite-data/persistent-queue/`, one subdir per remote-write URL
index). They write `queue_metrics.json` and `disk_usage.json` next to `pods.json` and
never print the full metric dump to stdout — only counts. **Do not** read these two
raw files into context yet.

If a script errors (exec failure, metrics endpoint unreachable), it still writes a
JSON file with an `error` field so Step 3 doesn't break — treat that as its own P2
finding, not a silent "healthy" result.

## Step 3 — Disk-level triage (context protection)

```bash
bash skills/platform-cloud/devops-oncall-vmagent-queue/scripts/triage-findings.sh \
  "/tmp/vmagent-queue/${CONTEXT}"
```

This combines `queue_metrics.json` + `disk_usage.json` into `verdict.json` using pure
`jq` arithmetic against the thresholds documented in
[references/vmagent-queue-alerts.md](references/vmagent-queue-alerts.md) (dropped-bytes
counter > 0 → P0; filesystem >= 80% used while pending bytes are non-zero → P1). The
printed summary (pod name + P0/P1/P2 counts) is fine to read directly.

## Step 4 — Read the verdict and report

Now, and only now, read the small `verdict.json` (not the raw `queue_metrics.json` /
`disk_usage.json`) into context:

```bash
cat /tmp/vmagent-queue/*/verdict.json
```

Produce a report with:
1. **Verdict** — P0 (active drop), P1 (space-exhaustion risk), P2 (couldn't fully
   collect — re-run), or clean (no findings).
2. **Evidence** — cite the exact fields from `verdict.json` (`dropped_bytes_total`,
   `filesystem_capacity_pct`, `pending_bytes_total`) — do not editorialize beyond them.
3. **Remediation** — pull the matching guidance from the priority table in
   [references/vmagent-queue-alerts.md](references/vmagent-queue-alerts.md): identify
   the stuck remote-write destination (`per_remote_write_url_kb` in `disk_usage.json`,
   or the `url`/`path` label on the original alert) and check *that destination's*
   health first — vmsingle, the Groundcover sensor, or the Pharos ingestion endpoint —
   not vmagent's own resources, unless CPU/memory throttling is the actual evidence.
4. **Caveat if P1**: mention explicitly that vmagent has no dedicated PVC in this repo
   (confirmed via `k8s_resources`/`gitops` audit) — the queue lives on pod
   ephemeral-storage / node disk, so "add more space" means addressing the remote-write
   destination or proposing a `-remoteWrite.maxDiskUsagePerURL` cap, not resizing a
   volume.
5. **Escalation note** — if P0, state plainly that metric samples have already been
   lost for the affected destination and cannot be recovered; the priority is stopping
   further loss.

For live cross-verification beyond this skill's point-in-time snapshot, the exact
rate-based PromQL used by the real alerts is in
[references/vmagent-queue-alerts.md](references/vmagent-queue-alerts.md) — run it
against the cluster's Grafana/vmalert datasource if you need the same 5m/1m-windowed
verdict Prometheus itself would produce.

## Cleanup

Findings persist under `/tmp/vmagent-queue/` for the session (useful for follow-up
inspection). A re-run for the same context safely overwrites the same files.
