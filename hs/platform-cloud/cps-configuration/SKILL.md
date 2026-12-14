---
name: cps-configuration
description: Guide through Workday CPS (Configuration Propagation System) tasks including HiredScore HIREDSCORE-INGRESS namespace, schema design, metadata YAML, environment vs tenant-specific config, ServiceSNI (HiredScore Proxy), CRUD via REST API or WMU, hierarchical query filtering, SNI resolution, SUV setup, and troubleshooting. Use when the user mentions CPS, configuration propagation, CPS metadata, CPS schema, HiredscoreProxyTenantMappingConfiguration, HIREDSCORE-INGRESS, wd5-impl tenant override, WMU configuration, CPS SUV, or CPS troubleshooting.
---

# CPS Configuration

Guide through Workday CPS (Configuration Propagation System) tasks, with focus on HiredScore tenant mapping and WD↔HS Egress/Ingress.

---

## Main Flow: Galahad Uses CPS for HiredScore Network Configuration

**Galahad uses CPS to get the HiredScore network configuration** — specifically the ServiceSNI that tells Galahad where to route requests.

```mermaid
sequenceDiagram
    participant Client
    participant Galahad
    participant CPS
    participant HSProxy as HiredScore Proxy
    participant ALB as Cell ALB
    participant Pods as Service Pods

    Client->>Galahad: Request
    Galahad->>CPS: Query (get SNI for tenant + env)
    CPS-->>Galahad: ServiceSNI (HiredScore Proxy hostname)
    Galahad->>HSProxy: Forward request (WD-Venice-SNI header)
    HSProxy->>ALB: Route to tenant's Cell ALB
    ALB->>Pods: Forward to target service
    Pods-->>ALB: Response
    ALB-->>HSProxy: Response
    HSProxy-->>Galahad: Response
    Galahad-->>Client: Response
```

| Step | What happens |
|------|--------------|
| **Client → Galahad** | Workday client sends request to Galahad |
| **Galahad → CPS** | Galahad queries CPS (by tenant + env) to get `serviceSNI` |
| **CPS → Galahad** | CPS returns HiredScore Proxy SNI (from HIREDSCORE-INGRESS config) |
| **Galahad → HiredScore Proxy** | Galahad forwards request with `WD-Venice-SNI` header |
| **HiredScore Proxy → Cell ALB** | Proxy routes to the correct tenant's Cell ALB |
| **Cell ALB → Pods** | ALB forwards to the target service pods |

---

## When to Use

- CPS, configuration propagation, CPS metadata, schema, query, filter
- Tenant mapping configuration, HiredscoreProxyTenantMappingConfiguration
- **HIREDSCORE-INGRESS** namespace, ServiceSNI, environment vs tenant-specific config
- WMU configuration, CPS SUV, CPS on SUV, SUV CPS Core
- CPS troubleshooting, Venice linkage, SNI resolution

---

## CPS Basics

### What CPS Is

- Replaces Environment Manager Service (EMS)
- Central configuration for environments, tenant groups, tenants
- Used by Galahad for Egress destination selection (Venice SNI)
- Propagation times <1 min in large environments

### CPS Path Pattern

```
/v1/config/{service-config}/{environment}/{tenant}/namespace/{namespace}
```

Example:
```
/v1/config/HiredscoreProxyTenantMappingConfiguration/wd5-impl/super/namespace/HIREDSCORE-INGRESS
```

### CPS Endpoints by Environment

| Environment | Endpoint (Venice SNI) | Service ID | Use |
|-------------|----------------------|------------|-----|
| **Dev/SVT** | `https://cps-core.svt.virtual.awswd` | `cbf78ffe3788480d8e465167e9756fa2` | Dev testing |
| **Prod** | `https://cps-core.prod.virtual.awswd` | `f308fe1280fb41b58aef8944233f177b` | Preprod/Production |
| **FedRAMP** | `https://cps-core.prod.fedramp.virtual.awswd` | `bdaa63fb6434485eb3d91d3d91ec435e` | FedRAMP tenants |

**Dev testing with SVT:** Venice linkage uses `cbf78ffe...` (cps-core.svt.virtual.awswd). Prod/preprod use `f308fe...`.

### Galahad CPS Lookup Logic by Tier

| Tier | Config name(s) Galahad queries | Order |
|------|-------------------------------|-------|
| **SUV** | `suv` only | Single lookup: name = `suv` |
| **Production / Preprod** | `<wd-environment>-<tenant-id>` then `<wd-environment>` | 1. Tenant-specific; 2. Env default if 404 |

Galahad uses the first non-404 result.

---

## HIREDSCORE-INGRESS Namespace

**Namespace:** `HIREDSCORE-INGRESS`

Use this namespace for CPS configurations that control how Workday routes requests to the HiredScore Proxy (Egress: WD→HS).

### Namespace vs WD Environment

| Concept | Meaning |
|---------|---------|
| **Namespace** | CPS container for configs (e.g. `HIREDSCORE-INGRESS`, `IMPL`). Like a folder. |
| **WdEnvironmentName** | Property on config: which WD logical environment it applies to (WD5-IMPL, WD5-PROD, wd5-svt). |

### Config Key Patterns

| Config Key Pattern | Scope | Use Case |
|-------------------|-------|----------|
| **`<wd-environment>`** | All tenants in the environment | Default for every tenant (e.g. `wd5-impl`) |
| **`<wd-environment>-<tenant-id>`** | Specific tenant only | Override when **misalignment** between WD tenant location and HiredScore location |

**SUV:** Config name is always `suv` — no env/tenant hierarchy applies.

---

## Dev Testing Options

| Option | When | Auth |
|--------|------|------|
| **Venice linkage** | HiredScore dev (Kubernetes) → CPS SVT | Alpaca/Dovah JWT via sidecar |
| **SUV tunnel** | Local dev, no Venice | `authentication: ID 123` |

**Venice (dev cell):** Create linkage to `cps-core.svt.virtual.awswd` (Service ID `cbf78ffe...`). Set `CPS_BASE_URL=https://cps-core.svt.virtual.awswd`. Use Dovah sidecar for JWT.

**SUV:** SSH tunnel `ssh -A -L 17060:localhost:17060 root@<suv>.workdaysuv.com`. Base URL `http://localhost:17060` (path `/v1`). Swagger: `http://localhost:17060/swagger-ui.html`.

**API path note:** Direct tunnel uses `/v1/configs/...`. Via SUV gateway hostname uses `/cps-core/v1/configs/...`.

**Required header:** `authentication: <JWT or ID 123>` for all CPS API calls. **`x-tenant` is NOT required** for config CRUD, namespaces, or types.

For full curl examples, namespace management, WMU usage, and schema YAML, see [references/api-reference.md](references/api-reference.md).

---

## SUV Initialization

Use `scripts/init-cps-suv.sh` to initialize CPS on a fresh SUV in one step. The script runs **on the SUV** (needs `docker` for Galahad restart).

```bash
# 1. Copy the script to the SUV
scp scripts/init-cps-suv.sh root@<suv-instance-id>.workdaysuv.com:/root/init-cps-suv.sh

# 2. SSH into the SUV
ssh -A root@<suv-instance-id>.workdaysuv.com

# 3. Run it
chmod +x /root/init-cps-suv.sh
./init-cps-suv.sh
```

For Docker commands, Galahad log inspection, and container restart procedures, see [references/suv-operations.md](references/suv-operations.md).

**ServiceSNI on SUV:** Galahad on a SUV may require the **full URI** (`https://hostname`) instead of hostname-only. Without the scheme, Galahad treats it as a relative path and fails with `Cannot determine request scheme`. See [references/api-reference.md — SUV ServiceSNI Absolute URI](references/api-reference.md#suv-servicesni-absolute-uri).

---

## tenant-mapping-reader: CPS Sync

The **tenant-mapping-reader** service syncs DynamoDB → CPS via `POST /update-cps`:

1. **Read** `wd-data-center-metadata` (wd_data_center_id, hs_proxy_sni)
2. **Validate** namespace `HIREDSCORE-INGRESS` exists (create if missing)
3. **For each row:** Create/update CPS config — type `HiredscoreProxyTenantMappingConfiguration`, name = `wd_data_center_id`, ServiceSNI = hs_proxy_sni
4. **For network-misaligned tenants** (from `wd-network-missaligned-tenants`): Create config name `<WDEnvironment>-<WDTenant-id>` with override ServiceSNI

**Config:** Uses Dovah/Alpaca JWT (no static auth). `CPS_BASE_URL`, `CPS_BASE_PATH=/v1`, `DOVAH_SIDECAR_HOST=localhost`, `DOVAH_SIDECAR_PORT=50010`.

---

## Venice Linkage & OPA Policy

For HiredScore dev → CPS SVT, create Venice linkage to `cps-core.svt.virtual.awswd` (Service ID `cbf78ffe3788480d8e465167e9756fa2`). OPA must allow it — in `venice-api-opa-policies/policies-dev/linkages.rego`:

- Ingress tags: `environment=dev`, `organization=hiredscore`, `cell=shared-network`
- Destination: `cbf78ffe3788480d8e465167e9756fa2`
- Operations: `create_linkage`, `delete_linkage`

---

## Alpaca & CPS Allowlist

CPS Core uses **Alpaca JWT** auth. Services must be in the CPS allowlist (`wd.cps.core.allowlist.authorized.services` in cps-core `application.properties`). HiredScore uses entity `hiredscore`. To add a service: clone Jira EC-14497 template or PR to [cps-core repo](https://bitbucket.workday.com/projects/OMSCLD/repos/cps-core/); add `hiredscore` to the allowlist line.

**401 with valid JWT** → service not in allowlist.

---

## Troubleshooting

### Diagnostic Sequence

Before diving into specific issues, run this quick check (SSH tunnel open):

```bash
# 1. CPS reachable?
curl -s -o /dev/null -w "%{http_code}" 'http://localhost:17060/v1/namespaces' -H 'authentication: ID 123'

# 2. Namespace exists?
curl -s 'http://localhost:17060/v1/namespaces' -H 'authentication: ID 123' | jq '.[] | select(.name=="HIREDSCORE-INGRESS")'

# 3. Schema deployed? (no /v1/types endpoint — query configs of the type instead)
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' -H 'authentication: ID 123' | jq

# 4. Config exists?
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123' | jq
```

If CPS config exists but Galahad still fails, check the **application logs** (not `docker logs`):

```bash
docker exec galahad sh -c 'tail -500 /usr/local/workday-galahad/logs/galahad.log | grep -iE "cps|hiredscore|SNI|endpoint|error|URI|scheme"'
```

See [references/suv-operations.md](references/suv-operations.md) for full log inspection guidance.

### Common Issues

| Issue | Likely Cause | Action |
|-------|--------------|--------|
| Certificate / SSL errors | Missing Venice linkage | Verify Venice linkage for source→destination |
| Unknown host | Missing Venice linkage | Check Venice config for HiredScore Proxy SNI |
| 404 on CPS query | Config missing or wrong path | Confirm namespace `HIREDSCORE-INGRESS`, env, tenant |
| Wrong region routing | Misalignment, no tenant override | Add `<wd-environment>-<tenant-id>` override |
| High latency | Network / Venice hops | Normal cross-env latency; check caching (TTL) |
| 401 Unauthorized | Auth missing or invalid | SUV: use `authentication: ID 123`; prod: Alpaca JWT |
| 401 with valid JWT | Service not in CPS allowlist | Add to `wd.cps.core.allowlist.authorized.services` |
| Unknown configuration type | Schema not deployed | Query `/v1/configs/{type}?namespace=...` — error means schema missing. Deploy via `cps-metadata` repo. No `/v1/types` endpoint exists |
| "Namespace does not exist" on create | SVT namespace not writable | Use `INTERNAL`, `IMPL`, or create via `POST /v1/namespaces` |
| 415 Unsupported Media Type on DELETE | Wrong DELETE endpoint or missing header | Use `DELETE /v1/configs` with body (JSON array), not URL path. Include `Content-Type: application/json` |
| `Cannot determine request scheme` in galahad.log | SUV: ServiceSNI missing `https://` prefix | Set `ServiceSNI` to full URI (`https://hostname`) on SUV — see [api-reference.md](references/api-reference.md#suv-servicesni-absolute-uri) |
| CPS config exists but Galahad ignores it | Galahad cache (24h TTL) | Restart Galahad: `docker restart galahad` |
| No CPS lines in `docker logs` | Galahad writes app logs to files, not stdout | Check `/usr/local/workday-galahad/logs/galahad.log` inside the container |
| CPS queries lazy — no activity on startup | Normal behavior | CPS lookups only happen when a request triggers HiredScore routing — send a test request first |

---

## References

| Resource | URL |
|----------|-----|
| CPS Overview | https://confluence.workday.com/pages/viewpage.action?pageId=3047358348 |
| CPS Registration | https://confluence.workday.com/pages/viewpage.action?pageId=3232570923 |
| Venice & CPS Integration (HiredScore) | https://confluence.workday.com/pages/viewpage.action?pageId=4291361770 |
| HLD Hiredscore => WD OMS Ingress | https://confluence.workday.com/pages/viewpage.action?pageId=4167786164 |
| LLD Hiredscore => WD OMS Ingress | https://confluence.workday.com/pages/viewpage.action?pageId=4167786232 |
| WD Egress Proxy DevOps Handoff | https://confluence.workday.com/pages/viewpage.action?pageId=4244523079 |
| CPS Filter Docs | https://confluence.workday.com/pages/viewpage.action?pageId=4095792263 |
| CPS Console (PROD) | https://togglr.produs.us.wdpharos.io/cps-console |
| SUV Launcher | https://suv-launcher.inday.io/launcher/app/#/ |
| API Reference (this skill) | [references/api-reference.md](references/api-reference.md) |
| SUV Operations (this skill) | [references/suv-operations.md](references/suv-operations.md) |

**Source:** `proxy-tenant-mapping-rw/.cursor/rules/CPS_INTEGRATION.md`
