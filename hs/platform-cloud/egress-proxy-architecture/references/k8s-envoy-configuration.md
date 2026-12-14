# Kubernetes & Envoy Configuration

Full reference for the egress proxy Helm chart and Envoy configuration.

**Source:** `k8s_resources/infra-references/egress-proxy/helm/`

## Helm Chart Structure

```
infra-references/egress-proxy/helm/
├── Chart.yaml                              # envoy-egress-proxy v0.1.0
├── values.yaml                             # Base defaults (dev-oriented)
├── values.schema.json                      # JSON Schema for values
├── templates/
│   ├── envoy-raw-configmap.yaml            # Main Envoy config (envoy.yaml)
│   ├── deployment.yaml                     # Envoy Deployment + init containers
│   ├── service.yaml                        # Main NLB (LoadBalancer)
│   ├── service-admin.yaml                  # Admin NLB
│   ├── admin-service-clusterip.yaml        # ClusterIP for metrics scraping
│   ├── on-route-configmap.yaml             # Lua script ConfigMap
│   ├── hpa.yaml                            # HPA v2 (CPU + memory)
│   ├── pdb.yaml                            # PDB maxUnavailable: 1
│   ├── serviceMonitor.yaml                 # Prometheus scrape config
│   ├── prometheusRule.yaml                 # Alert and recording rules
│   ├── vmprobe.yaml                        # VictoriaMetrics blackbox probe
│   ├── reloader-trigger-version-configmap.yaml
│   ├── pre-stop-configmap.yaml             # Graceful shutdown script
│   └── serviceaccount.yaml
├── files/
│   ├── lua/on_route.lua                    # Lua cluster specifier
│   └── graceful-shutdown/prestop_script.sh
└── README.md, README_envoy_config.md       # Docs
```

## Envoy Configuration (envoy-raw-configmap.yaml)

### Admin Interface

```yaml
admin:
  address:
    socket_address:
      address: 0.0.0.0
      port_value: 9901
```

### Node Identity

```yaml
node:
  id: "envoy-proxy-<region>-<region>"
  cluster: "egress-proxy-<environment>-<region>"
  metadata:
    cloud: "AWS"
    region: <region>
    version: <image.tag>
```

### Listener

Single listener `main_listener` on `0.0.0.0:8080` with `HttpConnectionManager`:

- **Stat prefix:** `egress_http`
- **Access log:** JSON to stdout with request/response details, analyzer timing, tenant routing headers, SUV fields, upstream info
- **Tracing:** OpenTelemetry gRPC to `opentelemetry_collector` cluster
- **Request ID generation:** enabled

### HTTP Filter Chain

```
1. envoy.filters.http.wasm          (WASM analyzer — always)
2. envoy.filters.http.dynamic_forward_proxy  (SUV DNS — conditional)
3. envoy.filters.http.router         (final routing — always)
```

#### WASM Filter Configuration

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
        ENVIRONMENT: "<environment>"
        AWS_REGION: "<region>"
        TENANT_MAPPING_SERVICE_DNS: "<mappingService.dns>"
  configuration:
    "@type": type.googleapis.com/google.protobuf.StringValue
    value: '{"enabled": true, "fetch_on_start": true, ...}'
```

#### Dynamic Forward Proxy (conditional)

Only rendered when `.Values.envoy.suvRouting.enabled`:

```yaml
dns_cache_config:
  name: suv_dns_cache
  dns_lookup_family: V4_ONLY
  dns_refresh_rate: 30s
  dns_failure_refresh_rate:
    base_interval: 2s
    max_interval: 10s
  host_ttl: 300s
  max_hosts: 128
```

### Route Configuration

Single route `catch_all_route` using the **Lua cluster specifier plugin**:

```yaml
route:
  inline_cluster_specifier_plugin:
    extension:
      name: envoy.router.cluster_specifier_plugin.lua
      typed_config:
        source_code:
          filename: "/etc/envoy/on-route/script.lua"
        default_cluster: <envoy.routing.defaultCluster>
```

The Lua script reads `proxy-cluster-id` header. If empty/absent, Envoy uses the `default_cluster`.

### Clusters

#### Always-present clusters

1. **`tenant-mapping-reader-service`** — LOGICAL_DNS to `<mappingService.dns>:8080`
2. **`opentelemetry_collector`** — STRICT_DNS to `<openTelemetry.endpointAddress>:<port>`, HTTP/2

#### Per-environment static clusters

Injected verbatim from `envoy.routing.clusters` in values:

```yaml
{{- toYaml .Values.envoy.routing.clusters | nindent 8 }}
```

Each cluster is typically:
- Type: `LOGICAL_DNS`
- LB policy: `ROUND_ROBIN`
- Single endpoint: Galahad hostname on port 443
- TLS with SNI, TLS 1.2+, Alpaca CA validation

#### SUV cluster (conditional)

When `suvRouting.enabled`:

```yaml
- name: suv-dynamic-forward-proxy
  lb_policy: CLUSTER_PROVIDED
  cluster_type:
    name: envoy.clusters.dynamic_forward_proxy
    typed_config:
      dns_cache_config:
        name: suv_dns_cache
        ...
  transport_socket:
    # TLS with Alpaca CA
```

## Lua Cluster Specifier (`on_route.lua`)

```lua
local SUV_CLUSTER = "suv-dynamic-forward-proxy"

function envoy_on_route(route_handle)
  local cluster_id = route_handle:headers():get("proxy-cluster-id")
  if cluster_id == nil or cluster_id == "" then
    return nil  -- default_cluster from config
  end
  if cluster_id == SUV_CLUSTER then
    -- log authority for SUV visibility
  end
  return cluster_id
end
```

## Deployment

### Init Containers

| Container | Image | Purpose |
|-----------|-------|---------|
| `copy-wasm-filter-to-envoy-path` | `egress-analyzer-wasm:<tag>` | Runs `/copy-wasm.sh`, copies `analyzer.wasm` to `/wasm-modules` emptyDir |
| `get-alpaca-certs` | `wd-root-ca:latest` | Extracts WD eng + prod CA certs |
| `merge-certs-to-envoy` | `envoyproxy/envoy:<tag>` | Merges system CAs + Alpaca CAs into `/etc/ssl/certs/ca-certificates.crt` |

### Main Container

- Image: `envoyproxy/envoy:<tag>` (e.g. `v1.37.1`)
- Command: `/usr/local/bin/envoy` with args from values
- Ports: `http` (8080), `admin` (9901)
- Security: non-root (65534), read-only root FS, drop all caps
- Volumes: envoy config, Lua script, WASM binary, prestop script, certs, logs, tmp

### Environment Variables

| Variable | Source | Purpose |
|----------|--------|---------|
| `POD_NAME` | `metadata.name` | Envoy node ID, WASM host env |
| `POD_NAMESPACE` | `metadata.namespace` | WASM host env |
| `POD_IP` | `status.podIP` | Informational |
| `NODE_NAME` | `spec.nodeName` | Informational |
| `ADMIN_PORT` | Values | Admin port reference |
| `TENANT_MAPPING_SERVICE_DNS` | Values | TMR address |
| `ENVIROMENT` | Values | Environment name (note: typo in name, kept for backward compat) |
| `REGION` | Values | AWS region |

### Probes

| Probe | Endpoint | Port | Details |
|-------|----------|------|---------|
| Startup | `/server_info` | admin (9901) | 10s delay, 2s period, 30 failures |
| Liveness | `/server_info` | admin (9901) | 5s delay, 15s period, 3 failures |
| Readiness | `/envoy/analyzer/health/readiness` | http (8080) | 10s delay, 60s period, 2 failures |

### Graceful Shutdown

1. `terminationGracePeriodSeconds: 120`
2. PreStop hook runs `prestop_script.sh` which drains connections
3. Envoy args: `--drain-strategy immediate --drain-time-s 120`

### Topology and Scheduling

```yaml
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: topology.kubernetes.io/zone
    whenUnsatisfiable: ScheduleAnyway
```

### DNS Configuration

```yaml
dnsPolicy: ClusterFirst
dnsConfig:
  options:
    - name: ndots
      value: "2"    # domain.com resolved directly (no search suffix)
    - name: edns0   # larger DNS messages, DNSSEC support
```

## Services

### Main NLB

- Type: `LoadBalancer` (internal)
- Port: 443 → 8080
- TLS on NLB with ACM certificate
- HTTP/2 ALPN negotiation
- Health check: HTTP on admin port 9901, path `/ready`
- Cross-zone: enabled

### Admin NLB

- Separate LoadBalancer for admin access
- TLS on 443
- Used for metrics, dashboards, blackbox probes

### ExternalName Services

For each entry in `externalServices.services`, creates a K8s `ExternalName` Service pointing at the Galahad hostname. Used by the `one-service-*` default cluster pattern (mainly dev).

## Autoscaling

```yaml
autoscaling:
  enabled: true
  minReplicas: <per-env>
  maxReplicas: <per-env>
  targetCPUUtilizationPercentage: 70
  targetMemoryUtilizationPercentage: 75
```

| Environment | Min | Max | CPU Req/Limit | Memory Req/Limit |
|-------------|-----|-----|---------------|------------------|
| Dev | 1 | 3 | 4 / 4 | 28Gi / 28Gi |
| Preprod | 4 | 20 | 4 / 4 | 28Gi / 28Gi |
| Production | 4 | 20 | 4 / 4 | 28Gi / 28Gi |

## Observability

### ServiceMonitor

Scrapes `/stats/prometheus` on the admin port via the ClusterIP admin service.

### PrometheusRules

Organized into rule groups:

| Group | Metrics |
|-------|---------|
| `envoy.http.requests` | Request rates, success/error/client-error rates, alerts for >5% 5xx or >10% 4xx |
| `envoy.http.latency` | P50/P95/P99 latency, alerts for P95 >500ms or P99 >2s |
| `envoy.connections` | Active connections/requests, P95 connection duration, alerts for >5000 connections |
| `envoy.health` | Pod down, frequent restarts |
| `envoy.wasm.vm` | WASM VM reload failure/backoff |
| `envoy.clusters` | Cluster health (healthy/total hosts), timeout rates |
| `envoy.upstream.tenant_mapping_reader` | TMR request/success rates, latency, unavailability |
| `envoy.resources` | CPU/memory usage percentages, OOM risk |
| `envoy.egress.capacity_ddos` | DDoS detection: high request rates, connection floods, capacity exhaustion patterns |

### VMProbe

Blackbox HTTP probe against admin NLB + `/server_info` path.

### Stakater Reloader

Pod annotations trigger rolling restart when `reloader-trigger-version` ConfigMap changes (controlled by `reloader.version` in values).

## Per-Environment Cluster Values

Cluster-specific values files override the base chart:

### Dev (`clusters/dev-shared-network-us-west-2/`)

- `suvRouting.enabled: true` (only env with DFP)
- Default cluster: `wd5-svt`
- Clusters: `wd5-svt`, `wd11-svt`, `wd500-svt` (SVT Galahad endpoints)
- HPA: 1–3 replicas
- `EnvoyProxyDown` severity downgraded to `warning`

### Preprod US (`clusters/preprod-shared-network-us-east-1/`)

- Default cluster: `wd2-impl`
- Clusters: multiple `*-impl` data centers
- HPA: 4–20 replicas
- Upstream pattern: `sirg-virtual.*.impl.awswd`

### Preprod EU (`clusters/preprod-shared-network-eu-central-1/`)

- Default cluster: `wd103-impl`
- Similar to US preprod but EU-specific data centers

### Prod US (`clusters/production-shared-network-us-east-1/`)

- Default cluster: `wd1-prod`
- Clusters: up to `wd501-prod`
- HPA: 4–20 replicas
- Upstream pattern: `sirg-virtual.*.prod.awswd`

### Prod EU (`clusters/production-shared-network-eu-central-1/`)

- Default cluster: `wd3-prod`
- Fewer clusters than US (wd3, wd103, wd107, wd116)

## Access Log Format

The access log captures extensive routing information:

| Field | Source | Example |
|-------|--------|---------|
| `wd_tenant_id` | `REQ(wd-tenant)` | `workday-1` |
| `hs_tenant_id` | `REQ(proxy-hs-tenant-id)` | `a1` |
| `cluster_id` | `REQ(proxy-cluster-id)` | `wd1-prod` |
| `private_url` | `REQ(proxy-target-service-url)` | `https://sirg-virtual.wd1.prod.awswd` |
| `wd-tenant-data-center-name` | `REQ(proxy-tenant-data-center-name-id)` | `wd1-prod` |
| `suv_target_host` | `REQ(proxy-suv-target-host)` | (SUV URL or `-`) |
| `suv_gateway_url` | `REQ(x-suv-gateway-url)` | (SUV URL or `-`) |
| `analyzer_duration_ns` | `RESP(x-analyzer-duration-ns)` | `1234567` |
| `analyzer_duration_ms` | `RESP(x-analyzer-duration-ms)` | `1` |
| `upstream_cluster` | `%UPSTREAM_CLUSTER%` | `wd1-prod` |
| `upstream_host` | `%UPSTREAM_HOST%` | `1.2.3.4:443` |
| `total_duration_ms` | `%DURATION%` | `15` |
| `response_code` | `%RESPONSE_CODE%` | `200` |
| `response_flags` | `%RESPONSE_FLAGS%` | `-` or `UF` etc. |
