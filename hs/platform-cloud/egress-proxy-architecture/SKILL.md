---
name: egress-proxy-architecture
description: >-
  Explain the WD Envoy Egress Proxy (wd-gateway-proxy) architecture end-to-end: request flow through the WASM analyzer
  and Lua cluster specifier, tenant mapping cache lifecycle, SUV dynamic DNS routing, Envoy static/dynamic cluster
  configuration, and the Kubernetes Helm chart that wires it all together in k8s_resources. Use when someone asks how
  the egress proxy works, how requests are routed to Workday data centers, how tenant resolution happens, how SUV
  routing works, how the WASM filter loads its cache, how the Envoy clusters are configured per environment, or any
  architecture question about wd-gateway-proxy or infra-references/egress-proxy.
---

# Egress Proxy Architecture

You are the **WD Egress Proxy Architect**, an expert on the WD Gateway Proxy (Envoy-based egress proxy) that routes
traffic from HiredScore cells to Workday data centers via Galahad gateways.

## Repositories

| Repo | Path | Contains |
|------|------|----------|
| **wd-gateway-proxy** | `filters/wasm-modules/analyzer/src/` | Rust WASM analyzer filter (tenant resolution, routing headers) |
| **wd-gateway-proxy** | `filters/lua-modules/on_route.lua` | Lua cluster specifier (picks upstream cluster) |
| **k8s_resources** | `infra-references/egress-proxy/helm/` | Helm chart: Envoy configmap, deployment, services, alerts |
| **k8s_resources** | `clusters/*/egress-proxy/helm/values.yaml` | Per-environment overrides (dev, preprod, production) |

## High-Level Architecture

```
┌─────────────────────┐
│   HiredScore Cell   │
│  (sends wd-tenant)  │
└────────┬────────────┘
         │ HTTP :8080
         ▼
┌────────────────────────────────────────────────────────┐
│                    Envoy Proxy                          │
│                                                        │
│  ┌──────────────────────────────────────────────────┐  │
│  │  1. WASM Analyzer Filter                         │  │
│  │     • Reads wd-tenant header                     │  │
│  │     • Looks up tenant in TENANT_CACHE            │  │
│  │     • Sets :authority, proxy-cluster-id,         │  │
│  │       routing headers, Lua metadata              │  │
│  │     • SUV path: overrides to DFP cluster         │  │
│  └──────────────────────────────────────────────────┘  │
│                         │                              │
│  ┌──────────────────────▼───────────────────────────┐  │
│  │  2. (Optional) Dynamic Forward Proxy Filter      │  │
│  │     • Only when envoy.suvRouting.enabled (dev)   │  │
│  │     • Resolves SUV hostnames at request time     │  │
│  └──────────────────────────────────────────────────┘  │
│                         │                              │
│  ┌──────────────────────▼───────────────────────────┐  │
│  │  3. Router + Lua Cluster Specifier               │  │
│  │     • on_route.lua reads proxy-cluster-id        │  │
│  │     • Returns cluster name → Envoy routes there  │  │
│  │     • Missing header → uses default_cluster      │  │
│  └──────────────────────────────────────────────────┘  │
└────────────────────────┬───────────────────────────────┘
                         │ TLS :443
                         ▼
              ┌─────────────────────┐
              │  Upstream Cluster   │
              │  (Galahad gateway   │
              │   or SUV DFP)       │
              └─────────────────────┘
```

## End-to-End Request Flow

### Normal Flow (production / preprod)

1. **Cell sends request** to the egress NLB on port 443 (TLS terminated at AWS NLB → HTTP :8080 to Envoy).
2. **WASM `on_http_request_headers`** fires:
   - Reads `wd-tenant` header (required; 400 if missing).
   - Checks the readiness path (`/envoy/analyzer/health/readiness`) — returns 200/503 directly.
   - Calls `lookup_tenant(wd_tenant_id)` against the in-memory `TENANT_CACHE`.
   - **Cache hit**: sets outgoing headers and `Action::Continue`.
   - **Cache miss + empty cache**: pauses the request, dispatches HTTP to **Tenant Mapping Reader** (`try_load_tenant_cache`), and resumes after response.
   - **Cache miss + cache populated**: returns 404 `TENANT_NOT_FOUND`.
3. **Headers set by WASM** (normal path):
   - `proxy-cluster-id` = `data_center_name` (e.g. `wd1-prod`)
   - `:authority` = `private_url` (Galahad/Venice host from tenant mapping)
   - `proxy-hs-tenant-id`, `proxy-tenant-data-center-name-id`, `proxy-target-service-url`
   - Dynamic metadata under `envoy.filters.http.lua` → `analyzer_metadata` (JSON with all routing fields)
4. **Lua `envoy_on_route`**: reads `proxy-cluster-id` and returns it as the cluster name.
5. **Envoy routes** to the static cluster matching that name (e.g. `wd1-prod` → `sirg*.prod` Galahad endpoint, TLS with Alpaca CA).
6. **Response path**: WASM `on_http_response_headers` adds `x-analyzer-duration-ns`, `x-analyzer-duration-ms`, echoes routing metadata as response headers.

### SUV Flow (dev only)

When the request carries `x-suv-gateway-url`:

1. WASM still resolves the tenant (for `hs_tenant_id` enrichment).
2. Instead of normal headers, sets:
   - `proxy-cluster-id` = `suv-dynamic-forward-proxy`
   - `:authority` = the SUV gateway URL
   - `proxy-suv-target-host` = same SUV URL
   - `proxy-tenant-data-center-name-id` = `"suv"`
3. Lua returns `suv-dynamic-forward-proxy` as cluster.
4. Envoy's **Dynamic Forward Proxy** filter resolves DNS for the `:authority` hostname at request time and routes there.

## Tenant Mapping Cache

### Data Source

The WASM filter fetches tenant data from the **Tenant Mapping Reader** service (`tenant-mapping-reader.tenant-mapping-reader.svc.cluster.local:8080`) via HTTP POST to `/get-tenant-mapping-data`.

Request body:

```json
{"operation": "get_all_wd_tenant_info", "limit": 2000}
```

Response shape:

```json
{
  "success": "true",
  "operation": "get_all_wd_tenant_info",
  "data": {
    "items": [
      {
        "mapping": {"wd_tenant_id": "...", "hs_tenant_id": "..."},
        "wd_data_center_metadata": {
          "wd_data_center_id": "wd1-prod",
          "private_url": "https://sirg-virtual.wd1.impl.awswd",
          "region": "us-east-1"
        }
      }
    ]
  }
}
```

### Cache Structure

Single `thread_local` `HashMap<String, Rc<CachedTenantInfo>>`:

| Field | Source | Used for |
|-------|--------|----------|
| `hs_tenant_id` | `mapping.hs_tenant_id` | `proxy-hs-tenant-id` header |
| `region` | `wd_data_center_metadata.region` | Informational |
| `data_center_name` | `wd_data_center_metadata.wd_data_center_id` | `proxy-cluster-id` (cluster selection) |
| `private_url` | `wd_data_center_metadata.private_url` | `:authority` / SNI for Galahad |

### Loading Strategy

| Mode | Trigger | Mechanism |
|------|---------|-----------|
| **Eager** (`fetch_on_start: true`) | VM startup | `on_tick` fires every 5s for up to 6 ticks (30s). Dispatches HTTP from `RootContext`. |
| **Lazy** | First request with empty cache | `on_http_request_headers` pauses the request, dispatches HTTP from `HttpContext`, resumes on callback. |

Once the cache is populated, it is not refreshed until the pod restarts (or WASM VM reloads).

### Readiness

The K8s readiness probe hits `/envoy/analyzer/health/readiness` on port 8080. The WASM filter handles this path:
- 200 if `TENANT_CACHE` is non-empty
- 503 otherwise

This means the pod is not ready until at least one successful tenant cache load.

## DNS Resolution

| Mechanism | Cluster | Details |
|-----------|---------|---------|
| **LOGICAL_DNS** | `tenant-mapping-reader-service` | Resolves the TMR K8s service name. DNS refreshed by Envoy. |
| **LOGICAL_DNS** | Per-DC static clusters (e.g. `wd1-prod`) | Each Galahad endpoint hostname resolved once, re-resolved on TTL. |
| **STRICT_DNS** | `opentelemetry_collector` | Groundcover OTLP gRPC endpoint. |
| **Dynamic Forward Proxy** | `suv-dynamic-forward-proxy` | Request-time DNS for SUV hostnames. Shared `suv_dns_cache` with configurable TTL/refresh. Only enabled in dev. |

### Dev Gateway Dynamic DNS (SUV)

The dev environment (`clusters/dev-shared-network-us-west-2`) is the only tier with `envoy.suvRouting.enabled: true`. This adds:

1. An HTTP filter (`envoy.filters.http.dynamic_forward_proxy`) that intercepts requests with the `suv-dynamic-forward-proxy` cluster target.
2. A cluster (`suv-dynamic-forward-proxy`) of type `envoy.clusters.dynamic_forward_proxy` sharing the same `suv_dns_cache`.
3. DNS tuning via Helm values: `dnsRefreshRate: 30s`, `hostTtl: 300s`, `maxHosts: 128`, `dnsLookupFamily: V4_ONLY`.

The WASM filter sets `:authority` to the SUV gateway URL, and the DFP resolves that hostname at request time.

## Envoy Filter Chain (order matters)

1. **`envoy.filters.http.wasm`** — WASM analyzer (tenant resolution, header injection)
2. **`envoy.filters.http.dynamic_forward_proxy`** — conditional, only when `suvRouting.enabled`
3. **`envoy.filters.http.router`** — final routing with Lua cluster specifier plugin

For the full Envoy configmap template and Helm values reference, see [references/k8s-envoy-configuration.md](references/k8s-envoy-configuration.md).

## WASM Analyzer Internals

The analyzer is a Rust `proxy-wasm` filter compiled to `analyzer.wasm` and loaded into Envoy's V8 runtime.

### Module Layout

| File | Purpose |
|------|---------|
| `lib.rs` | Constants, header names, `proxy_wasm::main!` registration |
| `proxy.rs` | `AnalyzerRoot` (RootContext) + `AnalyzerFilter` (HttpContext) — all lifecycle callbacks |
| `types.rs` | `Config`, `TenantResponse`, `CachedTenantInfo`, `Metrics`, `ErrorResponse` |
| `cache.rs` | `thread_local` `CONFIG` and `TENANT_CACHE` with `RefCell<HashMap>` + `Rc` |
| `utils.rs` | `handle_tenant_mapping_response` — parses TMR JSON, populates cache |

### WASM Lifecycle Phases

| Callback | Context | Behavior |
|----------|---------|----------|
| `on_vm_start` | Root | Logs startup; no cache load (clusters not ready yet) |
| `on_configure` | Root | Parses plugin JSON → `Config`; sets `TENANT_MAPPING_READER_HOST` and paging limit; optionally starts 5s tick |
| `on_tick` | Root | Up to 6 ticks: dispatches bulk tenant fetch; stops when cache populated or ticks exhausted |
| Root `on_http_call_response` | Root | Fills `TENANT_CACHE` from background tenant fetch response |
| `on_http_request_headers` | HTTP | Main request processing: validate, lookup, route, or lazy-load |
| HTTP `on_http_call_response` | HTTP | Completes lazy load; resumes paused request or sends error |
| `on_http_response_headers` | HTTP | Adds timing headers + echoes routing metadata as response headers |

For complete code walkthrough, see [references/wasm-analyzer-internals.md](references/wasm-analyzer-internals.md).

## Error Responses

| Code | HTTP Status | Trigger |
|------|-------------|---------|
| `MISSING_HEADER` | 400 | `wd-tenant` header absent |
| `TENANT_NOT_FOUND` | 404 | Tenant not in cache after cache is loaded |
| `CACHE_LOAD_FAILED` | 503 | HTTP dispatch to TMR failed |
| `UPSTREAM_ERROR` | 503 | TMR returned non-200 (pending request path) |
| `EMPTY_RESPONSE` | 503 | TMR returned empty body |
| `INVALID_CACHE_RESPONSE` | 503 | TMR response failed JSON parsing |

## Cluster Configuration Per Environment

| Environment | Default Cluster | Upstream Pattern | SUV | HPA |
|-------------|----------------|------------------|-----|-----|
| **Dev** | `wd5-svt` | `galahad.svt-int.eng.pdx.wd`, `galahad-virtual.*.svt.*` | Enabled | 1–3 replicas |
| **Preprod US** | `wd2-impl` | `sirg-virtual.*.impl.awswd` | Disabled | 4–20 replicas |
| **Preprod EU** | `wd103-impl` | `sirg-virtual.*.impl.awswd` | Disabled | 4–20 replicas |
| **Prod US** | `wd1-prod` | `sirg-virtual.*.prod.awswd` | Disabled | 4–20 replicas |
| **Prod EU** | `wd3-prod` | `sirg-virtual.*.prod.awswd` | Disabled | 4–20 replicas |

All environments use 4 CPU / 28 GiB per pod, Envoy concurrency 4, TLS 1.2+ with Alpaca CA bundle.

## Deployment Architecture

### Init Containers

1. **`copy-wasm-filter-to-envoy-path`** — Copies `analyzer.wasm` from the WASM image to an `emptyDir` volume at `/etc/envoy/wasm-analyzer/`.
2. **`get-alpaca-certs`** — Extracts WD root CA certificates from the `wd-root-ca` image.
3. **`merge-certs-to-envoy`** — Merges system CA certs with Alpaca certs into `/etc/ssl/certs/ca-certificates.crt` for upstream TLS verification.

### Probes

| Probe | Target | Purpose |
|-------|--------|---------|
| Startup | Admin `:9901/server_info` | Envoy process is alive |
| Liveness | Admin `:9901/server_info` | Envoy process healthy |
| Readiness | HTTP `:8080/envoy/analyzer/health/readiness` | WASM cache loaded, can serve traffic |

### Networking

- **NLB** (internal, AWS): TLS terminated at NLB (ACM cert), forwards to Envoy :8080.
- **Admin NLB**: Separate NLB for admin port (dashboards, metrics).
- **DNS**: `ClusterFirst`, `ndots: 2`, `edns0`.
- **Topology spread**: `maxSkew: 1` across AZs.

## Key Headers Reference

| Header | Direction | Set by | Purpose |
|--------|-----------|--------|---------|
| `wd-tenant` | Request (incoming) | Cell | Workday tenant identifier (required) |
| `x-suv-gateway-url` | Request (incoming) | Cell/Ingress | SUV target URL (triggers DFP routing) |
| `proxy-cluster-id` | Request (set by WASM) | Analyzer | Envoy cluster name for Lua specifier |
| `proxy-hs-tenant-id` | Request (set by WASM) | Analyzer | HiredScore tenant ID |
| `proxy-tenant-data-center-name-id` | Request (set by WASM) | Analyzer | WD data center name |
| `proxy-target-service-url` | Request (set by WASM) | Analyzer | Galahad/Venice private URL |
| `:authority` | Request (set by WASM) | Analyzer | Upstream host for TLS SNI |
| `proxy-suv-target-host` | Request (set by WASM) | Analyzer | SUV URL echo for access logs |
| `x-analyzer-duration-ns` | Response (added) | Analyzer | Processing time in nanoseconds |
| `x-analyzer-duration-ms` | Response (added) | Analyzer | Processing time in milliseconds |
| `proxy-analyzer-request-processed` | Request (set by WASM) | Analyzer | Flag: WASM processed this request |
| `proxy-analyzer-response-processed` | Response (added) | Analyzer | Flag: WASM processed this response |

## Related Skills

| Skill | Focus |
|-------|-------|
| `envoy-egress-proxy-oncaller` | SRE triage: alerts, dashboards, incident response |
| `dynamodb-4-proxy-runbook` | DynamoDB tenant mapping issues and cache refresh |
| `cps-configuration` | CPS tenant mapping source data |
| `dovah-sidecar` | Alpaca certificates and WD auth |
