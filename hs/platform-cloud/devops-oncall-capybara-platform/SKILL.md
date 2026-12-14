---
name: devops-oncall-capybara-platform
description: >-
  Oncall triage for the Capybara platform's cell/tenant-mapping producer-side health: cell
  account capacity (CellAccountsCritical), the CER status SQS consumer (CerStatusConsumerDown),
  the tenant-mapping-ddb-updater Argo Workflow's own failures (TenantMappingDdbUpdaterWorkflowFailed),
  and the tenant-mapping-reader service's DynamoDB/HTTP health (TenantMappingReaderDynamoDBThrottling,
  TenantMappingReaderHTTP5xxErrors). Runs deterministic kubectl/curl/jq scripts per alert type,
  writes JSON findings to /tmp/capybara-platform-health/<cluster>/, filters to P0/P1 before
  loading into context, then produces a prioritized remediation report. Use when triaging any of
  these five alert types, running a Capybara platform oncall health check, or diagnosing why the
  tenant-mapping DDB updater workflow failed (for re-triggering it, delegate to
  execute-tenant-mapping-dynamodb-updater; for WD Envoy proxy consumer-side symptoms like
  TENANT_NOT_FOUND/CACHE_LOAD_FAILED, delegate to dynamodb-4-proxy-runbook).
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-capybara-platform" \
      --skill-path "/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge/skills/platform-cloud/devops-oncall-capybara-platform/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Capybara Platform Oncall — Cell / TenantMapping Health

You triage the **Cell Capacity / CerStatus / TenantMapping (Capybara Platform)** Slack alert
group: five alert types spanning the cell-routing and tenant-mapping-sync layer of the Capybara
multi-tenant platform. You run deterministic checks, protect your own context window by never
reading raw low-priority findings, and produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in the final
report must trace back to a JSON object written by one of the check scripts (kubectl/curl/jq),
not by model inference. Your job is orchestration, filtering, and triage — not diagnosis from
vibes.

**Scope boundary (do not duplicate these):**
- Re-triggering `wf-tenant-mapping-ddb-updater` manually → delegate to
  [`execute-tenant-mapping-dynamodb-updater`](../execute-tenant-mapping-dynamodb-updater/SKILL.md).
  This skill only diagnoses *why* it failed.
- WD Envoy ingress/egress proxy consumer-side symptoms (`TENANT_NOT_FOUND`, `CACHE_LOAD_FAILED`,
  `DATA_CENTER_NOT_FOUND`) → delegate to
  [`dynamodb-4-proxy-runbook`](../dynamodb-4-proxy-runbook/SKILL.md). This skill only covers the
  **producer** side (tenant-mapping-reader's own DynamoDB/HTTP health).

## The five checks

| # | Alert type | Cluster tier | Script |
|---|---|---|---|
| 1 | `CellAccountsCritical` | cplane | [`scripts/check-cell-capacity.sh`](scripts/check-cell-capacity.sh) |
| 2 | `CerStatusConsumerDown` | cplane | [`scripts/check-cer-status-consumer.sh`](scripts/check-cer-status-consumer.sh) |
| 3 | `TenantMappingDdbUpdaterWorkflowFailed` | cplane | [`scripts/check-ddb-updater-workflow.sh`](scripts/check-ddb-updater-workflow.sh) |
| 4 | `TenantMappingReaderDynamoDBThrottling` | shared-network | [`scripts/check-tenant-mapping-reader.sh`](scripts/check-tenant-mapping-reader.sh) |
| 5 | `TenantMappingReaderHTTP5xxErrors` | shared-network | same script as #4 (same service/namespace) |

Full per-alert-type detail (exact PromQL, thresholds, dashboards, runbooks, remediation steps,
cross-links) lives in [references/alert-response-guide.md](references/alert-response-guide.md) —
do not re-derive this from memory; read it once per triage session.

## Step 1 — Workspace and scoping setup

Resolve target contexts per tier and prepare the workspace:

```bash
bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/resolve-contexts.sh \
  --tier cplane          # or: --tier shared-network, or --tier all
  # optionally: --region us-east-1   or   --clusters "cplane-preprod-us-east-1"
```

For each resolved context, create its workspace directory (safe to re-run):

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/capybara-platform-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently, and record the `CTX_SLUG -> CTX` mapping so the final
report can show the real context name.

## Step 2 — Run checks per context

Run the checks that apply to each context's tier. **cplane** contexts get checks #1–3;
**shared-network** contexts get check #4/#5 (same script, both metrics sampled together):

```bash
# cplane context:
bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/check-cell-capacity.sh \
  --context "$CTX" --namespace capybara-be \
  --out "/tmp/capybara-platform-health/${CTX_SLUG}/cell_capacity.json"

bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/check-cer-status-consumer.sh \
  --context "$CTX" --environment "$ENV" \
  --out "/tmp/capybara-platform-health/${CTX_SLUG}/cer_status_consumer.json"

bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/check-ddb-updater-workflow.sh \
  --context "$CTX" \
  --out "/tmp/capybara-platform-health/${CTX_SLUG}/ddb_updater_workflow.json"

# shared-network context:
bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/check-tenant-mapping-reader.sh \
  --context "$CTX" \
  --out "/tmp/capybara-platform-health/${CTX_SLUG}/tenant_mapping_reader.json"
```

Notes:
- `capybara-be` namespace is used on dev/preprod cplane clusters; production cplane uses namespace
  `capybara-central` for the same `capybara-be` sub-chart — pass `--namespace capybara-central` on
  production contexts (see references doc §1).
- Each script is self-contained and safe to run in parallel across contexts (they only read from
  the cluster and write to distinct files). Launch via the Task tool with a lightweight/cheap
  model (e.g. `composer-2.5`) when triaging many clusters — do not burn your own reasoning-tier
  model on script execution.
- If a script fails outright (e.g. no kubectl access to that context), it still writes a valid
  JSON with an empty `findings` array or a P1 "check did not complete" finding — treat a
  completely missing output file as its own P1 finding during Step 3.

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the files on disk — do **not**
read the individual `*.json` check outputs into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-capybara-platform/scripts/filter-critical.sh \
  "/tmp/capybara-platform-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only, each tagged with `source_check`) and
`summary.txt` (suppressed P2/P3 counts) into the same directory, and prints the summary. The
printed summary (a handful of numbers) is fine to read — the raw finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context:

```bash
cat /tmp/capybara-platform-health/*/critical.json
```

For each `critical_findings[].source_check` value, look up the matching section in
[references/alert-response-guide.md](references/alert-response-guide.md) (§1–§5, matching the
table above) for the exact remediation steps — cite them, don't paraphrase from memory.

Priority ladder for this report (derived from the alert group's own severities — all five alert
types are `severity: critical`, so priority here reflects **blast radius**, not alert severity):

- **P0:** Consumer/service down entirely (`CerStatusConsumerDown` with `consumer_up=0`,
  `TenantMappingReaderDynamoDBThrottling`/`5xxErrors` with active throttling/errors, DDB-updater
  workflow `Failed`, or `CellAccountsCritical` at/over threshold) — blocks the affected pipeline
  right now.
- **P1:** Degraded but not fully down (pod restarting but still serving, metric absent rather than
  confirmed `0`, cell approaching but not yet at threshold).
- **P2/P3:** Should not normally reach this report — if you see one, verify Step 3's filter ran
  correctly.

Produce a report with:
1. **Summary line** — total P0/P1 count across all contexts, plus suppressed P2/P3 counts.
2. **Per-alert-type sections** — only for alert types with active findings; cite the `object`,
   `reason`, and `evidence` fields verbatim from `critical.json`.
3. **Remediation** — the specific steps from `references/alert-response-guide.md` for that alert
   type, including the cross-link (to `execute-tenant-mapping-dynamodb-updater` or
   `dynamodb-4-proxy-runbook`) where applicable — do not reimplement those skills' logic inline.
4. **Escalation note** — if `CellAccountsCritical` is firing, explicitly flag that this needs a
   capacity/provisioning decision (not a kubectl fix) per §1 of the reference doc.

Do not editorialize beyond what the JSON evidence supports.

## Cleanup

Findings persist under `/tmp/capybara-platform-health/` for the run (useful for follow-up
inspection). They do not need to be deleted; a re-run for the same context safely overwrites the
same files.
