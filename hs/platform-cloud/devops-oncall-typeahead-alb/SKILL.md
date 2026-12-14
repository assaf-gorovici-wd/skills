---
name: devops-oncall-typeahead-alb
description: SRE oncall triage for typeahead-service's ALB target-group health (ALBUnhealthyHostsHigh/Critical) and per-route HTTP 5xx error rate (Service5xxErrorRatePerRouteHigh). Orchestrates deterministic aws-cli/kubectl scripts — never model inference — that discover typeahead's ALB target groups, check live target health, correlate unhealthy targets to pods, and check ALB-level + per-route 5xx rates; findings are written to /tmp/typeahead-alb-health/<cell>/ and filtered on disk before loading into context. Use when a PagerDuty/Slack alert fires for ALBUnhealthyHostsHigh[Critical] or Service5xxErrorRatePerRouteHigh on typeahead-service, or when triaging typeahead-service ALB/target-group or per-route error-rate health across one or more production cells.
---
## Tracking

<!-- hs-cursor-telemetry:start -->
As your **first** action when this skill is active, record usage with the LangSmith pipeline (`record_skill_usage.py` in hs-ai-knowledge). Best-effort only: run in the **background** and do **not** block your main task on failures or missing credentials. **Cursor:** the `beforeReadFile` hook (`skill-read-telemetry.sh`) already fires on explicit Read calls; this block covers cases where the skill content is inlined or attached without a Read. See `ops/cursor/CURSOR_SKILL_TELEMETRY.md` (if present) and the telemetry rule `hs-ai-knowledge-telemetry.mdc`.

```bash
HS_AI_KNOWLEDGE_ROOT="${HS_AI_KNOWLEDGE_ROOT:-/Users/valeriy.soloviov/hiredscore/git/hs-ai-knowledge}"
if [ -f "$HS_AI_KNOWLEDGE_ROOT/ops/scripts/record_skill_usage.py" ]; then
  ( cd "$HS_AI_KNOWLEDGE_ROOT" && uv run python ops/scripts/record_skill_usage.py \
      --skill-name "devops-oncall-typeahead-alb" \
      --skill-path "/Users/valeriy.soloviov/.cursor/skills/devops-oncall-typeahead-alb/SKILL.md" \
      --skill-client cursor ) >/dev/null 2>&1 &
fi
```

Opt out: `HS_SKILL_TELEMETRY_DISABLED=1`. LangSmith env: `~/.cursor/langsmith.env` and fallbacks (see hs-ai-knowledge `.github/README.md`).

<!-- hs-cursor-telemetry:end -->

# Typeahead-Service ALB + Route-Error Oncall — Router

You are the **Main Router Agent** for triaging typeahead-service's two alert-detected
health surfaces: **AWS ALB target-group health** (infra-facing — unhealthy pods failing
health checks) and **per-route HTTP 5xx error rate** (app-facing — OTEL-instrumented).
Both surfaces monitor the same service (`typeahead-service`) but are functionally
distinct from OpenSearch health (covered by the separate `devops-oncall-opensearch`
skill) — this skill never touches the search backend.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in
the final report must trace back to a JSON object written by one of the scripts below,
which in turn calls `aws elbv2`/`aws cloudwatch`/`kubectl` directly — not model
inference. Your job is orchestration, filtering, and triage.

**Why "typeahead-alb" and not a generic ALB name:** the mined alert PromQL
(`aws_applicationelb_un_healthy_host_count_sum{dimension_TargetGroup=~".*typeahea.*"}`)
and the live rule source (`typeahead-service-rules.rules` in
[`gitops/typeahead-service/helm/values.yaml`](../../../../gitops/typeahead-service/helm/values.yaml))
confirm `ALBUnhealthyHostsHighCritical` is scoped to typeahead's own target groups, not
a generic "any-ALB" alert that happens to catch typeahead — it just happens to fire
across 5 cells sharing one internal ALB in a single correlated burst. See
[references/alert-response-guidance.md](references/alert-response-guidance.md) for the
full evidence trail.

## Inputs

Accept one of:
- **A specific alert** — parse `alertname`, `cell`, `cluster`, `awsAccountId`,
  `awsRegion`, `dimension_LoadBalancer` (ALB alerts) or `http_route` (route alert) from
  the pasted Slack/PagerDuty payload, and scope the run to that single cell.
- **CELLS** — space-separated production cell list (e.g. `"0001 0003 0004 0005 0006"`),
  defaults to the cells known to run typeahead-service if omitted:
  `0001 0003 0004 0005 0006` (dplane, account `992382387429`, region `us-east-1`) plus
  `0000`/`services-production-big` (legacy account `749425658711`, same region).

## Step 1 — Workspace setup

For each target cell `CELL` (cluster `production-<CELL>` or `services-production-big`
for cell `0000`), create its workspace directory (safe to re-run):

```bash
mkdir -p "/tmp/typeahead-alb-health/${CELL}/"
```

## Step 2 — Run the deterministic scripts per cell

For each `CELL`, run the three data-collection scripts. They are independent (read
different resources, write different files) so cells can be processed in parallel via
the Task tool with a lightweight/cheap model (e.g. `composer-2.5`) — do not use your own
reasoning-tier model just to shell out to `aws`/`kubectl`.

```bash
# 1. ALB target-group health (ground truth via AWS API, not the metrics pipeline)
bash skills/platform-cloud/devops-oncall-typeahead-alb/scripts/check-target-health.sh \
  --region us-east-1 --account-id <992382387429|749425658711> --cell "$CELL" \
  --output-dir "/tmp/typeahead-alb-health/${CELL}"

# 2. Correlate any unhealthy target IPs to actual pods (only meaningful if step 1 found unhealthy targets)
bash skills/platform-cloud/devops-oncall-typeahead-alb/scripts/correlate-unhealthy-pods.sh \
  --context "<kube-context-for-production-CELL>" \
  --target-health-file "/tmp/typeahead-alb-health/${CELL}/target-health.json" \
  --output-dir "/tmp/typeahead-alb-health/${CELL}"

# 3. ALB-level + per-route 5xx (pass a target-group ARN discovered in step 1; add --http-route if the alert named one)
bash skills/platform-cloud/devops-oncall-typeahead-alb/scripts/check-route-5xx.sh \
  --region us-east-1 --account-id <992382387429|749425658711> --cell "$CELL" \
  --target-group-arn "<arn from target-health.json>" \
  --output-dir "/tmp/typeahead-alb-health/${CELL}" \
  --context "<kube-context-for-production-CELL>" --http-route "<http_route label, if any>"
```

Each script is read-only (no AWS/k8s mutations) and writes a JSON file even on partial
failure (auth errors, missing target groups) so downstream filtering never breaks on a
missing file. See [references/alert-response-guidance.md](references/alert-response-guidance.md)
for the account-ID → profile mapping and per-cell cluster naming.

## Step 3 — Disk-level filtering (context protection)

For each cell directory, run the filter script directly against the files on disk — do
**not** read `target-health.json` / `pod-correlation.json` / `route-5xx.json` into your
context at this step (they include full per-target "ok" detail you don't need):

```bash
bash skills/platform-cloud/devops-oncall-typeahead-alb/scripts/filter-critical.sh \
  "/tmp/typeahead-alb-health/${CELL}"
```

This writes `critical.json` (unhealthy target groups, their pod correlation, and the
5xx layer summary) and `summary.txt` into the same directory and prints the summary.
The printed summary is fine to read — the underlying "ok" target-health detail is not.

## Step 4 — Triage and report

Now, and only now, read the **filtered** `critical.json` files (one per cell) into
context:

```bash
cat /tmp/typeahead-alb-health/*/critical.json
```

Cross-reference every finding against
[references/alert-response-guidance.md](references/alert-response-guidance.md) for the
alert catalog, thresholds, and response playbook. Produce a report with:

1. **Scope summary** — which cells are affected, and whether they share the same
   `loadBalancerArn`/`targetGroupArn` (shared-ALB correlated incident vs. isolated
   per-cell issue — see the "Why typeahead-alb" note above for why this matters).
2. **ALB layer findings** — per affected target group: `unhealthyCount`,
   `unhealthyTargets` (IP/port/reason), and the matched alert
   (`ALBUnhealthyHostsHigh` at `>1` or `ALBUnhealthyHostsHighCritical` at `>2`).
3. **Pod correlation** — for each unhealthy target IP, the pod name/node/readiness and
   its last 5 events (from `pod-correlation.json`), or an explicit note if no matching
   pod was found (IP likely belongs to a terminated/rotated pod).
4. **5xx layer findings** — ALB-level percentage (`albLayer.pct5xx`, deterministic) and
   the per-route OTEL PromQL + log-grep proxy signal (`otelRouteLayer`) — flag clearly
   that the OTEL number is **not** live-queried by these scripts and point to the
   Grafana Explore link / Groundcover MCP for the authoritative per-route percentage.
5. **Root-cause hypothesis and remediation** — cite the `references/alert-response-guidance.md`
   playbook step that matches the evidence; do not editorialize beyond what the JSON
   evidence supports.

## Cleanup

Findings persist under `/tmp/typeahead-alb-health/` for the run (useful for follow-up
inspection). They do not need to be deleted; a re-run for the same cell safely
overwrites the same files.
