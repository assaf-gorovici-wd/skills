---
name: dynamodb-4-proxy-runbook
description: >-
  Runbook for DynamoDB tenant mapping issues affecting WD Envoy proxies (ingress/egress): verify tables, fix or republish
  mappings, run DynamoDB→CPS sync (/update-cps) per environment tier and region, sync CPS when needed, and roll proxies or
  tenant-mapping-reader so caches reinitialize from DynamoDB gracefully. Use when TENANT_NOT_FOUND, CACHE_LOAD_FAILED,
  DATA_CENTER_NOT_FOUND, SERVICE_NOT_FOUND, or after mapping changes that require consumers to refresh.
---

# DynamoDB for WD Proxies — runbook

You guide **Platform / SRE** through **tenant mapping stored in DynamoDB** and how **Envoy ingress/egress proxies** (plus **Tenant Mapping Reader**) consume it. At **request time**, proxies read **DynamoDB** via Tenant Mapping Reader (no embedded mappings). **How** some tables are **filled**—especially **account / tenant metadata** derived from Git—is separate: see **§2.1** and [Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377).

## 1. When this skill applies

| Trigger | Typical cause |
|--------|----------------|
| `TENANT_NOT_FOUND` | Missing or wrong row in **wd-hs-mapping** (WD→HS) |
| `SERVICE_NOT_FOUND` | Missing **hs-service-metadata** (ingress) |
| `DATA_CENTER_NOT_FOUND` | Missing WD/DC metadata (egress path) |
| `CACHE_LOAD_FAILED` | Tenant Mapping Reader unreachable, DynamoDB denied/throttled, or network |
| After **mapping or DC metadata** change | Consumers may need **rollout** so in-memory caches align (see §5) |

For **dashboards and log correlation**, delegate detail to **[envoy-ingress-proxy-oncaller](../envoy-ingress-proxy-oncaller/SKILL.md)** or **[envoy-egress-proxy-oncaller](../envoy-egress-proxy-oncaller/SKILL.md)** as appropriate.

## 2. Architecture (short)

1. **DynamoDB** — `{env}-{region}-*` tables (see [references/runbook-detail.md](references/runbook-detail.md)).
2. **Tenant Mapping Reader** (`tenant-mapping-reader` namespace) — HTTP API `POST /get-tenant-mapping-data`; reads DynamoDB.
3. **Envoy + WASM** — Calls Tenant Mapping Reader on cache miss and during initialization; errors surface as above codes.

**CPS:** `POST /update-cps` syncs **DynamoDB → CPS** (WD DC metadata, misaligned tenants) for Galahad/ingress config—it does **not** replace fixing DynamoDB for proxy lookups.

### 2.1 Git → DynamoDB fill (CronWorkflows / `ddb-updater`)

**Canonical doc:** [Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377) (HSINFRA, pageId `4291645377`).

Per that page, **routing metadata in DynamoDB** (e.g. **`hs-tenant-metadata`** / `{env}-global-hs-tenant-metadata`) is a **derived** view: **Git** (`tenant.yaml` / account YAML) is the **source of truth**. **Argo CronWorkflows** (and related automation) run the sync on a schedule; latency is **at most one schedule interval** unless you run it manually (often **weekly** in docs and in practice).

**Pipeline (simplified):**

1. **HSAccountSettings:** `scripts/extract_all_account_to_csv.py` produces CSVs.
2. **proxy-tenant-mapping-rw:** `services/ddb-updater/` — `upload_all_accounts_to_dynamodb.py` uploads CSVs to DynamoDB (`--execute`). Supports **`--mode regional`** (per-region tables) vs **`--mode global`** (e.g. `{env}-global-*` tables, cross-account writes to dplane per the Confluence diagram).

**IAM:** Cross-account writes use tag-based trust (**`tenant-metadata-updater`**) as described on the Confluence page.

#### Deployment (names only — no YAML)

| Concept | Typical value |
|--------|----------------|
| **Argo CD application** | `wf-tenant-mapping-ddb-updater` (Helm chart for workflows) |
| **Kubernetes resources** | **CronWorkflow** and **WorkflowTemplate** both named **`tenant-mapping-ddb-updater`** |
| **Namespace** | **`wf-tenant-mapping-ddb-updater`** (workflow namespace, not the Envoy or TMR namespaces) |
| **Container image** | **`tenant-mapping-ddb-updater`** (bundles extract + `upload_all_accounts_to_dynamodb.py`) |
| **Git repos used in workflow** | **HSAccountSettings** (extract); optional automation may touch **k8s_resources** (e.g. ingress-proxy version bumps after a successful apply) |
| **Per-environment wiring** | Labels/parameters set **`HIREDSCORE_ENVIRONMENT`** (e.g. dev/preprod/production) and **`dplane_account_id`** for DynamoDB table ARNs—values differ by tier |

**Regional vs global in one run:** The workflow runs a **regional** pass for the cluster’s env/region, then a **global** pass **only** for specific **(environment, region)** pairs (e.g. dev **us-west-2**, preprod/prod **us-east-1** in one standard layout) so global tables are not written from every region blindly.

#### How to activate it

| Mode | What to do |
|------|------------|
| **Scheduled** | Rely on the **CronWorkflow** (example schedule: **Sunday 09:00** in one dev deployment—confirm **`spec.schedule`** on the CronWorkflow in **your** cluster). `concurrencyPolicy: Forbid` avoids overlapping runs. |
| **Manual (on demand)** | In the **Argo Workflows** UI for that cluster: **submit a Workflow** from the **`tenant-mapping-ddb-updater`** WorkflowTemplate (same template the CronWorkflow uses), or use **`argo submit`** / API with the same parameters. Set **`execute_mode`** to **`dry_run`** to diff only, or **`execute`** to apply DynamoDB changes; set **`dplane_account_id`** to the dplane account for that environment. |
| **Agent / Capybara trigger** | To run the same workflow via **Capybara cell event router** (built-in env parameters and Slack notification), see **[execute-tenant-mapping-dynamodb-updater](../execute-tenant-mapping-dynamodb-updater/SKILL.md)**. |
| **After Git fixes** | Merge/fix **HSAccountSettings** (and any SoT repos your process uses), then either **wait for the next cron** or **trigger a manual run** with **`execute`** so DynamoDB catches up without waiting a week. |

**Do not confuse with §3:** **`/update-cps`** pushes **DynamoDB → CPS** (Galahad). The **Git → DynamoDB** jobs **do not** call Tenant Mapping Reader; they **write** DynamoDB from CSV/Git. WD↔HS mapping tables may be populated by **other** processes (self-service, IaC)—still use the approved runbook for the table in question.

## 3. DynamoDB → CPS sync — activate per tier

**“Tier”** here means **deployment environment** (dev / preprod / production) plus **region** (US vs EU). Each tier runs its **own** Tenant Mapping Reader in a **named cluster**; that instance reads DynamoDB using its **`HIREDSCORE_ENVIRONMENT`** and **`AWS_REGION`** (table prefix matches that tier).

The **sync process** is **`POST /update-cps`**: it reads DC/misaligned-tenant rows from DynamoDB and pushes configs to CPS (`HIREDSCORE-INGRESS`). You must **run it against the Tenant Mapping Reader that matches the tier** you are fixing.

### 3.1 Pick cluster (tier × region)

| Tier | Cluster(s) (use the one in the affected region) |
|------|-----------------------------------------------|
| **Dev** | `dev-shared-network-us-west-2` |
| **Preprod** | `preprod-shared-network-us-east-1`, `preprod-shared-network-eu-central-1` |
| **Production** | `production-shared-network-us-east-1`, `production-shared-network-eu-central-1` |

(Source: **proxy-tenant-mapping-rw** `DEVOPS_HANDOFF.md` — Environment-Specific Information.)

If DC metadata must be reflected in **both** US and EU, invoke **`/update-cps` once per region** (each cluster’s Tenant Mapping Reader).

### 3.2 Activate sync (manual)

1. `kubectl config use-context <context-for-target-cluster>` (or pass `--context` on every command).
2. Confirm the service name: `kubectl get svc -n tenant-mapping-reader` (often **`tenant-mapping-reader`**).
3. Port-forward: `kubectl port-forward -n tenant-mapping-reader svc/<service-name> 8080:8080`
4. Trigger sync: `curl -X POST http://127.0.0.1:8080/update-cps`
5. Verify: HTTP success, then check pod logs for CPS errors; watch metrics such as `cps_update_failure_count_total` (see handoff).

**Prerequisites on that deployment:** `CPS_BASE_URL` and Dovah (JWT) where required. If CPS is not configured, **`/update-cps` returns 503** — common in **dev**; do not treat as DynamoDB corruption.

**Note:** **`/update-cps`** is **manual or CI-triggered** in operations practice; it is **not** the same as the **Git → DynamoDB** **CronWorkflows** in **§2.1**.

Full copy-paste patterns and guardrails: [references/runbook-detail.md](references/runbook-detail.md).

## 4. Runbook: fix or “redeploy” mapping

### Step A — Confirm it is a data problem

1. From handoff symptoms, decide: **missing tenant**, **missing service**, **DC metadata**, or **infra** (DynamoDB/TMR down).
2. **Validate rows** in the correct **environment and region** tables (AWS Console or approved tooling)—see reference doc for table list and logical names (`wd-hs-mapping`, `hs-tenant-metadata`, `hs-service-metadata`, `wd-data-center-metadata`, `wd-network-missaligned-tenants`).

### Step B — Authoritative change (DynamoDB)

- **Account / tenant metadata (global tables):** Git → scheduled **ddb-updater** (see **§2.1** and [Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377)); fix **Git** or re-run the sync pipeline after failures (alerts: consecutive sync failures, stale >8 days per doc).
- **Other definitions:** Confluence **HSINFRA** — e.g. *Design Tenant Mapping Single Source of Truth*, *Self Service Workday Tenant Mapping*; IaC under **terragrunt** `global/tenant-mapping/dynamodb/` (see Event-Driven / platform docs).
- Apply changes through your team’s **approved process** (GitOps PR, onboarding runbook, or operations procedure)—**do not** instruct ad-hoc production writes unless the runbook for that env allows it.

### Step C — CPS sync (when Galahad / ingress DC config must match DynamoDB)

After DynamoDB rows are correct, use **§3** to run **`/update-cps`** on the **matching tier/region** Tenant Mapping Reader(s).

### Step D — Graceful refresh on the proxy path

Proxies and WASM caches **reload mapping via Tenant Mapping Reader** after restarts or as requests miss cache.

1. **Preferred:** Rely on **normal rolling updates** (Argo/GitOps deploy of `wd-reverse-proxy` / `wd-gateway-proxy` or Tenant Mapping Reader)—new pods **initialize** and **pull** fresh data from DynamoDB through Tenant Mapping Reader without a bulk “dump” into DynamoDB from the proxy.
2. **If stale cache or incident after DynamoDB fix:** Coordinate a **controlled rollout** (restart or redeploy) of **tenant-mapping-reader** and/or **Envoy** deployments in the affected cluster/namespace so all replicas **re-read** from DynamoDB. Follow **per-environment** change windows and **pod disruption** rules documented in the service handoffs.
3. **Verify:** Tail logs for DynamoDB errors; hit health (`/health/dynamodb` on Tenant Mapping Reader); replay a failing tenant in a **canary** request if available.

## 5. Escalation and references

| Need | Where |
|------|--------|
| On-demand **`tenant-mapping-ddb-updater`** when mappings are **missing**, **wrong**, or **stale** after Git fixes (before or instead of waiting for cron) | **[execute-tenant-mapping-dynamodb-updater](../execute-tenant-mapping-dynamodb-updater/SKILL.md)** |
| Full table list, kubectl snippets, Confluence pointers | [references/runbook-detail.md](references/runbook-detail.md) |
| Git → DynamoDB CronWorkflows, `ddb-updater`, Option C | [Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377) |
| Ingress proxy metrics/logs | [envoy-ingress-proxy-oncaller](../envoy-ingress-proxy-oncaller/SKILL.md) + **wd-reverse-proxy** `DEVOPS_HANDOFF.md` |
| Egress proxy metrics/logs | [envoy-egress-proxy-oncaller](../envoy-egress-proxy-oncaller/SKILL.md) + **wd-gateway-proxy** `DEVOPS_HANDOFF.md` |
| Tenant Mapping Reader API, alerts, `/update-cps` | **proxy-tenant-mapping-rw** `DEVOPS_HANDOFF.md` |

## 6. Guardrails

- **Do not** claim DynamoDB was “redeployed” inside the proxy—**data** is corrected in **DynamoDB**; **services** are **restarted/rolled** to refresh caches.
- **Do not** invent AWS account IDs, table names, or `kubectl` contexts—use the cluster/env names from the user’s handoff or repo.
- **Do not** mix up **Git → DynamoDB** (**ddb-updater** / CronWorkflows, **§2.1**) with **DynamoDB → CPS** (**`/update-cps`**, **§3**).
- If the issue is **upstream Workday** or **Galahad** only, say so and **escalate** per handoff—do not treat as a DynamoDB-only fix.
