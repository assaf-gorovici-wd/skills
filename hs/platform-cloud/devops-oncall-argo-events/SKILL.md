---
name: devops-oncall-argo-events
description: Oncall triage for the argoEventsBusDown alert on Argo Events EventBus (a JetStream-backed NATS messaging bus that Sensors/EventSources depend on to trigger Argo Workflows — distinct from the Argo Workflows workflow-controller and ArgoCD's application-controller). Runs deterministic kubectl/jq scripts against the eventbus-<name> StatefulSet/Pods/PVCs and the NATS JetStream monitor endpoint on a single cluster context, classifies findings as P0 (no ready replicas, CrashLoopBackOff, unbound PVC, JetStream /healthz failing) or P1 (degraded replica count, pod Pending), writes JSON to /tmp/argo-events-health/<cluster>/<namespace>/<eventbus>/, then filters before loading into context. Use when triaging an argoEventsBusDown page or asked to check Argo Events EventBus/NATS/JetStream health.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-argo-events" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-argo-events/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Argo Events EventBus Oncall — Router

You are the **Router** for triaging `argoEventsBusDown`. This alert type is very low
volume (single-digit occurrences), so this skill stays intentionally small: it checks
one EventBus at a time via deterministic scripts, writes findings to disk, filters
before loading into context, and reports using the priority ladder and remediation
steps in [references/alert-response.md](references/alert-response.md) — the
authoritative extraction of the alert's PromQL, labels, links, and troubleshooting
guidance.

**Determinism rule:** you do not guess root cause. Every finding in the report traces
back to a JSON object written by a script below (kubectl/jq), not model inference.

## Inputs

From the firing alert (or the user's request), resolve:
- `CONTEXT` — kubectl context / cluster, e.g. `production-0004`.
- `NAMESPACE` — the alert's `namespace` label, e.g. `argoworkflows-trigger-infra`.
- `EVENTBUS_NAME` — the alert's `exported_service` label with the `eventbus-` prefix
  and `-js-svc` suffix stripped, e.g. `exported_service=eventbus-argowf-trigger-infra-js-svc`
  → `argowf-trigger-infra`.

If a single alert message bundles multiple EventBuses (each with its own
`exported_service`/`namespace` pair, as documented in
[references/alert-response.md](references/alert-response.md)), repeat Steps 1–3 below
once per EventBus.

## Step 1 — Run the checks

```bash
CTX_SLUG=$(echo "$CONTEXT" | tr '/:' '__')
OUT_DIR="/tmp/argo-events-health/${CTX_SLUG}/${NAMESPACE}/${EVENTBUS_NAME}"
mkdir -p "$OUT_DIR"

bash skills/platform-cloud/devops-oncall-argo-events/scripts/check-eventbus.sh \
  "$CONTEXT" "$NAMESPACE" "$EVENTBUS_NAME" "$OUT_DIR/eventbus_health.json"

bash skills/platform-cloud/devops-oncall-argo-events/scripts/check-nats-jetstream.sh \
  "$CONTEXT" "$NAMESPACE" "$EVENTBUS_NAME" "$OUT_DIR/nats_jetstream_health.json"
```

- `check-eventbus.sh` inspects the `eventbus-<name>` StatefulSet, its Pods, and PVC
  binding — P0 for no ready replicas / CrashLoopBackOff / ImagePullBackOff / unbound
  PVC / missing StatefulSet, P1 for a degraded ready count or a Pending pod.
- `check-nats-jetstream.sh` execs into each Running pod and hits the NATS JetStream
  monitor endpoint (`http://127.0.0.1:8222/healthz`) — P0 if it doesn't report
  `"status":"ok"`, or if there are zero Running pods to check.

Both scripts always write valid JSON (with an empty `findings` array on a clean bus),
even on partial failure, so downstream filtering never breaks on a missing file.

## Step 2 — Disk-level filtering (context protection)

Do **not** read the two raw JSON files directly. Run the filter script against the
directory instead:

```bash
bash skills/platform-cloud/devops-oncall-argo-events/scripts/filter-critical.sh "$OUT_DIR"
```

This writes `critical.json` (merged P0/P1 findings) and `summary.txt` into `$OUT_DIR`
and prints the summary — safe to read directly.

## Step 3 — Report

Read only the filtered file:

```bash
cat "$OUT_DIR/critical.json"
```

Since this alert only ever emits P0/P1 (there is no P2/P3 tier — a healthy bus simply
produces an empty `critical` array), report:

1. **Bus identity** — `cluster`, `namespace`, `eventbus` from `critical.json`.
2. **P0 items** — cite `object`, `reason`, `evidence` verbatim; state plainly that all
   Sensors/EventSources bound to this bus are blocked (per
   [references/alert-response.md](references/alert-response.md) priority table).
3. **P1 items** — same structure, framed as degraded-but-partially-functional.
4. **Remediation** — pull the matching numbered step(s) from the "Troubleshooting" and
   "Escalation" sections of
   [references/alert-response.md](references/alert-response.md); explicitly call out
   the `argo-events-controller` cluster-wide check if a StatefulSet-level fix doesn't
   resolve it.
5. If `critical.json`'s `critical` array is empty, report the bus as healthy and note
   the alert may have been transient (self-recovered) or already mitigated.

## Cleanup

Findings persist under `/tmp/argo-events-health/` for the duration of the incident
(useful for follow-up inspection). A re-run for the same EventBus safely overwrites the
same files — every script always writes, never appends.
