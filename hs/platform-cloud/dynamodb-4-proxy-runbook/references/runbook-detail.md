# DynamoDB + proxy runbook — reference

## DynamoDB tables (logical names)

Naming in AWS is typically **`{HIREDSCORE_ENVIRONMENT}-{AWS_REGION}-{base}`** (see **tenant-mapping-reader** and proxy handoffs).

| Base name | Role |
|-----------|------|
| **wd-hs-mapping** | WD tenant ID → HS tenant ID |
| **hs-tenant-metadata** | HS tenant metadata (cell, region, brand, etc.) |
| **hs-service-metadata** | Service DNS / routing templates |
| **wd-data-center-metadata** | WD DC → endpoints, `hs_proxy_sni`, regions |
| **wd-network-missaligned-tenants** | Region/DC mismatch cases (egress / update-cps) |

Design-level names in older docs: **WDToHSMapping**, **HSTenantMetadata**, **HSServiceMetadata** — same concepts as above.

## Confluence (HSINFRA / platform)

- **[Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377)** (pageId `4291645377`) — **Git → DynamoDB** (Option C): HSAccountSettings CSV extract, **ddb-updater** CronWorkflows/CronJobs (`--mode regional` / `--mode global`), weekly sync, cross-account IAM (`tenant-metadata-updater`). **This is not** **`/update-cps`** (DynamoDB→CPS).
- **Tenant mapping single source of truth (WIP)** — data model, API Gateway + DynamoDB pattern: page ID `4062195668` (search HSINFRA).
- **Self Service Workday Tenant Mapping** — signup / API flow that updates DynamoDB: page ID `3926929434`.
- **Event-Driven Cross-Account** — references `wd-hs-mapping`, `hs-tenant-metadata` and terragrunt `global/tenant-mapping/dynamodb/`: page ID `4259286048`.

## Git → DynamoDB (Argo) — names and activation

- **Argo CD app:** `wf-tenant-mapping-ddb-updater` — **CronWorkflow** + **WorkflowTemplate** name **`tenant-mapping-ddb-updater`**, namespace **`wf-tenant-mapping-ddb-updater`**.
- **Schedule:** Cron on the CronWorkflow (e.g. **weekly Sunday 09:00** — verify `spec.schedule` in-cluster).
- **Activate:** (1) Wait for cron; (2) **Submit a Workflow** from the same WorkflowTemplate with `execute_mode` = `dry_run` or `execute` and `dplane_account_id` for the tier; (3) After Git changes, prefer a manual **`execute`** run if you cannot wait for the next window.

## Repositories (canonical paths)

| Repo | Document |
|------|----------|
| **proxy-tenant-mapping-rw** | `DEVOPS_HANDOFF.md`, `services/tenant-mapping-reader/QUICKSTART.md`, `services/ddb-updater/README.md` (Git → DynamoDB upload) |
| **wd-reverse-proxy** | `DEVOPS_HANDOFF.md` — DynamoDB dependency, ingress |
| **wd-gateway-proxy** | `DEVOPS_HANDOFF.md` — DynamoDB dependency, egress |
| **HSAccountSettings** | Source YAML / `scripts/extract_all_account_to_csv.py` (ddb-updater input) |

## Tenant Mapping Reader — useful commands

Namespace is commonly **`tenant-mapping-reader`** (confirm in cluster).

```bash
# Logs — DynamoDB errors
kubectl logs -l app=tenant-mapping-reader -n tenant-mapping-reader --tail=200 | grep -i dynamodb

# DynamoDB health endpoint (from a pod)
kubectl exec -it deploy/tenant-mapping-reader -n tenant-mapping-reader -- curl -s http://localhost:8080/health/dynamodb
```

## DynamoDB → CPS sync per tier (`/update-cps`)

**What it is:** **`POST /update-cps`** on Tenant Mapping Reader reads `wd-data-center-metadata`, misaligned tenants, etc., and writes CPS namespace **`HIREDSCORE-INGRESS`**. Invoke it **manually** (port-forward or in-cluster `curl`) on the **correct cluster**. The **open** **wd-reverse-proxy** / **wd-gateway-proxy** / **tenant-mapping-reader** repos **do not** define a CronJob for **`/update-cps`** — that path is **on-demand**. **Scheduled** jobs that **fill DynamoDB from Git** are documented separately ([Capybara — Storage Layer](https://confluence.workday.com/pages/viewpage.action?pageId=4291645377), **ddb-updater**); they **do not** call **`/update-cps`**.

**Per tier:** Each **cluster** below hosts Tenant Mapping Reader with env/region appropriate to that **tier**. Run **`/update-cps` on the cluster that matches the incident** (and repeat for the other region if both US and EU need the same CPS refresh).

| Tier | Region | Cluster |
|------|--------|---------|
| Dev | us-west-2 | `dev-shared-network-us-west-2` |
| Preprod | us-east-1 | `preprod-shared-network-us-east-1` |
| Preprod | eu-central-1 | `preprod-shared-network-eu-central-1` |
| Production | us-east-1 | `production-shared-network-us-east-1` |
| Production | eu-central-1 | `production-shared-network-eu-central-1` |

**Activate sync (example):**

```bash
# 1) Point kubeconfig at the target tier/region cluster
kubectl config use-context <context-for-production-shared-network-us-east-1>

# 2) Confirm Service name (often tenant-mapping-reader)
kubectl get svc -n tenant-mapping-reader

# 3) Local port-forward
kubectl port-forward -n tenant-mapping-reader svc/tenant-mapping-reader 8080:8080

# 4) In another shell — trigger DynamoDB → CPS sync
curl -sS -X POST http://127.0.0.1:8080/update-cps
```

**Validation:** Check HTTP status; `kubectl logs -n tenant-mapping-reader -l app=tenant-mapping-reader --tail=100 | grep -i update_cps` for errors. Prometheus: `cps_update_failure_count_total`, `cps_update_creation_count_total` (see **proxy-tenant-mapping-rw** `DEVOPS_HANDOFF.md`).

**CPS disabled:** If `CPS_BASE_URL` is unset, `/update-cps` returns **503** (`cps_client_not_configured`) — often **dev**. Fix CPS wiring before expecting sync; DynamoDB reads for Envoy still work if IAM/tables are OK.

**In-cluster alternative:** If your platform exposes an internal URL to Tenant Mapping Reader, `curl` that URL instead of port-forward—use the same **`POST /update-cps`** path.

Use **port-forward** or internal DNS as per your environment; authenticate only if your deployment requires it.

## Envoy namespaces (typical)

| Proxy | Namespace (typical) |
|-------|---------------------|
| Ingress | `envoy-ingress-proxy` |
| Egress | `envoy-egress-proxy` |

Confirm in the service’s GitOps/helm values before running destructive commands.
