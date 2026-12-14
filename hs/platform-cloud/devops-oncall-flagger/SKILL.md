---
name: devops-oncall-flagger
description: Oncall triage for the FlaggerMetricsMissing alert (namespace=flagger, alertgroup=flagger-5m.rules) - the Flagger canary/progressive-delivery controller's own flagger_info metric is absent from Prometheus/VictoriaMetrics. Runs a deterministic kubectl/jq script that checks the flagger controller pod health (CrashLoopBackOff/OOMKilled/Pending), the ServiceMonitor/Service scrape config, the pod's own /metrics endpoint for flagger_info, and lists Canary rollout status across the cluster, writing JSON findings to disk so only P0/P1 root-cause findings are loaded into context. Use when responding to a FlaggerMetricsMissing Slack/PagerDuty alert, or asked to check Flagger controller health or Canary rollout status on a production/preprod/dev cell cluster.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-flagger" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-flagger/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Flagger Controller Oncall — Router

You are triaging a **FlaggerMetricsMissing** alert: `absent(flagger_info{namespace="flagger"}) == 1`
fired for 10m, meaning the Flagger canary/progressive-delivery controller's own
self-metric vanished from that cluster's VictoriaMetrics. Flagger runs **once per
dplane cell cluster** (namespace `flagger`, 2 replicas with leader election) — this is
a controller-availability issue, not a single application's canary failing.

**Determinism rule:** do not guess the root cause. Every finding you report must come
from the JSON written by `scripts/check-flagger-health.sh`, which runs plain
kubectl/jq checks — not model inference.

## Inputs

Take the affected cluster from the alert's `cluster` label (e.g. `production-0004`)
or from what the user tells you. This maps directly to a kubectl context substring —
no region/cplane resolution needed, since Flagger runs on the dplane cell cluster
itself.

## Step 1 — Run the health check

```bash
bash skills/platform-cloud/devops-oncall-flagger/scripts/check-flagger-health.sh \
  --context "<cluster>"        # e.g. production-0004
```

This writes `/tmp/flagger-health/<ctx_slug>.json` (unless `--out` is given) with:
- `findings`: array of `{priority, category, object, reason, evidence}`, `priority`
  one of `P0` (controller/scrape down — direct cause of the alert), `P1` (pod healthy
  but its own `/metrics` doesn't expose `flagger_info`), `P2` (a `Canary` resource is
  `Failed` — informational rollout impact, not the alert's root cause).
- `canarySummary`: total `Canary` count and a phase histogram, for context on
  rollout impact.
- `counts`: `P0`/`P1`/`P2`/`P3` totals.

Given the tiny scope of this alert (single cluster, single controller), the script
prints its own P0/P1 summary directly — do not read the raw JSON into context unless
you need a specific `evidence` string for the report; `jq` on the summary fields is
enough for routine triage:

```bash
jq '.findings[] | select(.priority=="P0" or .priority=="P1")' \
  "/tmp/flagger-health/<ctx_slug>.json"
```

## Step 2 — Report and remediate

Order findings `P0` (controller/scrape down) before `P1` (self-metrics broken) before
`P2` (Canary rollout impact, mention once, don't chase as root cause). For each `P0`/`P1`
finding, cite its `object`, `reason`, and `evidence` verbatim and apply the matching
fix from [references/alert-response.md](references/alert-response.md) (exact PromQL,
alert-topology, and step-by-step remediation per root-cause class).

If the script reports zero `P0`/`P1` findings but the alert is still firing, the most
likely explanation is a scrape lag inside the `for: 10m` window — re-run the script
after a few minutes before escalating.

## Cleanup

`/tmp/flagger-health/<ctx_slug>.json` persists for the run (useful for follow-up
inspection) and is safely overwritten on the next invocation for that context.
