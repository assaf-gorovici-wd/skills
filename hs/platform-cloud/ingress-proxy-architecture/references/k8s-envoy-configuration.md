# K8s & Envoy Configuration Reference (Ingress Proxy)

Detailed reference for the Kubernetes Helm chart and Envoy bootstrap configuration of the WD Ingress Proxy.

**Source:** `k8s_resources/infra-references/ingress-proxy/helm/`

## Helm Chart Structure

```
infra-references/ingress-proxy/helm/
├── Chart.yaml                                  # Chart metadata
├── values.yaml                                 # Base Helm values (dev reference)
├── values.schema.json                          # JSON Schema for values
├── README.md                                   # Graceful shutdown docs
├── README_ADDING_CELL.md                       # How to add a new cell
├── templates/
│   ├── _helpers.tpl                            # Template helpers
│   ├── deployment.yaml                         # Envoy Deployment + init containers
│   ├── envoy-raw-configmap.yaml                # Full Envoy bootstrap (envoy.yaml)
│   ├── on-route-configmap.yaml                 # on_route.lua ConfigMap
│   ├── pre-stop-configmap.yaml                 # PreStop script ConfigMap
│   ├── service.yaml                            # Main NLB (internal)
│   ├── service-admin.yaml                      # Admin NLB (internal)
│   ├── external-services.yaml                  # ExternalName Services per cell
│   ├── hpa.yaml                                # HorizontalPodAutoscaler
│   ├── pdb.yaml                                # PodDisruptionBudget
│   ├── serviceMonitor.yaml                     # Prometheus scraping
│   ├── prometheusRule.yaml                     # Alerting rules
│   ├── vmprobe.yaml                            # VMProbe to admin NLB
│   └── vmprobe_oneservices.yaml                # VMProbe to cell ALBs
└── files/
    ├── lua/on_route.lua                        # Lua cluster specifier source
    └── graceful-shutdown/prestop_script.sh     # NLB-aware drain script
```

## Envoy Configuration Breakdown (`envoy-raw-configmap.yaml`)

### Admin Interface

- Listens on `0.0.0.0:9901`
- Exposed via separate internal NLB

### Node Metadata

```yaml
node:
  id: "envoy-proxy-{region}-{region}"
  cluster: "ingress-proxy-{environment}-{region}"
  metadata:
    cloud: "AWS"
    region: {region}
    version: {image.tag}
```

### Listener: `main_listener`

- Address: `0.0.0.0:8080`
- NLB terminates TLS → forwards HTTP to this port

### HTTP Connection Manager

- `stat_prefix: ingress_http`
- OpenTelemetry tracing to `opentelemetry_collector` cluster
- `service_name: "ingress-proxy"`

### Access Log Fields

The access log includes tenant routing information from the WASM filter:

| Field | Source | Purpose |
|-------|--------|---------|
| `wd_tenant_id` | `%REQ(x-tenant)%` | Incoming WD tenant |
| `hs_tenant_id` | `%REQ(proxy-hs-tenant-id)%` | Resolved HS tenant |
| `tenant_cell_id` | `%REQ(proxy-tenant-cell-id)%` | Cell ID |
| `cluster_id` | `%REQ(proxy-cluster-id)%` | Target cluster |
| `target_service_url` | `%REQ(proxy-target-service-url)%` | Rendered service DNS |
| `target_alb_dns` | `%REQ(proxy-target-alb-dns)%` | Rendered ALB DNS |
| `hs_servicename` | `%REQ(hs-servicename)%` | Target service name |
| `analyzer_duration_ns` | `%RESP(x-analyzer-duration-ns)%` | WASM processing time |
| `analyzer_duration_ms` | `%RESP(x-analyzer-duration-ms)%` | WASM processing time |

### HTTP Filter Chain

```
1. envoy.filters.http.wasm     ← Analyzer (tenant + service resolution)
2. envoy.filters.http.router    ← Terminal router with Lua cluster specifier
```

**Key difference from egress:** No Dynamic Forward Proxy filter (ingress doesn't need SUV DFP).

### WASM Filter Configuration

```yaml
config:
  name: "wasm-analyzer"
  root_id: "analyzer-root"
  vm_config:
    vm_id: "wasm-analyzer"
    runtime: "envoy.wasm.runtime.v8"
    code:
      local:
        filename: "/etc/envoy/wasm-analyzer/analyzer.wasm"
    environment_variables:
      host_env_keys: [POD_NAME, POD_NAMESPACE]
      key_values:
        ENVIRONMENT: "{environment}"
        AWS_REGION: "{region}"
        TENANT_MAPPING_SERVICE_DNS: "{configurationServices.mappingService.dns}"
  configuration:
    value: >
      {"enabled": true, "fetch_on_start": true,
       "cache_metrics_prefix": "analyzer.cache",
       "tenant_mapping_service_url": "{configurationServices.mappingService.dns}",
       "environment": "{global.environment}"}
```

### Route Configuration

Three route matches, all using the Lua cluster specifier:

| Route Name | Match | Timeout | Purpose |
|------------|-------|---------|---------|
| `mcp_get_route` | `^/(.*\/)?mcp$` + GET | `0s` (infinite) + idle timeout | MCP streaming/SSE |
| `mcp_post_route` | `^/(.*\/)?mcp$` + POST | `mcp.timeout` (default 15s) | MCP requests |
| `catch_all_route` | `/` (prefix) | Default | All other traffic |

Each route uses:

```yaml
inline_cluster_specifier_plugin:
  extension:
    name: envoy.router.cluster_specifier_plugin.lua
    typed_config:
      source_code:
        filename: "/etc/envoy/on-route/script.lua"
      default_cluster: {envoy.routing.defaultCluster}
```

### Lua Cluster Specifier (`on_route.lua`)

```lua
function envoy_on_route(route_handle)
  local cluster_id = route_handle:headers():get("proxy-cluster-id")
  if cluster_id == nil or cluster_id == "" then
    return nil  -- Use default_cluster from config
  end
  return cluster_id
end
```

### Static Clusters

| Cluster | Type | Target | Purpose |
|---------|------|--------|---------|
| `tenant-mapping-reader-service` | LOGICAL_DNS | `{configurationServices.mappingService.dns}:8080` | TMR for cache loading |
| Per-cell `one-service-XXXX` | LOGICAL_DNS | `one-service-XXXX.envoy-ingress-proxy.svc.cluster.local:443` | Cell ALB routing |
| `opentelemetry_collector` | STRICT_DNS | Groundcover sensor gRPC | Tracing |

### Cell Cluster TLS

Each cell cluster has TLS configured with:
- `tls_minimum_protocol_version: TLSv1_2`
- ECDHE cipher suites (RSA + ECDSA)
- Trusted CA from merged Alpaca + system certificates

## Deployment Architecture

### Init Containers

| Container | Image | Purpose |
|-----------|-------|---------|
| `copy-wasm-filter-to-envoy-path` | `wasm.analyzerFilter.image` | Copies `analyzer.wasm` to shared volume |
| `get-alpaca-certs` | `alpaca.certificates.image` | Extracts WD root CAs from eng + prod |
| `merge-certs-to-envoy` | Envoy base image | Merges system + Alpaca CAs |

### Main Container: `envoy`

**Command:**

```bash
/usr/local/bin/envoy \
  --config-path /etc/envoy/envoy.yaml \
  --service-cluster envoy-poc-proxy \   # intentionally kept from original POC; used as-is in production for backward compatibility
  --service-node $(POD_NAME) \
  --concurrency 1 \
  --log-level info \
  --component-log-level config:info,connection:info,lua:debug,wasm:debug \
  --drain-strategy immediate \
  --drain-time-s 120
```

**Environment Variables:**

| Variable | Source | Purpose |
|----------|--------|---------|
| `POD_NAME` | `metadata.name` | Envoy node ID |
| `POD_NAMESPACE` | `metadata.namespace` | Namespace context |
| `POD_IP` | `status.podIP` | Network context |
| `NODE_NAME` | `spec.nodeName` | Node context |
| `ADMIN_PORT` | Values | PreStop script |
| `TENANT_MAPPING_SERVICE_DNS` | Values | TMR endpoint |
| `ENVIROMENT` | Values | Environment |
| `REGION` | Values | Region |

### Health Probes

| Probe | Target | Threshold | Purpose |
|-------|--------|-----------|---------|
| `startupProbe` | Admin `:9901/server_info` | 30 failures × 2s = 60s window | Envoy process started |
| `livenessProbe` | Admin `:9901/server_info` | 3 failures × 15s | Envoy process alive |
| `readinessProbe` | HTTP `:8080/envoy/analyzer/health/readiness` | 2 failures × 60s | Both WASM caches loaded |

### Graceful Shutdown

1. K8s sends SIGTERM
2. `preStop` hook runs `prestop_script.sh`:
   - NLB-aware drain sequence
   - Waits for in-flight connections
3. Envoy `--drain-strategy immediate --drain-time-s 120`
4. `terminationGracePeriodSeconds: 120`

## Networking

### NLB (Main Traffic)

- Internal AWS NLB (`aws-load-balancer-scheme: internal`)
- TLS termination at NLB (ACM certificate)
- Ports: 443 → 8080 (HTTP)
- Health check: `/ready` on admin port 9901
- Cross-zone load balancing enabled
- S3 access log bucket per environment

### Admin NLB

- Separate internal NLB
- Ports: 443 → 9901
- Used for admin UI, metrics scraping, and monitoring

### ExternalName Services

Each cell gets a K8s `ExternalName` Service:

```yaml
# one-service-0002.envoy-ingress-proxy.svc.cluster.local →
# one-service-0002.dev.omcomcom.com
apiVersion: v1
kind: Service
metadata:
  name: one-service-0002
spec:
  type: ExternalName
  externalName: one-service-0002.dev.omcomcom.com
  ports:
    - port: 80
      targetPort: 443
```

### DNS Configuration

- `dnsPolicy: ClusterFirst`
- `ndots: 2` — queries with 2+ dots treated as absolute
- `edns0` — modern DNS queries with DNSSEC support

## Autoscaling

| Environment | Min | Max | CPU Target | Memory Target |
|-------------|-----|-----|------------|---------------|
| Base chart | 4 | 15 | 70% | 75% |
| Dev | 1 | 3 | 70% | 75% |
| Preprod/Prod | 4 | 20 | 70% | 75% |

## Observability

### ServiceMonitor

Scrapes `/stats/prometheus` on admin port.

### PrometheusRules

Comprehensive alert set:

| Category | Alerts |
|----------|--------|
| HTTP Requests | `EnvoyHighServerErrorRate`, `EnvoyHighClientErrorRate`, `EnvoyNoTraffic` |
| Latency | `EnvoyHighP95Latency`, `EnvoyHighP99Latency` |
| Connections | `EnvoyHighConnectionCount`, `EnvoyHighActiveRequestCount` |
| Health | `EnvoyProxyDown`, `EnvoyFrequentRestarts` |
| WASM VM | `EnvoyWasmVMReloadFailure`, `EnvoyWasmVMReloadBackoff` |
| Clusters | `EnvoyClusterNoHealthyHosts`, `EnvoyClusterLowHealthyHosts`, `EnvoyUpstreamHighTimeoutRate` |
| TMR | `TenantMappingReaderUnavailable`, `TenantMappingReaderHighLatency` |
| Resources | `EnvoyHighMemoryUsage`, `EnvoyHighCPUUsage`, `EnvoyMemoryNearLimit` |
| Capacity/DDoS | `EnvoyIngressHighCPUUsage`, `EnvoyIngressCriticalCPUUsage`, `EnvoyIngressHighMemoryUsage`, etc. |
| DDoS Pattern | `EnvoyIngressDDoSPattern`, `EnvoyIngressCapacityExhaustion`, `EnvoyIngressProxyFailure` |

### VMProbes

- Admin NLB probe: `http_2xx` to `/server_info`
- Cell ALB probes: `http_2xx_404` to each cell's health URL

### Stakater Reloader

Watches ConfigMaps for changes and triggers rolling restart:

```yaml
annotations:
  reloader.stakater.com/auto: "true"
  configmap.reloader.stakater.com/reload: "reloader-trigger-version"
```

## Per-Environment Cluster Configurations

### Dev (us-west-2)

| Setting | Value |
|---------|-------|
| Cells | `0002` only |
| Default cluster | `one-service-0002` |
| Concurrency | 4 |
| HPA | min 1, max 3 |
| Resources | 4 CPU / 28Gi |
| TMR DNS | `tenant-mapping-reader.tenant-mapping-reader.svc.cluster.local.` |

### Preprod US (us-east-1)

| Setting | Value |
|---------|-------|
| Cells | `0000`, `0001`, `0002`, `0003` |
| Default cluster | `one-service-0001` |
| Concurrency | 4 |
| HPA | min 4, max 20 |
| Resources | 4 CPU / 28Gi |

### Preprod EU (eu-central-1)

| Setting | Value |
|---------|-------|
| Cells | `0000`, `0004` |
| Default cluster | `one-service-0004` |
| Concurrency | 4 |
| HPA | min 4, max 20 |
| Resources | 4 CPU / 28Gi |

### Production US (us-east-1)

| Setting | Value |
|---------|-------|
| Cells | `0000`, `0001`, `0003`, `0004`, `0005`, `0006` |
| Default cluster | `one-service-0001` |
| Concurrency | 4 |
| HPA | min 4, max 20 |
| Resources | 4 CPU / 28Gi |

### Production EU (eu-central-1)

| Setting | Value |
|---------|-------|
| Cells | `0000`, `0002`, `0007` |
| Default cluster | `one-service-0002` |
| Concurrency | 4 |
| HPA | min 4, max 20 |
| Resources | 4 CPU / 28Gi |

## Adding a New Cell

Per `README_ADDING_CELL.md`, adding a cell requires:

1. **`externalServices`** — Add `ExternalName` Service entry with cell ALB hostname.
2. **`envoy.routing.clusters`** — Add static LOGICAL_DNS cluster definition with TLS.
3. **`externalALB`** — Add health check URL for VMProbe.

## Known Issue

The `EnvoyFrequentRestarts` alert references `namespace="envoy-egress-proxy"` — likely a copy-paste from the egress chart. Should be `envoy-ingress-proxy` for the ingress proxy.
