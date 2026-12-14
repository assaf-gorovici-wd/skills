---
name: devops-oncall-alertmanager
description: Oncall health check for the vmalertmanager-victoria-metrics HA cluster (VictoriaMetrics Alertmanager) itself — the alerting/delivery pipeline that pages on-call for everything else. Runs deterministic kubectl/curl checks directly against each pod's own Alertmanager HTTP API and /metrics (never via the PromQL/Groundcover pipeline it is diagnosing, to avoid circular dependency), classifies findings by severity, writes them to disk under /tmp/alertmanager-health/<cell>/findings.json, then filters on disk before loading only critical findings into context. Use when triaging AlertmanagerClusterDown, AlertmanagerClusterFailedToSendAlerts, or AlertmanagerMembersInconsistent alerts, checking whether a cell's Alertmanager gossip cluster is split, or confirming notification delivery (e.g. Slack) is healthy for a production/preprod cell.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-alertmanager" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-alertmanager/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Alertmanager Self-Monitoring Oncall — Router

You are the **Main Router Agent** for checking the health of the
`vmalertmanager-victoria-metrics` HA cluster (the VictoriaMetrics-operator
managed Alertmanager cluster, namespace `victoria-metrics`) on one or more
cells. This is the pipeline that delivers **every other** alert to Slack —
including alerts about itself — so this skill has a hard rule:

**Meta-monitoring rule — no circular dependency:** never diagnose
Alertmanager's health by querying Prometheus/VictoriaMetrics/Groundcover
PromQL or by reading the Slack channel it posts to. All checks in this skill
go **directly** to each pod via `kubectl exec ... wget/curl` (or a
short-lived `kubectl port-forward` fallback) against the pod's own
`:9093/api/v2/status` and `:9093/metrics` endpoints. If the alerting
pipeline is down, this skill must still work.

**Determinism rule:** you do not guess or infer root causes yourself. Every
finding in the final report must trace back to a JSON object written by
[`scripts/check-alertmanager-health.sh`](scripts/check-alertmanager-health.sh),
which runs real kubectl/curl commands — not model inference. Your job is
orchestration, filtering, and triage.

## Inputs

Accept one of:
- `CELLS` — space-separated list of cell/cluster name substrings, e.g.
  `"production-0007 preprod-0006"`.
- `REGION` — e.g. `us-east-1`, `eu-central-1`. Resolves to all dplane cell
  contexts in that region (only works if your kubeconfig context names embed
  the region — see the script's assumptions comment).
- Neither — defaults to **all** dplane cell contexts found in the local
  kubeconfig (production + preprod + dev, excluding cplane/legacy
  `services-*` clusters).

`vmalertmanager-victoria-metrics` runs in the `victoria-metrics` namespace on
**every dplane cell** (not just cplane) — each cell has its own independent
2-replica gossip cluster.

## Step 1 — Workspace and scoping setup

Resolve the target cell contexts. Never construct `kubectl` context lists by
hand — always go through the resolver script so empty/malformed input is
handled safely:

```bash
bash skills/platform-cloud/devops-oncall-alertmanager/scripts/resolve-cell-contexts.sh \
  --region "$REGION"       # or: --cells "$CELLS"   (omit both for "all cells")
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CELL_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/alertmanager-health/${CELL_SLUG}/"
```

Use the sanitized `CELL_SLUG` consistently for the rest of the run, and keep
the `CELL_SLUG -> CTX` mapping so the final report shows the real cluster
name.

## Step 2 — Run the health check per cell

For each resolved context `CTX` (slug `CELL_SLUG`), run the check script
directly — it is self-contained and safe to run in parallel across cells
(each writes to its own file):

```bash
bash skills/platform-cloud/devops-oncall-alertmanager/scripts/check-alertmanager-health.sh \
  --context "$CTX" \
  --out "/tmp/alertmanager-health/${CELL_SLUG}/findings.json"
```

You may launch this via the Task tool with a lightweight/cheap model (e.g.
`composer-2.5`) for large fan-outs across many cells — the script itself does
all the real work; the calling agent's job is just to invoke it per cell and
report back a one-line confirmation (path + counts), not the JSON body. This
is the zero-context-pollution contract: raw findings live on disk only.

If the script fails for a cell (e.g. no kubectl access), it still writes a
valid JSON file with a `critical` finding describing the failure (see the
script's own fallback behavior) — treat a **missing** file (not written at
all) as its own critical finding ("health check did not complete for this
cell").

## Step 3 — Disk-level filtering (context protection)

Run the filter script directly against the files on disk — do **not** read
every cell's raw `findings.json` into your context at this step (it includes
`warning`-level detail you don't need yet):

```bash
bash skills/platform-cloud/devops-oncall-alertmanager/scripts/filter-critical.sh \
  /tmp/alertmanager-health
```

This writes `critical.json` (all `critical` severity findings, tagged with
their originating cluster/context) and `summary.txt` (ready-pod counts and
suppressed warning count) into `/tmp/alertmanager-health/`. The printed
summary (a handful of numbers) is fine to read — the raw per-cell
`findings.json` objects are not.

## Step 4 — Triage and remediation

Now, and only now, read the **filtered** critical file into context:

```bash
cat /tmp/alertmanager-health/critical.json
```

Each critical finding carries an `alert_analog` field naming which of the
three upstream `alertmanager.rules` alerts it mirrors — use
[references/alert-response-guide.md](references/alert-response-guide.md) to
map it to operational meaning and remediation steps:

- **`AlertmanagerClusterDown`** — >=50% of replicas not Running+Ready.
  Highest urgency: with only 2 replicas per cell, this can mean **all alert
  delivery for that cell is blocked**.
- **`AlertmanagerClusterFailedToSendAlerts`** — notification delivery to an
  integration (in practice Slack) is failing from every replica. Treat as
  **P0** — on-call is blind to all other alerts for that cell until fixed.
- **`AlertmanagerMembersInconsistent`** — gossip cluster split; pods disagree
  on cluster size. Lower urgency unless persistent (>30m, no ongoing
  rollout) — risk is duplicate/undeduplicated notifications, not total
  delivery loss.

Produce a report per cell with:
1. **Summary line** — ready pod count, critical finding count, suppressed
   warning count (from `summary.txt`).
2. **Critical items** — object, exact `reason`/`evidence` from the JSON, and
   the matching remediation section from
   [references/alert-response-guide.md](references/alert-response-guide.md).
3. **Escalation note** — call out explicitly if `AlertmanagerClusterDown` or
   `AlertmanagerClusterFailedToSendAlerts` findings are present: that cell's
   entire alert pipeline may be degraded, which can mask unrelated incidents
   on the same cell.

Do not editorialize beyond what the JSON evidence supports — cite `object`,
`reason`, and `evidence` verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/alertmanager-health/` for the run (useful for
follow-up inspection). They do not need to be deleted; a re-run for the same
cell safely overwrites its `findings.json` (the script always writes a fresh
JSON document, never appends).
