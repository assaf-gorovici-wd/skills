---
name: ingress-proxy-architecture
description: >-
  Explain the WD Envoy Ingress Proxy (wd-reverse-proxy) architecture end-to-end: request flow from Workday through
  Galahad/Venice into the WASM analyzer and Lua cluster specifier, dual-cache tenant + service resolution, DNS template
  rendering, cell-based routing to HiredScore ALBs, MCP route handling, SUV detection in dev, and the Kubernetes Helm
  chart that wires it all together in k8s_resources. Use when someone asks how the ingress proxy works, how Workday
  requests reach HiredScore services, how tenant and service resolution happens, how cell routing works, how the WASM
  filter loads its caches, how the Envoy clusters are configured per environment, or any architecture question about
  wd-reverse-proxy or infra-references/ingress-proxy.
---

# Ingress Proxy Architecture

You are the **WD Ingress Proxy Architect**, an expert on the WD Reverse Proxy (Envoy-based ingress proxy) that routes
inbound traffic from Workday data centers into HiredScore cell services.

## Repositories

| Repo | Path | Contains |
|------|------|----------|
| **wd-reverse-proxy** | `filters/wasm-modules/analyzer/src/` | Rust WASM analyzer filter (tenant + service resolution, routing headers) |
| **wd-reverse-proxy** | `filters/lua-modules/on_route.lua` | Lua cluster specifier (picks upstream cluster) |
| **k8s_resources** | `infra-references/ingress-proxy/helm/` | Helm chart: Envoy configmap, deployment, services, alerts |
| **k8s_resources** | `clusters/*/ingress-proxy/helm/values.yaml` | Per-environment overrides (dev, preprod, production) |

## High-Level Architecture

```
┌──────────────────────┐
│   Workday DC         │
│  (Galahad gateway)   │
│  sends: x-tenant,    │
│  hs-servicename      │
└────────┬─────────────┘
         │ Venice / TLS
         ▼
┌─────────────────────┐
│   Internal NLB      │
│  (TLS termination)  │
└────────┬────────────┘
         │ HTTP :8080
         ▼
┌────────────────────────────────────────────────────────┐
│                    Envoy Proxy                          │
│                                                        │
│  ┌──────────────────────────────────────────────────┐  │
│  │  1. WASM Analyzer Filter                         │  │
│  │     • Reads x-tenant + hs-servicename            │  │
│  │     • Looks up tenant → cell_id, hs_tenant_id    │  │
│  │     • Looks up service → DNS templates            │  │
│  │     • Renders service_dns and alb_dns             │  │
│  │     • Sets :authority, proxy-cluster-id,          │  │
│  │       routing headers, Lua metadata               │  │
│  │     • Dev: detects SUV via x-forwarded-server     │  │
│  └──────────────────────────────────────────────────┘  │
│                         │                              │
│  ┌──────────────────────▼───────────────────────────┐  │
│  │  2. Router + Lua Cluster Specifier               │  │
│  │     • on_route.lua reads proxy-cluster-id        │  │
│  │     • Returns cluster name (one-service-XXXX)    │  │
│  │     • Missing header → uses default_cluster      │  │
│  └──────────────────────────────────────────────────┘  │
└────────────────────────┬───────────────────────────────┘
                         │ TLS :443
                         ▼
              ┌─────────────────────────┐
              │  Cell ALB               │
              │  (one-service-XXXX      │
              │   → ExternalName svc    │
              │   → cell ALB DNS)       │
              └─────────────────────────┘
```

## How Traffic Arrives (Galahad → Venice → Envoy)

1. **Workday DC** sends a request with `X-Tenant` (WD tenant ID) and `hs-servicename` (target HiredScore service).
2. **Galahad** reads `X-Tenant`, queries **CPS** namespace `HIREDSCORE-INGRESS` to get the ingress proxy SNI.
3. **Galahad** forwards over **Venice** (TLS mesh) into the HiredScore **shared-network** VPC.
4. Traffic hits the **internal AWS NLB** (TLS terminated at NLB → HTTP to Envoy :8080).

## End-to-End Request Flow

### Normal Flow

1. **Request arrives** at Envoy :8080 with `x-tenant` and `hs-servicename` headers.
2. **WASM `on_http_request_headers`** fires:
   - Reads `x-tenant` (required) and `hs-servicename` (required); 400 if either missing.
   - Checks readiness path (`/envoy/analyzer/health/readiness`) → 200/503.
   - **Tenant lookup**: `lookup_tenant(wd_tenant_id)` against `TENANT_CACHE`.
     - Cache hit: proceeds.
     - Cache miss + empty caches: pauses request, lazy-loads both tenant and service caches from TMR.
     - Cache miss + caches populated: 404 `TENANT_NOT_FOUND`.
   - **Cell determination**: `is_cell = "0"` if `cell_id == "0000"` (legacy), else `"1"`.
   - **Service lookup**: `lookup_service(service_name, is_cell)` in `SERVICES_CACHE` (key: `"{service_name}:{is_cell}"`).
     - Miss → 404 `SERVICE_NOT_FOUND`.
   - **Template rendering**: `render_template` fills `{{.ServiceType}}`, `{{.CellId}}`, `{{.ServiceName}}`, `{{.BrandName}}`, `{{.HsTenantId}}`, `{{.Region}}` in `service_dns_template` and `alb_dns_template`.
   - **Headers set**: `:authority` = rendered `service_dns`, `proxy-cluster-id` = `one-service-{cell_id}`, plus identity headers.
   - **Dev SUV** (**Dev tier only — never fires in preprod/prod**): if `environment == "dev"` and `x-forwarded-server` contains `workdaysuv.com` (substring match, covers both `i-xxx.workdaysuv.com` and `i-xxx.prod.workdaysuv.com`), sets `x-suv-gateway-url` to the full `x-forwarded-server` value for the egress proxy return path.
3. **Lua `envoy_on_route`**: reads `proxy-cluster-id` and returns it as the cluster name.
4. **Envoy routes** to the static cluster `one-service-{cell_id}` → K8s `ExternalName` Service → cell ALB DNS, TLS with Alpaca CA.
5. **Response path**: WASM `on_http_response_headers` adds timing headers and echoes routing metadata.

### MCP Routes

The ingress proxy has dedicated MCP route matches:

| Route | Method | Timeout | Use case |
|-------|--------|---------|----------|
| `^/(.*\/)?mcp$` | GET | `mcp.IdleTimeout` (long-lived) | MCP streaming/SSE |
| `^/(.*\/)?mcp$` | POST | `mcp.timeout` | MCP requests |
| Catch-all `/` | Any | Default | All other traffic |

All routes use the same Lua cluster specifier mechanism.

## Dual-Cache Architecture (Key Ingress Difference)

Unlike the egress proxy (single tenant cache), the ingress proxy maintains **two caches**:

### 1. Tenant Cache

`TENANT_CACHE`: `HashMap<wd_tenant_id, Rc<CachedTenantInfo>>`

| Field | Source | Purpose |
|-------|--------|---------|
| `hs_tenant_id` | `hs_metadata.hs_tenant_id` | HiredScore tenant ID |
| `region` | `hs_metadata.region` | Template variable |
| `cell_id` | `hs_metadata.cell_id` | Cluster selection + template variable |
| `brandname` | `hs_metadata.brandname` | Template variable |

TMR operation: `get_all_tenant_info` with `limit`.

### 2. Services Cache

`SERVICES_CACHE`: `HashMap<"{service_name}:{is_cell}", Rc<ServiceInfo>>`

| Field | Source | Purpose |
|-------|--------|---------|
| `service_name` | TMR services data | Service identifier |
| `is_cell` | `"0"` or `"1"` | Legacy (0000) vs cell routing |
| `service_type` | TMR services data | Template variable (e.g. `one-service`) |
| `alb_dns_template` | TMR services data | Rendered to `proxy-target-alb-dns` |
| `is_branded` | TMR services data | Whether service uses brand-specific DNS |
| `service_dns_template` | TMR services data | Rendered to `:authority` |

TMR operation: `get_all_services`.

### Loading Strategy

| Mode | Trigger | Mechanism |
|------|---------|-----------|
| **Eager** (`fetch_on_start: true`) | VM startup | `on_tick` fires every 5s for up to 6 ticks. Dispatches **two** HTTP calls (tenant + services). Stops when **both** caches populated. |
| **Lazy** | First request with empty caches | Dispatches **two** HTTP calls from `HttpContext`. Pauses request, resumes on tenant response callback. |

### Readiness

The K8s readiness probe hits `/envoy/analyzer/health/readiness`. The WASM filter returns:
- 200 only if **both** `TENANT_CACHE` **and** `SERVICES_CACHE` are non-empty
- 503 otherwise

### Template Rendering

Templates use Go-style `{{.Field}}` syntax:

```
service_dns_template: "{{.ServiceName}}-{{.CellId}}.dev.omcomcom.com"
alb_dns_template:     "{{.ServiceType}}-{{.CellId}}.dev.omcomcom.com"
```

Available variables: `{{.ServiceType}}`, `{{.CellId}}`, `{{.ServiceName}}`, `{{.BrandName}}`, `{{.HsTenantId}}`, `{{.Region}}`.

## DNS Resolution

| Mechanism | Cluster | Details |
|-----------|---------|---------|
| **LOGICAL_DNS** | `tenant-mapping-reader-service` | TMR K8s service. |
| **LOGICAL_DNS** | Per-cell clusters (`one-service-XXXX`) | Each resolves via K8s `ExternalName` → cell ALB hostname. |
| **STRICT_DNS** | `opentelemetry_collector` | Groundcover OTLP gRPC endpoint. |

There is **no** Dynamic Forward Proxy in the ingress proxy (unlike egress which has SUV DFP). SUV detection in dev only sets a header for the egress proxy to consume.

## Envoy Filter Chain

1. **`envoy.filters.http.wasm`** — WASM analyzer (tenant + service resolution, header injection)
2. **`envoy.filters.http.router`** — routing with Lua cluster specifier plugin

No dynamic forward proxy filter (contrast with egress).

For the full Envoy configmap template and Helm values reference, see [references/k8s-envoy-configuration.md](references/k8s-envoy-configuration.md).

## WASM Analyzer Internals

The analyzer is a Rust `proxy-wasm` filter compiled to `analyzer.wasm` and loaded into Envoy's V8 runtime.

### Module Layout

| File | Purpose |
|------|---------|
| `lib.rs` | Constants, header names, `proxy_wasm::main!` registration |
| `proxy.rs` | `AnalyzerRoot` (RootContext) + `AnalyzerFilter` (HttpContext) — all lifecycle callbacks |
| `types.rs` | `Config`, `TenantResponse`, `ServicesResponse`, `CachedTenantInfo`, `ServiceInfo`, `ErrorResponse` |
| `cache.rs` | `thread_local` `CONFIG`, `TENANT_CACHE`, and `SERVICES_CACHE` with `RefCell<HashMap>` + `Rc` |
| `utils.rs` | `handle_tenant_mapping_response`, `handle_services_response`, `render_template` |

### Key Differences from Egress WASM

| Aspect | Ingress (`wd-reverse-proxy`) | Egress (`wd-gateway-proxy`) |
|--------|------------------------------|-----------------------------|
| Tenant header | `x-tenant` | `wd-tenant` |
| Second required header | `hs-servicename` | None |
| Caches | **Two**: tenant + services | **One**: tenant only |
| TMR operations | `get_all_tenant_info` + `get_all_services` | `get_all_wd_tenant_info` |
| Tenant fields | `cell_id`, `brandname` | `data_center_name`, `private_url` |
| Routing target | Rendered from templates (`service_dns`) | Direct from `private_url` |
| Cluster naming | `one-service-{cell_id}` | `{data_center_name}` (e.g. `wd1-prod`) |
| `Config.environment` | Present (default `"production"`) | Not in struct |
| SUV handling | **Detects** SUV, sets `x-suv-gateway-url` | **Consumes** `x-suv-gateway-url` for DFP routing |
| Readiness | Both caches must be non-empty | Only tenant cache |

For complete code walkthrough, see [references/wasm-analyzer-internals.md](references/wasm-analyzer-internals.md).

## Error Responses

| Code | HTTP Status | Trigger |
|------|-------------|---------|
| `MISSING_HEADER` | 400 | `x-tenant` or `hs-servicename` absent |
| `TENANT_NOT_FOUND` | 404 | Tenant not in cache after load |
| `SERVICE_NOT_FOUND` | 404 | Service not in cache for `{service_name}:{is_cell}` |
| `CACHE_LOAD_FAILED` | 503 | HTTP dispatch to TMR failed |
| `UPSTREAM_ERROR` | 503 | TMR returned non-200 (pending request path) |
| `EMPTY_RESPONSE` | 503 | TMR returned empty body |
| `INVALID_CACHE_RESPONSE` | 503 | TMR response failed JSON parsing |

## Cell Routing

The ingress proxy routes to HiredScore cells via per-cell Envoy clusters:

| Cell ID | Cluster Name | is_cell | Notes |
|---------|-------------|---------|-------|
| `0000` | `one-service-0000` | `"0"` | Legacy / non-cell path (PrivateLink to legacy infra) |
| `0001` | `one-service-0001` | `"1"` | Standard cell |
| `0002` | `one-service-0002` | `"1"` | Standard cell |
| ... | ... | `"1"` | Additional cells per region |

Each cluster is `LOGICAL_DNS` pointing at a K8s `ExternalName` Service that resolves to the cell's ALB hostname.

### Per-Environment Cell Inventory

| Environment | Cells | Default |
|-------------|-------|---------|
| **Dev** (us-west-2) | `0002` | `one-service-0002` |
| **Preprod US** (us-east-1) | `0000`, `0001`, `0002`, `0003` | `one-service-0001` |
| **Preprod EU** (eu-central-1) | `0000`, `0004` | `one-service-0004` |
| **Prod US** (us-east-1) | `0000`, `0001`, `0003`, `0004`, `0005`, `0006` | `one-service-0001` |
| **Prod EU** (eu-central-1) | `0000`, `0002`, `0007` | `one-service-0002` |

## SUV Detection (Dev Only)

> **This feature is strictly Dev-tier only.** `Config.environment` defaults to `"production"`, so the entire block is a compile-time no-op in preprod and production. Do not expect or investigate `x-suv-gateway-url` outside of dev.

In dev (`environment == "dev"`), the WASM filter detects SUV (Single User Validation) origins — ephemeral Workday instances (`i-<ec2-id>.prd.workdaysuv.com`, Cloudflare-fronted) used by engineers for isolated end-to-end testing.

### What the ingress proxy does (this proxy's role)

1. After normal tenant + service resolution and routing-header injection, reads `x-forwarded-server`.
2. Performs a **substring match** for `workdaysuv.com`. This covers both known hostname formats:
   - `i-0164691f27cb5bc74.workdaysuv.com` (direct / default)
   - `i-0164691f27cb5bc74.prd.workdaysuv.com` (Cloudflare-aws account, current default)
3. If matched, sets `x-suv-gateway-url` = the full `x-forwarded-server` value verbatim.
4. Normal tenant resolution and cell routing are **unaffected** — this is purely additive.

The ingress proxy itself never terminates TLS to the SUV. It only **marks the request** so the return-path can find its way back to the right SUV. The actual SUV connection happens at the egress proxy.

### End-to-end dev SUV traffic flow

The full round-trip illustrates why the ingress proxy must propagate the header and the egress proxy must consume it:

```
SUV (i-<id>.prd.workdaysuv.com)
  │  WD client on the SUV calls into HS Galahad-style:
  │  POST /api/v1/... with x-tenant: super-i-<id>, x-forwarded-server: i-<id>.prd.workdaysuv.com
  ▼
WD Galahad / Venice (dev mesh)
  ▼
Ingress proxy (wd-reverse-proxy) — THIS PROXY
  • WASM resolves x-tenant → cell_id, hs_tenant_id, service_dns
  • WASM detects "workdaysuv.com" in x-forwarded-server
  • WASM sets x-suv-gateway-url = i-<id>.prd.workdaysuv.com   ← key step
  • Lua routes to one-service-<cell_id> → cell ALB
  ▼
HS cell service
  • Processes the request
  • Makes a callback to Workday (e.g. fetch tenant data)
  • Forwards the propagated x-suv-gateway-url header
  ▼
Egress proxy (wd-gateway-proxy)
  • WASM sees x-suv-gateway-url + environment == "dev" → SUV branch
  • Sets :authority = i-<id>.prd.workdaysuv.com
  • Sets proxy-cluster-id = suv-dynamic-forward-proxy
  • Dynamic Forward Proxy resolves DNS at request time
  • TLS handshake with auto_sni / auto_san_validation (REQUIRED for Cloudflare)
  ▼
Cloudflare anycast (104.18.x.x)
  ▼
Cloudflared tunnel → SUV EC2 → SUV Galahad → WD API
```

If the SUV URL is not made available to the service that actually calls back to Workday (Job MetaData missing the value, or the last-hop service forgets to re-inject the header), the egress side has no way to route the response back and the user sees default SVT routing instead of the SUV.

### Tenant naming collision and alias

Multiple SUVs all default to tenant `super`, so the request typically uses an aliased tenant name `super-i-<ec2-id>` to disambiguate. This alias must already exist in the tenant-mapping DynamoDB; see the `suv-assistance` skill ("Tenant Collision and Alias Mapping").

### SUV context is persisted in Job MetaData (no chain-wide HTTP-header forwarding)

The ingress proxy stamps `x-suv-gateway-url` on the inbound request. The first HS service in the cell reads the header and **persists the SUV URL into Job MetaData**, keyed by JobID. Every HS service already has the JobID in its process context, so any service that later needs to call back to Workday — synchronous HTTP, Celery worker, SQS / Kafka consumer — can look up the SUV URL from Job MetaData on demand. Intermediate services do **not** need to forward `x-suv-gateway-url` on their outbound HTTP calls; only the **last-hop service** that talks to the egress proxy re-injects the header (alongside `wd-tenant`). For Celery / SQS / Kafka handoffs, the producer must include the SUV URL in the task / message payload so the consumer can keep its own Job MetaData populated. See `suv-assistance` → "SUV context is persisted in Job MetaData" for the full contract.

### TLS error symptoms manifest at the egress proxy, not here

If a user reports SUV traffic returning 503 with `CERTIFICATE_VERIFY_FAILED: verify SAN list` or other TLS errors, that's the **egress proxy** terminating TLS to Cloudflare — not the ingress proxy. The ingress proxy's only SUV responsibility is the header propagation above. For triage of those errors, see:

- `egress-proxy-architecture` → "SUV TLS — `auto_sni` / `auto_san_validation`"
- `envoy-egress-proxy-oncaller` → "SUV TLS failure pattern (dev only)"
- `suv-assistance` → "HS → SUV TLS errors via egress-proxy"

## Deployment Architecture

### Init Containers

1. **`copy-wasm-filter-to-envoy-path`** — Copies `analyzer.wasm` from the WASM image to `/etc/envoy/wasm-analyzer/`.
2. **`get-alpaca-certs`** — Extracts WD root CA certificates.
3. **`merge-certs-to-envoy`** — Merges system + Alpaca CAs into `/etc/ssl/certs/ca-certificates.crt`.

### Probes

| Probe | Target | Purpose |
|-------|--------|---------|
| Startup | Admin `:9901/server_info` | Envoy process alive |
| Liveness | Admin `:9901/server_info` | Envoy process healthy |
| Readiness | HTTP `:8080/envoy/analyzer/health/readiness` | Both WASM caches loaded |

### Networking

- **NLB** (internal, AWS): TLS terminated at NLB, forwards to Envoy :8080.
- **Admin NLB**: Separate NLB for admin/metrics.
- **ExternalName Services**: Map `one-service-XXXX.envoy-ingress-proxy.svc.cluster.local` → real cell ALB DNS.
- **VMProbes**: Blackbox probes for admin NLB and each cell ALB health.
- **DNS**: `ClusterFirst`, `ndots: 2`.
- **Topology spread**: `maxSkew: 1` across AZs.

## Key Headers Reference

| Header | Direction | Set by | Purpose |
|--------|-----------|--------|---------|
| `x-tenant` | Request (incoming) | Workday/Galahad | WD tenant identifier (required) |
| `hs-servicename` | Request (incoming) | Workday/Galahad | Target HiredScore service name (required) |
| `x-forwarded-server` | Request (incoming) | SUV Gateway | (**Dev only**) SUV gateway hostname (e.g. `i-xxx.workdaysuv.com` or `i-xxx.prod.workdaysuv.com`); not present in preprod/prod |
| `proxy-cluster-id` | Request (set by WASM) | Analyzer | Envoy cluster name (`one-service-{cell_id}`) |
| `proxy-hs-tenant-id` | Request (set by WASM) | Analyzer | HiredScore tenant ID |
| `proxy-tenant-cell-id` | Request (set by WASM) | Analyzer | Cell ID |
| `proxy-target-service-url` | Request (set by WASM) | Analyzer | Rendered service DNS |
| `proxy-target-alb-dns` | Request (set by WASM) | Analyzer | Rendered ALB DNS |
| `:authority` | Request (set by WASM) | Analyzer | Rendered service DNS (for upstream SNI/host) |
| `x-suv-gateway-url` | Request (set by WASM, **dev only**) | Analyzer | Full `x-forwarded-server` value propagated for egress proxy Dynamic Forward Proxy return-path routing; never set in preprod/prod |
| `x-analyzer-duration-ns` | Response (added) | Analyzer | Processing time in nanoseconds |
| `x-analyzer-duration-ms` | Response (added) | Analyzer | Processing time in milliseconds |
| `proxy-analyzer-request-processed` | Request (set by WASM) | Analyzer | Flag: WASM processed this request |
| `proxy-analyzer-response-processed` | Response (added) | Analyzer | Flag: WASM processed this response |

## Related Skills

| Skill | Focus |
|-------|-------|
| `envoy-ingress-proxy-oncaller` | SRE triage: alerts, dashboards, incident response |
| `egress-proxy-architecture` | Egress proxy (wd-gateway-proxy) architecture — the return path, where SUV TLS terminates |
| `suv-assistance` | SUV creation, CPS config, Cloudflare SUV, tenant aliases, HS → SUV TLS error runbook |
| `dynamodb-4-proxy-runbook` | DynamoDB tenant mapping issues and cache refresh |
| `cps-configuration` | CPS tenant mapping source data |
| `dovah-sidecar` | Alpaca certificates and WD auth |
