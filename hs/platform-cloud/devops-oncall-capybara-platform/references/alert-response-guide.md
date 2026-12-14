# Capybara Platform — Alert Response Guide

Authoritative per-alert-type reference for the five member alert types of the
**Cell Capacity / CerStatus / TenantMapping (Capybara Platform)** Slack alert group.
All PromQL, labels, and URLs below were mined directly from `raw_attachment.actions`
in the cached alert JSONs for each alert type, environment, and cell — treat this as
the authoritative source over any live re-query.

---

## 1. CellAccountsCritical

| Field | Value |
|---|---|
| **Fires when** | A logical cell's account count reaches/exceeds the **180-account critical threshold** (observed firing value: 181) |
| **PromQL** | `max by (cluster, cell_id, cell_environment, cell_region) (capybara_accounts_per_cell{service="capybara-be", namespace="<capybara-be\|capybara-central>"}) >= 180` |
| **Owner** | `devops`, severity `critical` |
| **Alertgroup** | `capybara-cell-rules.rules` |
| **Scope observed** | preprod + production, both on `cell_id=0003`, `cplane-*-us-east-1` clusters |
| **Dashboard** | `https://grafana.cplane.omcomcom.com/d/capybara-cell-accounts/capybara-cell-accounts?var-cluster=<cluster>&var-namespace=<capybara-be\|capybara-central>&var-datasource=<gc-ds>&viewPanel=2` |
| **Runbook (Confluence)** | `https://confluence.workday.com/pages/viewpage.action?pageId=4328073662` ("Alert Response Matrix") |
| **Owning service** | `capybara-be` (dev/preprod cplane) / `capybara-central` sub-chart `capybara-be` (production cplane) — see `gitops/capybara-be/` and `gitops/capybara-central/` |

**Diagnosis:** run [`scripts/check-cell-capacity.sh`](../scripts/check-cell-capacity.sh) against the affected cplane context. It reads the gauge directly from the pod's `/metrics` and flags any `cell_id` at/near 180.

**Remediation:** this is a **capacity** alert, not a bug — per the alert's own troubleshoot text: *"Cell expansion needed. See Alert Response Matrix in the runbook."* Follow the Confluence runbook above to provision/split capacity to a new cell. This is out of scope for kubectl-level triage; escalate to whoever owns cell provisioning (see `gitops` `.cursor/skills/create-cell` skill for the mechanics of adding a new cell) once the affected `cell_id` is confirmed.

---

## 2. CerStatusConsumerDown

| Field | Value |
|---|---|
| **Fires when** | `consumer_up{consumer_type="cer_status"}` is `0`, or absent, for **10+ minutes** |
| **PromQL** | `consumer_up{consumer_type="cer_status"} == 0 or absent(consumer_up{consumer_type="cer_status"})` |
| **Owner** | `devops`, severity `critical` |
| **Alertgroup** | `cer-status-consumer-rules-10m.rules` (10m evaluation window) |
| **Scope observed** | `dev` (`cplane-dev-us-west-2`) and `production` (`cplane-production-us-east-1`), always in paired bursts across both clusters — suggests a shared upstream cause (deploy/restart) rather than isolated noise |
| **Impact** | CER (cell-event-router) dispatch pipeline stalls at `SUBMITTED` status — per the alert's own troubleshoot text: *"Check consumer logs or Groundcover. Dispatches will not advance past SUBMITTED."* |
| **Owning service** | `cer-status-consumer` Deployment, namespace `cer-status-consumer`, single replica, metrics on `:8000/metrics` (see `k8s_resources/infra-references/cer-status-consumer/helm/values.yaml`) |
| **Depends on** | SQS queue `<environment>-cer-status-events`; HMAC secret `cer-status-hmac` (from `common/devops/cer-status/hmac`); calls `CAPYBARA_STATUS_URL=http://capybara-be.capybara-central.svc.cluster.local` |

**Diagnosis:** run [`scripts/check-cer-status-consumer.sh`](../scripts/check-cer-status-consumer.sh). It checks pod health (crashloop/restarts/not-ready), reads `consumer_up` off `/metrics`, and can optionally check SQS backlog with `--check-sqs --queue-url <url>` if you have the queue ARN/URL handy.

**Remediation:**
1. If the pod is crashlooping/OOM — check `kubectl -n cer-status-consumer logs <pod> --previous` for the panic; common causes per the deployment: missing/rotated `HMAC_SECRET`, or the downstream `CAPYBARA_STATUS_URL` (capybara-be in capybara-central namespace) being unreachable/5xx-ing (cross-check with the `TenantMappingReaderHTTP5xxErrors`/capybara-be alerts if they fired around the same time).
2. If the pod is `Running`/`Ready` but `consumer_up=0` — the SQS client itself may be stuck; restart the deployment (`kubectl -n cer-status-consumer rollout restart deployment/cer-status-consumer`) and re-check `consumer_up` after it stabilizes.
3. There is also a companion **warning**-severity rule `CerStatusConsumerHighFailureRate` (>10% failure rate for 10m) on the same service — if that's firing too, the consumer is up but failing most messages (HMAC or Capybara API issue), which is a different failure mode than "down".

---

## 3. TenantMappingDdbUpdaterWorkflowFailed

| Field | Value |
|---|---|
| **Fires when** | The `wf-tenant-mapping-ddb-updater` Argo Workflow enters `Failed` phase |
| **PromQL** | `increase(argo_workflows_total_count{exported_namespace="wf-tenant-mapping-ddb-updater", phase="Failed"}[1h]) > 0` |
| **Owner** | `devops`, severity `critical` |
| **Alertgroup** | `tenant-mapping-ddb-updater.rules` |
| **Scope observed** | preprod only, both cplane regions (`us-east-1`, `eu-central-1`) firing within the same second — likely one scheduled CronWorkflow run failing in both regions simultaneously |
| **Namespace** | `argo` (controller-level job/service labels) but the workflow itself runs in `wf-tenant-mapping-ddb-updater` |
| **Source** | `ops-workflows/workflows/platform-cloud/wd-tenant-mapping/ddb-updater/` — WorkflowTemplate + CronWorkflow both named `tenant-mapping-ddb-updater`; schedule `0 9 * * 0` (Sunday 09:00), `concurrencyPolicy: Forbid`; `podGC.strategy: OnPodCompletion`, `deleteDelayDuration: 1h` (**pod logs disappear ~1h after completion** — check the `updater-logs` S3 artifact if you're investigating after that window) |
| **What it does** | Clones `HSAccountSettings`, runs `extract_all_account_to_csv.py`, then `upload_all_accounts_to_dynamodb.py` (regional pass always; a **global** pass only for production+us-east-1, preprod+us-east-1, dev+us-west-2) |

**Diagnosis:** run [`scripts/check-ddb-updater-workflow.sh`](../scripts/check-ddb-updater-workflow.sh) against the affected cplane context. It lists recent `Failed`/`Error` Workflow CRs in `wf-tenant-mapping-ddb-updater`, extracts `status.message` and the failing step name, and best-effort tails the pod's logs (works only within the 1h GC window — after that, pull the `updater-logs` artifact from the Argo Workflows UI instead).

**Common root causes** (per the workflow's own steps):
- `HSAccountSettings` clone failure (SSH key rotation, branch protection) — step `process-and-update` → `hs-account-settings` artifact.
- `extract_all_account_to_csv.py` failure — bad account YAML in `HSAccountSettings`.
- `upload_all_accounts_to_dynamodb.py` failure — IAM (`tenant-metadata-updater` tag-based trust), or DynamoDB throttling on the *target* tables (`hs-tenant-metadata`, `wd-tenant-metadata`, `wd-hs-mapping`, plus `-global-*` variants) during the write pass. If this correlates with a `TenantMappingReaderDynamoDBThrottling` firing around the same time, the same tables may be under load from both reads (tenant-mapping-reader) and this workflow's writes.
- `yq-git` step failure (only runs on `execute` with changes) — Git push conflict on `k8s_resources` `master`.

**Remediation:** fix the underlying root cause (Git, IAM, or DynamoDB capacity) first. Then **do not** implement a manual re-trigger here — use the **[`execute-tenant-mapping-dynamodb-updater`](../../execute-tenant-mapping-dynamodb-updater/SKILL.md)** skill to re-run the workflow with the correct per-environment `execute_mode`/`dplane_account_id` parameters (it already has these hardcoded and wired to the Capybara cell-event-router MCP trigger path). Only wait for the next Sunday 09:00 cron if the data staleness is not urgent.

---

## 4. TenantMappingReaderDynamoDBThrottling

| Field | Value |
|---|---|
| **Fires when** | Any DynamoDB `Throttling`/`ProvisionedThroughputExceededException` client error in a 5-minute window (observed: 12 errors) |
| **PromQL** | `sum(increase(dynamodb_client_errors_count_total{error_type=~".*Throttling.*\|.*ProvisionedThroughputExceededException.*"}[5m])) > 0` |
| **Owner** | `devops`, severity `critical` |
| **Alertgroup** | `tenant-mapping-reader-alerts` |
| **Scope observed** | preprod, `shared-network` cell, `preprod-shared-network-us-east-1` cluster |
| **Owning service** | `tenant-mapping-reader`, namespace `tenant-mapping-reader`, on `*-shared-network-*` clusters (not cplane) |
| **Tables it reads** (read-only IAM: `GetItem`/`BatchGetItem`/`Query`/`Scan`/`DescribeTable`/`ListTables`) | `<env>-<region>-wd-hs-mapping`, `-hs-tenant-metadata`, `-hs-service-metadata`, `-wd-tenant-metadata`, `-wd-data-center-metadata`, `-wd-network-missaligned-tenants` (see `k8s_resources/clusters/<shared-network-cluster>/tenant-mapping-reader/helm/values.yaml`) |

**This is producer-side health** (the reader service's own DynamoDB client), **not** the WD Envoy proxy consumer side — for `CACHE_LOAD_FAILED`/`TENANT_NOT_FOUND` symptoms on ingress/egress proxies, use **[`dynamodb-4-proxy-runbook`](../../dynamodb-4-proxy-runbook/SKILL.md)** instead; don't duplicate that investigation here.

**Diagnosis:** run [`scripts/check-tenant-mapping-reader.sh`](../scripts/check-tenant-mapping-reader.sh) against the shared-network context. It checks pod health, hits `/health/dynamodb`, and samples `dynamodb_client_errors_count_total` off `/metrics` (note: the script reads a raw cumulative counter, not a rate — take two snapshots ~5 minutes apart to confirm an active increase, matching the alert's own `increase(...)[5m]` semantics).

**Remediation:**
1. Check whether the table(s) above are in **on-demand** or **provisioned** capacity mode via the AWS console/CLI (`aws dynamodb describe-table --table-name <table>`). If provisioned and consistently near the limit, either switch to on-demand or raise `ReadCapacityUnits`.
2. Check for a hot-partition pattern (e.g. one tenant/account driving disproportionate `Query`/`Scan` traffic) — `Scan` on `wd-network-missaligned-tenants` is the most likely broad-scan offender given the IAM grants.
3. If throttling coincides with a `TenantMappingDdbUpdaterWorkflowFailed` firing on the same tables (this workflow **writes** to the same `hs-tenant-metadata`/`wd-tenant-metadata`/`wd-hs-mapping` tables), the write burst from the DDB-updater workflow may be starving reads — consider whether the workflow's `--mode global` pass and the reader's traffic are contending, and stagger if so.
4. Once fixed, no manual cache-refresh is normally needed on the reader side for a *capacity* fix (unlike the proxy consumer side in `dynamodb-4-proxy-runbook` §4 Step D) — throttling errors should simply stop as capacity/hot-partition pressure clears.

---

## 5. TenantMappingReaderHTTP5xxErrors

| Field | Value |
|---|---|
| **Fires when** | More than **10** HTTP 5xx responses in a 5-minute window (observed: 12) |
| **PromQL** | `sum(increase(http_server_request_count_total{http_status_code=~"5.."}[5m])) > 10` |
| **Owner** | `devops`, severity `critical` |
| **Alertgroup** | `tenant-mapping-reader-alerts` |
| **Scope observed** | preprod, `shared-network` cell, `preprod-shared-network-us-east-1` cluster |
| **Owning service** | `tenant-mapping-reader` HTTP API (`POST /get-tenant-mapping-data`, per `dynamodb-4-proxy-runbook` §2) |
| **Alertmanager** | `vmalertmanager-shared-network.us-east-1.preprod.omcomcom.com`, receiver `victoria-metrics-alertmanager-ops-devops_critical` |

**Diagnosis:** run [`scripts/check-tenant-mapping-reader.sh`](../scripts/check-tenant-mapping-reader.sh) (same script as §4 — it checks both metrics in one pass since they share a service/namespace). It samples `http_server_request_count_total{http_status_code=~"5.."}` off `/metrics`.

**Remediation:**
1. **Most common cause: upstream DynamoDB throttling** (see §4) — if `TenantMappingReaderDynamoDBThrottling` is also firing, fix that first; 5xx is likely a symptom of the reader failing to serve `/get-tenant-mapping-data` when DynamoDB calls error out.
2. If DynamoDB is healthy, check pod logs directly: `kubectl -n tenant-mapping-reader logs <pod> --tail=200` for stack traces (bad request payloads from a specific proxy, unhandled exceptions, OOM).
3. If a **rollout/deploy** just happened, this may be transient (new pods still warming DynamoDB connections) — check `kubectl -n tenant-mapping-reader rollout status deployment/tenant-mapping-reader` and whether 5xx correlates with pod age.
4. **Downstream impact:** sustained 5xx here degrades Envoy ingress/egress proxy tenant lookups (`CACHE_LOAD_FAILED`) — coordinate with **[`dynamodb-4-proxy-runbook`](../../dynamodb-4-proxy-runbook/SKILL.md)** §4 Step D if proxies need a controlled rollout/cache refresh after this is fixed.

---

## Cross-links summary

| Overlap | This skill's scope | Delegate to |
|---|---|---|
| Re-triggering `wf-tenant-mapping-ddb-updater` | Diagnose *why* it failed | **[`execute-tenant-mapping-dynamodb-updater`](../../execute-tenant-mapping-dynamodb-updater/SKILL.md)** — triggers it with the correct env parameters |
| WD Envoy proxy symptoms (`TENANT_NOT_FOUND`, `CACHE_LOAD_FAILED`, `DATA_CENTER_NOT_FOUND`) | Diagnose the **producer** (tenant-mapping-reader's own DynamoDB/HTTP health) | **[`dynamodb-4-proxy-runbook`](../../dynamodb-4-proxy-runbook/SKILL.md)** — consumer-side (Envoy) symptoms, `/update-cps` sync, cache refresh rollouts |
| Cell provisioning/expansion mechanics | Detect the capacity threshold breach | `gitops` repo `.cursor/skills/create-cell/SKILL.md` (adding a new cell) |
