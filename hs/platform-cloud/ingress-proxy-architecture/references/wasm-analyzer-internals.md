# WASM Analyzer Internals (Ingress)

Detailed code-level walkthrough of the ingress proxy WASM analyzer filter.

**Source:** `wd-reverse-proxy/filters/wasm-modules/analyzer/src/`

## Module Structure

```
analyzer/src/
├── lib.rs      # Entry point, constants, proxy_wasm::main! registration
├── proxy.rs    # AnalyzerRoot (RootContext) + AnalyzerFilter (HttpContext)
├── types.rs    # Config, tenant/service types, CachedTenantInfo, ServiceInfo, ErrorResponse
├── cache.rs    # thread_local CONFIG, TENANT_CACHE, SERVICES_CACHE
└── utils.rs    # handle_tenant_mapping_response, handle_services_response, render_template
```

## Constants (`lib.rs`)

### Header Names

| Constant | Value | Purpose |
|----------|-------|---------|
| `WD_TENANT_ID_HEADER` | `x-tenant` | Required incoming header (WD tenant) |
| `HS_SERVICE_NAME_HEADER` | `hs-servicename` | Required incoming header (target service) |
| `CLUSTER_ID_HEADER` | `proxy-cluster-id` | Set by WASM, read by Lua |
| `HS_TENANT_ID_HEADER` | `proxy-hs-tenant-id` | HiredScore tenant ID |
| `TENANT_CELL_ID_HEADER` | `proxy-tenant-cell-id` | Cell ID |
| `TARGET_SERVICE_URL_HEADER` | `proxy-target-service-url` | Rendered service DNS |
| `TARGET_ALB_DNS_HEADER` | `proxy-target-alb-dns` | Rendered ALB DNS |
| `X_FORWARDED_SERVER_HEADER` | `x-forwarded-server` | SUV detection input |
| `SUV_GATEWAY_URL_HEADER` | `x-suv-gateway-url` | SUV URL output (dev only) |
| `SUV_DNS_MARKER` | `workdaysuv.com` | Substring match for SUV detection |

### TMR Configuration

| Constant | Value |
|----------|-------|
| `TENANT_MAPPING_READER_CLUSTER` | `tenant-mapping-reader-service` |
| `TENANT_MAPPING_READER_HOST_DEFAULT` | `tenant-mapping-reader.tenant-mapping-reader.svc.cluster.local` |
| `TENANT_MAPPING_READER_PAGING_LIMIT_DEFAULT` | `2000` |
| `READINESS_PATH_VALUE` | `/envoy/analyzer/health/readiness` |
| `TENANT_MAPPING_READER_PATH` | `/get-tenant-mapping-data` |

## Configuration (`types.rs`)

```rust
pub struct Config {
    pub enabled: bool,                              // default: true
    pub fetch_on_start: bool,                       // default: true
    pub cache_metrics_prefix: String,               // default: "analyzer.cache"
    pub tenant_mapping_service_url: Option<String>,
    pub tenant_mapping_service_paging_limit: Option<u32>,
    pub environment: String,                        // default: "production"
}
```

The `environment` field is significant for the ingress proxy: when set to `"dev"`, it enables SUV detection via `x-forwarded-server`.

## Cache Layer (`cache.rs`)

```rust
thread_local! {
    pub static CONFIG: Lazy<RefCell<Option<Config>>> = ...;
    pub static TENANT_CACHE: Lazy<RefCell<HashMap<String, Rc<CachedTenantInfo>>>> = ...;
    pub static SERVICES_CACHE: Lazy<RefCell<HashMap<String, Rc<ServiceInfo>>>> = ...;
}
```

Three thread-local caches (vs two in egress). The `SERVICES_CACHE` is keyed by `"{service_name}:{is_cell}"`.

### CachedTenantInfo (Ingress)

```rust
pub struct CachedTenantInfo {
    pub hs_tenant_id: String,
    pub region: String,
    pub cell_id: String,      // e.g. "0002" — drives cluster selection
    pub brandname: String,     // template variable
}
```

Note: ingress uses `cell_id` and `brandname` (from `hs_metadata`), while egress uses `data_center_name` and `private_url` (from `wd_data_center_metadata`).

### ServiceInfo

```rust
pub struct ServiceInfo {
    pub service_name: String,        // e.g. "my-service"
    pub is_cell: String,             // "0" or "1"
    pub service_type: String,        // e.g. "one-service"
    pub alb_dns_template: String,    // "{{.ServiceType}}-{{.CellId}}.dev.omcomcom.com"
    pub is_branded: String,          // "0" or "1"
    pub service_dns_template: String, // "{{.ServiceName}}-{{.CellId}}.dev.omcomcom.com"
}
```

## TMR API Calls

The ingress proxy makes **two separate** HTTP calls to the Tenant Mapping Reader:

### 1. Tenant Mappings

```json
{"operation": "get_all_tenant_info", "limit": 2000}
```

Response shape:

```json
{
  "success": "true",
  "operation": "get_all_tenant_info",
  "data": {
    "items": [{
      "mapping": {"wd_tenant_id": "...", "hs_tenant_id": "..."},
      "hs_metadata": {
        "brandname": "...",
        "hs_tenant_id": "...",
        "region": "us-east-1",
        "cell_id": "0002"
      }
    }]
  }
}
```

### 2. Services

```json
{"operation": "get_all_services"}
```

Response shape:

```json
{
  "success": "true",
  "operation": "get_all_services",
  "data": [{
    "service_name": "my-service",
    "is_cell": "1",
    "service_type": "one-service",
    "alb_dns_template": "{{.ServiceType}}-{{.CellId}}.dev.omcomcom.com",
    "is_branded": "0",
    "service_dns_template": "{{.ServiceName}}-{{.CellId}}.dev.omcomcom.com"
  }]
}
```

Note: `ServicesResponse` uses `#[serde(flatten)]` — the `data` field is a direct array, not nested under `data.items`.

## RootContext Lifecycle (`proxy.rs` — `AnalyzerRoot`)

### `on_vm_start`

Logs startup. No cache load (clusters not ready).

### `on_configure`

1. Parses plugin JSON → `Config`.
2. Sets `TENANT_MAPPING_READER_HOST` and paging limit.
3. If `fetch_on_start == true`: starts 5s ticks.

### `on_tick`

Runs up to 6 times (30s). Dispatches **two** HTTP calls:
- `dispatch_tenant_request()` — `get_all_tenant_info`
- `dispatch_services_request()` — `get_all_services`

Stops ticking when **both** caches are non-empty.

### Root `on_http_call_response`

Matches `token_id` against both `tenant_call_id` and `services_call_id`:
- Tenant response → `handle_tenant_mapping_response()`
- Services response → `handle_services_response()`

## HttpContext Lifecycle (`proxy.rs` — `AnalyzerFilter`)

### `on_http_request_headers` — Main Flow

```
START
  │
  ├─ Capture request_start_time
  ├─ If !config.enabled → Continue
  │
  ├─ Read x-tenant, hs-servicename, :path
  │
  ├─ If path == readiness → handle_readiness_check() → Pause
  │
  ├─ If x-tenant OR hs-servicename missing → 400 MISSING_HEADER → Pause
  │
  ├─ lookup_tenant(wd_tenant_id)
  │   ├─ HIT → proceed
  │   └─ MISS:
  │       ├─ If !cache_load_attempted && caches empty:
  │       │   ├─ Store pending_wd_tenant_id + pending_service_name
  │       │   ├─ try_load_tenant_cache() [dispatches TWO HTTP calls]
  │       │   │   ├─ OK → Pause (wait for tenant callback)
  │       │   │   └─ Err → 503 CACHE_LOAD_FAILED → Pause
  │       │   └─ (resumed in on_http_call_response)
  │       └─ Else → 404 TENANT_NOT_FOUND → Pause
  │
  ├─ Determine is_cell: "0" if cell_id == "0000", else "1"
  │
  ├─ lookup_service(service_name, is_cell)
  │   ├─ HIT → proceed
  │   └─ MISS → 404 SERVICE_NOT_FOUND → Pause
  │
  ├─ render_template(service_dns_template, tenant, service)
  ├─ render_template(alb_dns_template, tenant, service)
  │
  ├─ set_outgoing_headers(tenant, service_dns, alb_dns, wd_tenant_id)
  │
  ├─ If environment == "dev" && x-forwarded-server contains "workdaysuv.com"
  │   └─ Set x-suv-gateway-url = x-forwarded-server value
  │
  └─ Set proxy-analyzer-request-processed: true → Continue
```

### `set_outgoing_headers`

Sets on the request:
- `:authority` = rendered `service_dns`
- `x-tenant` = WD tenant id (echo)
- `proxy-hs-tenant-id` = `tenant.hs_tenant_id`
- `proxy-tenant-cell-id` = `tenant.cell_id`
- `proxy-target-service-url` = rendered `service_dns`
- `proxy-target-alb-dns` = rendered `alb_dns`
- `proxy-cluster-id` = `one-service-{cell_id}`

Sets dynamic metadata under `envoy.filters.http.lua.analyzer_metadata` (JSON).

### HTTP `on_http_call_response` (Lazy Load)

Handles **two** response types:
- **Tenant response**: parses, populates `TENANT_CACHE`, then calls `process_pending_request()` which re-does tenant+service lookup and resumes.
- **Services response**: parses, populates `SERVICES_CACHE` only (does not resume — resume is tied to tenant path).

**Edge case**: If tenant response arrives before services response, `process_pending_request()` calls `lookup_service()` which may fail if `SERVICES_CACHE` is still empty. This can cause a false `TENANT_NOT_FOUND` error. Background (eager) loading avoids this because both caches fill independently before any request.

### `on_http_response_headers`

Same as egress: adds timing headers and echoes routing metadata.

## Template Rendering (`utils.rs`)

```rust
pub fn render_template(template: &str, tenant: &CachedTenantInfo, service: &ServiceInfo) -> String {
    template
        .replace("{{.ServiceType}}", &service.service_type)
        .replace("{{.CellId}}", &tenant.cell_id)
        .replace("{{.ServiceName}}", &service.service_name)
        .replace("{{.BrandName}}", &tenant.brandname)
        .replace("{{.HsTenantId}}", &tenant.hs_tenant_id)
        .replace("{{.Region}}", &tenant.region)
}
```

Example: `"{{.ServiceName}}-{{.CellId}}.dev.omcomcom.com"` with tenant `cell_id=0002` and service `service_name=my-svc` renders to `"my-svc-0002.dev.omcomcom.com"`.

## Concurrency Model

Same as egress:
- N worker threads (typically `--concurrency 4`)
- Each worker gets its own WASM VM with isolated caches
- All N VMs independently load both caches (N × 2 HTTP calls on startup)
- `RefCell` + `Rc` (single-threaded per VM)

## Build and Test

```bash
# From wd-reverse-proxy/filters/wasm-modules/analyzer/
make fmt
make clippy
make test
make build_analyzer   # cargo build --target wasm32-wasip1 --release
```
