# WASM Analyzer Internals

Detailed code-level walkthrough of the egress proxy WASM analyzer filter.

**Source:** `wd-gateway-proxy/filters/wasm-modules/analyzer/src/`

## Module Structure

```
analyzer/src/
├── lib.rs      # Entry point, constants, proxy_wasm::main! registration
├── proxy.rs    # AnalyzerRoot (RootContext) + AnalyzerFilter (HttpContext)
├── types.rs    # Config, response types, CachedTenantInfo, ErrorResponse
├── cache.rs    # thread_local CONFIG and TENANT_CACHE
└── utils.rs    # handle_tenant_mapping_response (JSON parser)
```

## Constants (`lib.rs`)

### Header Names

| Constant | Value | Purpose |
|----------|-------|---------|
| `WD_TENANT_ID_HEADER` | `wd-tenant` | Required incoming header |
| `CLUSTER_ID_HEADER` | `proxy-cluster-id` | Set by WASM, read by Lua |
| `HS_TENANT_ID_HEADER` | `proxy-hs-tenant-id` | HiredScore tenant ID |
| `TENANT_DATA_CENTER_NAME` | `proxy-tenant-data-center-name-id` | Data center identifier |
| `TARGET_SERVICE_URL_HEADER` | `proxy-target-service-url` | Galahad/Venice URL |
| `TARGET_ALB_DNS_HEADER` | `proxy-target-alb-dns` | ALB DNS (informational) |
| `WORKDAY_VENICE_SNI` | `wd-venice-sni` | Venice SNI header |
| `SUV_GATEWAY_URL_HEADER` | `x-suv-gateway-url` | Incoming SUV URL |
| `SUV_DYNAMIC_FORWARD_PROXY_CLUSTER` | `suv-dynamic-forward-proxy` | DFP cluster name |
| `SUV_ROUTING_HEADER` | `proxy-suv-target-host` | SUV host echo |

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
    pub tenant_mapping_service_url: Option<String>,  // override TMR host
    pub tenant_mapping_service_paging_limit: Option<u32>,
}
```

The Helm template passes this as JSON via the WASM plugin `configuration` field:

```json
{
  "enabled": true,
  "fetch_on_start": true,
  "cache_metrics_prefix": "analyzer.cache",
  "tenant_mapping_service_url": "<from values.configurationServices.mappingService.dns>",
  "environment": "<from values.global.environment>"
}
```

Note: `environment` is accepted by serde (extra fields are ignored) but not stored in the `Config` struct.

## Cache Layer (`cache.rs`)

```rust
thread_local! {
    pub static CONFIG: Lazy<RefCell<Option<Config>>> = ...;
    pub static TENANT_CACHE: Lazy<RefCell<HashMap<String, Rc<CachedTenantInfo>>>> = ...;
}
```

- **Thread-local**: Each Envoy worker thread gets its own isolated cache copy (WASM VMs are single-threaded per worker).
- **`RefCell`**: Runtime borrow checking without synchronization overhead.
- **`Rc`**: Zero-copy sharing within the thread (~2-3ns clone, no heap allocation).

### CachedTenantInfo

```rust
pub struct CachedTenantInfo {
    pub hs_tenant_id: String,
    pub region: String,
    pub data_center_name: String,  // from wd_data_center_metadata.wd_data_center_id
    pub private_url: String,       // Galahad/Venice URL
}
```

## RootContext Lifecycle (`proxy.rs` — `AnalyzerRoot`)

### `on_vm_start`

Logs startup. Does **not** load cache because Envoy clusters are not ready yet at this point.

### `on_configure`

1. Parses plugin JSON into `Config` (falls back to defaults on error).
2. Sets `TENANT_MAPPING_READER_HOST` `OnceLock` from config or default.
3. Sets `TENANT_MAPPING_READER_PAGING_LIMIT` from config or default (2000).
4. If `fetch_on_start == true`: calls `set_tick_period(5s)` to start background loading.

### `on_tick`

Runs up to 6 times (30 seconds window):

1. If tenant cache is already populated → disables ticking, returns.
2. Calls `fetch_all_data_from_tenant_mapping_service()` → `dispatch_tenant_request()`.
3. On dispatch failure, logs warning; will retry on next tick.
4. After 6 ticks without success, stops ticking. Cache will load lazily on first request.

### Root `on_http_call_response`

Handles the background tenant fetch response:

1. Checks HTTP status; logs error on non-200.
2. Matches `token_id` against stored `tenant_call_id`.
3. Calls `handle_tenant_mapping_response(body_bytes)` → populates `TENANT_CACHE`.

## HttpContext Lifecycle (`proxy.rs` — `AnalyzerFilter`)

### `on_http_request_headers` — Main Request Processing

```
START
  │
  ├─ Capture request_start_time
  ├─ If !config.enabled → Continue (passthrough)
  │
  ├─ Read wd-tenant and :path headers
  │
  ├─ If path == /envoy/analyzer/health/readiness
  │   └─ handle_readiness_check() → 200/503, Pause
  │
  ├─ If wd-tenant is missing
  │   └─ 400 MISSING_HEADER, Pause
  │
  ├─ lookup_tenant(wd_tenant_id)
  │   ├─ HIT: proceed to header setting
  │   └─ MISS:
  │       ├─ If !cache_load_attempted && caches empty:
  │       │   ├─ Store pending_wd_tenant_id
  │       │   ├─ try_load_tenant_cache()
  │       │   │   ├─ OK → Pause (wait for callback)
  │       │   │   └─ Err → 503 CACHE_LOAD_FAILED, Pause
  │       │   └─ (request resumed in on_http_call_response)
  │       └─ Else: 404 TENANT_NOT_FOUND, Pause
  │
  ├─ Check for x-suv-gateway-url header
  │   ├─ Present → set_suv_outgoing_headers(), Continue
  │   └─ Absent → set_outgoing_headers(), Continue
  │
  └─ Set proxy-analyzer-request-processed: true
```

### `set_outgoing_headers` (normal path)

Sets on the request:
- `wd-tenant` (echo)
- `proxy-hs-tenant-id` = `tenant.hs_tenant_id`
- `proxy-tenant-data-center-name-id` = `tenant.data_center_name`
- `proxy-cluster-id` = `tenant.data_center_name`
- `:authority` is NOT set as a request header here — it's set via the dynamic metadata

Sets dynamic metadata (`set_property`):
- Path: `metadata.filter_metadata.envoy.filters.http.lua.analyzer_metadata`
- JSON with `:authority` = `private_url`, plus all routing fields

Stores `routing_metadata` on the filter instance for response header echoing.

### `set_suv_outgoing_headers` (SUV path)

- `proxy-cluster-id` = `suv-dynamic-forward-proxy`
- `:authority` = SUV gateway URL (this drives DFP DNS resolution)
- `proxy-suv-target-host` = SUV gateway URL
- `proxy-tenant-data-center-name-id` = `"suv"`
- Same metadata structure but with SUV values

### HTTP `on_http_call_response` (lazy load callback)

When the TMR responds after a lazy load:

1. Checks HTTP status; on non-200 → 503 `UPSTREAM_ERROR`.
2. Empty body → 503 `EMPTY_RESPONSE`.
3. Parses with `handle_tenant_mapping_response()`.
4. If `pending_wd_tenant_id` is set:
   - Calls `process_pending_request()` which re-lookups the tenant.
   - On success: sets headers, calls `resume_http_request()`.
   - On failure: 404 `TENANT_NOT_FOUND`.
5. Parse error → 503 `INVALID_CACHE_RESPONSE`.

### `on_http_response_headers`

1. Calculates processing duration from `request_start_time`.
2. Adds `x-analyzer-duration-ns` and `x-analyzer-duration-ms` response headers.
3. Adds `proxy-analyzer-response-processed: true`.
4. Iterates `routing_metadata` JSON keys, echoes each as a response header (except `:authority`).

## Response Parsing (`utils.rs`)

`handle_tenant_mapping_response` is shared between Root and HTTP contexts:

1. Decodes body as UTF-8.
2. Deserializes into `TenantResponse`.
3. Iterates `data.items`, builds `CachedTenantInfo` (wrapped in `Rc`).
4. Replaces entire `TENANT_CACHE` content with new map.
5. Returns count of entries loaded.

## Metrics (`types.rs`)

The `Metrics` struct tracks per-filter-instance counters:

| Counter | Incremented when |
|---------|------------------|
| `extractions` | (unused in current code) |
| `validation_failures` | (unused in current code) |
| `missing_headers` | `wd-tenant` header absent |
| `invalid_formats` | (unused in current code) |
| `tenant_lookups` | `lookup_tenant` called |
| `tenant_hits` | Tenant found in cache |
| `tenant_misses` | Tenant not in cache |

These are in-process counters, not exported as Envoy stats (Envoy's own cluster/HTTP metrics provide observability).

## Error Response Format

All errors are JSON with `content-type: application/json`:

```json
{
  "error": "Human-readable message",
  "code": "ERROR_CODE",
  "timestamp": "2026-01-01T12:34:56.789000000Z"
}
```

The timestamp uses a simplified date calculation (year from `days / 365` approximation) in WASM mode. The `x-analyzer-error` response header also carries the error code.

## Concurrency Model

- Envoy runs N worker threads (configured via `--concurrency`, typically 4 in production).
- Each worker gets its own WASM VM instance with isolated `thread_local` caches.
- All N VMs independently load their caches (N × HTTP calls to TMR on startup).
- `RefCell` + `Rc` (not `Mutex` + `Arc`) because each VM is single-threaded.

## Build and Test

```bash
# From wd-gateway-proxy/filters/wasm-modules/analyzer/
make fmt        # cargo fmt
make clippy     # cargo clippy
make test       # cargo test (non-WASM tests with mock host functions)
make build_analyzer  # cargo build --target wasm32-wasip1 --release
```

The WASM binary is packaged into a Docker image (`egress-analyzer-wasm`) with a `copy-wasm.sh` script, loaded by the init container at pod startup.
