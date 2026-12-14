# WD Gateway Proxy - DevOps Handoff Guide

## Table of Contents

1. [Service Overview](#service-overview)
2. [Architecture & Traffic Flow](#architecture--traffic-flow)
   - [Sequence Diagram](#sequence-diagram)
   - [Traffic Flow Description](#traffic-flow-description)
   - [DynamoDB Dependency](#dynamodb-dependency)
3. [Monitoring & Alerting](#monitoring--alerting)
4. [Critical Alerts & Action Items](#critical-alerts--action-items)
   - [1. EnvoyProxyDown](#1-envoyproxydown)
   - [2. EnvoyHighServerErrorRate](#2-envoyhighservererrorrate)
   - [3. EnvoyHighP95Latency](#3-envoyhighp95latency)
   - [4. EnvoyHighP99Latency](#4-envoyhighp99latency)
   - [5. EnvoyMemoryNearLimit](#5-envoymemorynearlimit)
   - [6. EnvoyWasmVMReloadFailure](#6-envoywasmvmreloadfailure)
   - [7. TenantMappingReaderUnavailable](#7-tenantmappingreaderunavailable)
   - [8. EnvoyClusterNoHealthyHosts](#8-envoyclusternohealthyhosts)
   - [9. EnvoyHighCPUUsage](#9-envoyhighcpuusage)
   - [10. EnvoyHighConnectionCount](#10-envoyhighconnectioncount)
5. [Grafana Dashboard Guide](#grafana-dashboard-guide)
   - [Dashboard: WD Egress Proxy](#dashboard-wd-egress-proxy)
   - [Dashboard: Envoy Proxy Network Monitoring](#dashboard-envoy-proxy-network-monitoring)
6. [Common Troubleshooting Procedures](#common-troubleshooting-procedures)
   - [Procedure 1: Pod Restart](#procedure-1-pod-restart)
   - [Procedure 2: Check Envoy Admin Interface](#procedure-2-check-envoy-admin-interface)
   - [Procedure 3: Collect Diagnostics](#procedure-3-collect-diagnostics)
   - [Procedure 4: Scale Deployment](#procedure-4-scale-deployment)
   - [Procedure 5: Investigate DynamoDB Routing Errors](#procedure-5-investigate-dynamodb-routing-errors)
7. [Advanced Error Patterns & Debugging Guide](#advanced-error-patterns--debugging-guide)
   - [1. Cache Loading & Initialization Errors](#1-cache-loading--initialization-errors)
   - [2. WASM VM & Module Issues](#2-wasm-vm--module-issues)
   - [3. Request Latency Analysis](#3-request-latency-analysis)
   - [4. Memory & Resource Issues](#4-memory--resource-issues)
   - [5. Header & Validation Errors](#5-header--validation-errors)
   - [6. External Service Errors](#6-external-service-errors-tenant-mapping-reader)
   - [7. WASM Hostcall Boundary Overhead](#7-wasm-hostcall-boundary-overhead-technical-deep-dive)
   - [8. Test & Build Environment Issues](#8-test--build-environment-issues)
   - [9. Metrics & Observability Gaps](#9-metrics--observability-gaps)
   - [10. Configuration Issues](#10-configuration-issues)
   - [Top 5 Most Common Issues - Quick Reference](#-top-5-most-common-issues---quick-reference)
   - [Performance Baselines & Thresholds](#-performance-baselines--thresholds)
8. [Quick Reference - Groundcover Queries](#quick-reference---groundcover-queries)
   - [Finding Error Patterns](#finding-error-patterns)
   - [Finding DynamoDB-Related Issues](#finding-dynamodb-related-issues)
   - [Tracing Requests](#tracing-requests)
9. [Environment-Specific Information](#environment-specific-information)
10. [Escalation Path](#escalation-path)
11. [Important Commands Cheat Sheet](#important-commands-cheat-sheet)
12. [Contact Information](#contact-information)
13. [Additional Resources](#additional-resources)

---

## Service Overview

**Service Name:** WD Gateway Proxy (Envoy Egress Proxy)  
**Namespace:** `envoy-egress-proxy`  
**Deployment Locations:** All Cells (AWS VPCs) in Shared-Network  
**Environments:**
- Production Data Plane
- Preprod Data Plane
- Dev Data Plane

**Observability Platform:** Groundcover

**Repository:** [wd-gateway-proxy](https://github.com/HiredScore/wd-gateway-proxy)  
**WASM Filter Location:** `/filters/wasm-modules/analyzer`  
**Prometheus Rules:** `/obseravbility/monitoring/prometheus-rules.yaml`  
**Architecture Documentation:** `/.github/README.md`

---

## Architecture & Traffic Flow

### Sequence Diagram

The following diagram illustrates the request flow through the WD Gateway Proxy service (Workday Egress Flow):

```mermaid
sequenceDiagram
    participant HS as HiredScore Cells<br/>(Internal Client)
    participant Envoy as Envoy Egress Proxy<br/>(envoy-egress-proxy)
    participant WASM as WASM Analyzer Filter<br/>(Tenant Analysis)
    participant TMR as Tenant Mapping Reader<br/>(Go Service)
    participant DynamoDB as DynamoDB<br/>(wd-hs-mapping,<br/>hs-tenant-metadata,<br/>hs-service-metadata)
    participant LuaRoute as Lua On-Route<br/>(Cluster Selection)
    participant Cluster as Static Cluster<br/>(WD Data Center)
    participant Venice as Venice<br/>(Network Gateway)
    participant Galahad as Workday Galahad<br/>(PrivateLink)
    participant OMS as Workday OMS<br/>(Target Service)

    Note over HS,OMS: Phase 1: Background Cache Loading (5-15s)
    
    Envoy->>WASM: on_configure() - Enable ticks
    activate WASM
    loop Every 5s (up to 30s)
        WASM->>TMR: Fetch WD Tenant & DC mappings
        Note over TMR,DynamoDB: Tenant Mapping Reader loads<br/>mapping data from DynamoDB
        TMR->>DynamoDB: GetItem/Query WD Tenant MetaData
        DynamoDB-->>TMR: Tenant mapping records
        TMR->>DynamoDB: GetItem/Query Data Center MetaData
        DynamoDB-->>TMR: DC → Galahad SNI records
        TMR-->>WASM: Return mapping data
        WASM->>WASM: Populate caches
        alt Both caches populated
            WASM->>WASM: Disable ticking ✅
        end
    end
    deactivate WASM

    Note over HS,OMS: Phase 2: Request Processing (1-2ms per request)

    HS->>Envoy: 1. HTTP/HTTPS Request<br/>(WD-Tenant header)
    activate Envoy
    
    Envoy->>WASM: 2. on_http_request_headers()<br/>(Extract WD-Tenant)
    activate WASM
    
    alt Tenant in Cache
        WASM->>WASM: 3a. Cache Hit - Lookup 1<br/>WD-Tenant → Data Center Name<br/>(1-2ms)
        WASM->>WASM: 3b. Cache Hit - Lookup 2<br/>Data Center → Galahad SNI<br/>(1-2ms)
        Note over WASM: Tenant mapping found<br/>in local cache
    else Tenant NOT in Cache
        WASM->>TMR: 3c. Cache Miss - Fetch Mapping<br/>(100-500ms)
        activate TMR
        Note over TMR,DynamoDB: Tenant Mapping Reader loads<br/>tenant row(s) from DynamoDB
        TMR->>DynamoDB: GetItem/Query WD Tenant MetaData<br/>(Get Data Center Name)
        activate DynamoDB
        DynamoDB-->>TMR: Data Center Name
        deactivate DynamoDB
        
        TMR->>DynamoDB: GetItem/Query Data Center MetaData<br/>(Get Galahad PrivateLink)
        activate DynamoDB
        DynamoDB-->>TMR: Galahad SNI
        deactivate DynamoDB
        
        TMR-->>WASM: Tenant Mapping Data<br/>(or error: TENANT_NOT_FOUND,<br/>DATA_CENTER_NOT_FOUND,<br/>CACHE_LOAD_FAILED)
        deactivate TMR
        WASM->>WASM: Store in Cache
    end
    
    WASM->>WASM: 4. Set routing headers<br/>:authority = Galahad SNI<br/>proxy-cluster-id = DC Name
    WASM-->>Envoy: Action::Continue
    deactivate WASM
    
    Envoy->>LuaRoute: 5. envoy_on_route()<br/>(Read proxy-cluster-id)
    activate LuaRoute
    LuaRoute->>LuaRoute: Select static cluster<br/>(by DC name)
    LuaRoute-->>Envoy: Return cluster name
    deactivate LuaRoute
    
    Envoy->>Cluster: 6. Route to static cluster<br/>(e.g., "wd-18-prod")
    activate Cluster
    
    Cluster->>Venice: 7. Forward via Venice<br/>network gateway
    activate Venice
    
    Venice->>Galahad: 8. Forward to Workday Galahad<br/>(SNI routing via :authority)
    activate Galahad
    
    Galahad->>OMS: 9. Route to Workday OMS
    activate OMS
    
    OMS->>OMS: 10. Process Request
    
    OMS-->>Galahad: 11. Response
    deactivate OMS
    
    Galahad-->>Venice: 12. Response
    deactivate Galahad
    
    Venice-->>Cluster: 13. Response
    deactivate Venice
    
    Cluster-->>Envoy: 14. Response
    deactivate Cluster
    
    Envoy-->>HS: 15. HTTP Response<br/>(back to client)
    deactivate Envoy

    Note over HS,OMS: Total Latency:<br/>Cache Hit: 1-2ms + upstream latency<br/>Cache Miss: 100-500ms + upstream latency
    Note over DynamoDB: Tables (env-region-prefixed):<br/>wd-hs-mapping, hs-tenant-metadata,<br/>hs-service-metadata — WD Tenant & DC MetaData
```

### Traffic Flow Description

#### **1. Request Egress (HiredScore Cells → Envoy)**
- Internal clients from HiredScore Cells send requests to the Envoy Egress Proxy
- Requests include tenant identification header:
  - `WD-Tenant`: Workday tenant identifier (e.g., `acme_prod`)
- All traffic flows through the shared network infrastructure

#### **2. WASM Filter Processing**
- **WASM Analyzer Filter** intercepts every request
- Extracts `WD-Tenant` header
- Performs two-level cache lookup:
  - **Lookup 1**: WD-Tenant → Data Center Name (e.g., `wd-18-prod`)
  - **Lookup 2**: Data Center Name → Galahad PrivateLink SNI (e.g., `wd18.myworkday.com`)

#### **3. Cache Resolution**
Two scenarios:
- **Cache Hit (Fast Path):** 
  - Both tenant and data center mappings found in local cache
  - Latency: 1-2ms
  - Most common case after warmup (95%+ of requests)

- **Cache Miss (Lazy Loading):**
  - First request for new tenant triggers cache load
  - Latency: 100-500ms (includes DynamoDB query)
  - Subsequent requests use cached data

#### **4. Routing Header Setup**
- WASM filter sets routing headers:
  - `:authority`: Galahad PrivateLink SNI for TLS/SNI routing (e.g., `wd18.myworkday.com`)
  - `proxy-cluster-id`: Data Center Name / Cluster identifier (e.g., `wd-18-prod`)

#### **5. Lua On-Route Cluster Selection**
- Lua script reads `proxy-cluster-id` header
- Selects appropriate static Envoy cluster (pre-configured per Workday Data Center)
- Returns cluster name to Envoy's routing engine

#### **6. Request Forwarding via Venice**
- Envoy forwards request to selected static cluster
- Cluster routes via Venice network gateway
- Venice handles PrivateLink connectivity to Workday

#### **7. Workday Galahad → OMS**
- Venice forwards to Workday Galahad using SNI routing (`:authority` header)
- Galahad routes to appropriate Workday OMS instance
- OMS processes the request

#### **8. Response Path**
- Response flows back: OMS → Galahad → Venice → Envoy → HiredScore Cells
- Envoy applies response transformations if configured

#### **Key Components:**

| Component | Purpose | Critical For |
|-----------|---------|--------------|
| **Envoy Egress Proxy** | Entry point, request routing | All traffic |
| **WASM Analyzer Filter** | Tenant-to-DC mapping, Galahad SNI resolution | Workday routing |
| **Tenant Mapping Reader** | WD Tenant & DC mapping data from DynamoDB | Cache population |
| **DynamoDB** | Authoritative source for tenant/DC mappings | Routing decisions |
| **Lua On-Route** | Static cluster selection | Cluster routing |
| **Static Clusters** | Pre-configured per Workday Data Center | Upstream connectivity |
| **Venice** | Network gateway for PrivateLink | Workday connectivity |
| **Workday Galahad** | Workday's gateway service | Workday routing |
| **Workday OMS** | Workday OMS service | Business functionality |

#### **Failure Scenarios:**

1. **Envoy Proxy Down** → Complete outage for affected pod
2. **WASM Filter Failure** → Unable to determine tenant routing → 503 errors
3. **Tenant Mapping Reader Unavailable** → New tenants fail, cached tenants OK → `CACHE_LOAD_FAILED`
4. **DynamoDB Issues** → Cannot load tenant mappings → `CACHE_LOAD_FAILED`
5. **Missing Tenant Data** → Tenant not found in DynamoDB → `TENANT_NOT_FOUND`
6. **Missing Data Center Data** → Data Center not in DynamoDB → `DATA_CENTER_NOT_FOUND`
7. **No Healthy Cluster** → Traffic to specific Workday DC fails
8. **Venice/Galahad Down** → Workday connectivity issues

---

### DynamoDB Dependency

The WD Gateway Proxy relies on **DynamoDB** as the authoritative source for routing decisions. The Tenant Mapping Reader service (Go-based microservice) reads mapping rows from DynamoDB tables (via the AWS SDK) to determine which Workday Data Center and Galahad PrivateLink should handle traffic for specific Workday tenants.

#### **DynamoDB tables**

| Logical dataset | Typical tables (env/region-prefixed) | Impact if Missing/Incorrect |
|-----------------|--------------------------------------|---------------------------|
| **WD Tenant MetaData** | e.g. `wd-hs-mapping`, `hs-tenant-metadata` | `TENANT_NOT_FOUND` errors |
| **Data Center MetaData** | e.g. `hs-service-metadata` (and related items) | `DATA_CENTER_NOT_FOUND`, routing failures, incorrect DC selection |

#### **Data Flow:**

```
Request Headers (WD-Tenant)
         ↓
  WASM Analyzer Filter
         ↓
Tenant Mapping Reader Service (Go)
         ↓
    DynamoDB read (GetItem / Query)
         ↓
1. WD Tenant MetaData → Get Data Center Name (e.g., "wd-18-prod")
2. Data Center MetaData → Get Galahad PrivateLink SNI (e.g., "wd18.myworkday.com")
         ↓
    Return Mapping Data
         ↓
    Cache in WASM Filter
         ↓
  Route to Target Workday DC via Venice
```

#### **Common Error Scenarios**

| Error Code | Cause | Resolution |
|------------|-------|------------|
| `TENANT_NOT_FOUND` | No entry in **WD Tenant MetaData** for the provided `WD-Tenant` header | Verify tenant exists in DynamoDB<br/>Check tenant onboarding process<br/>Validate header value |
| `DATA_CENTER_NOT_FOUND` | No entry in **Data Center MetaData** for the Data Center name | Verify Data Center is registered in DynamoDB<br/>Check Data Center name spelling<br/>Confirm Data Center configuration |
| `CACHE_LOAD_FAILED` | Tenant Mapping Reader cannot reach DynamoDB<br/>OR<br/>DynamoDB API call failed/throttled/timed out | Check AWS DynamoDB health and IAM permissions<br/>Verify region and table names (`HIREDSCORE_ENVIRONMENT`, `AWS_REGION`)<br/>Check Tenant Mapping Reader logs<br/>Review throttling / on-demand capacity in CloudWatch |

#### **Troubleshooting DynamoDB-Related Issues**

**1. TENANT_NOT_FOUND Errors:**
```bash
# Check logs for the specific tenant
kubectl logs <pod-name> -n envoy-egress-proxy | grep "TENANT_NOT_FOUND" | grep -o "WD-Tenant:[^,]*"

# Verify tenant exists in DynamoDB (wd-hs-mapping / tenant metadata)
# Use AWS Console, CLI, or your tenant-mapping change process
# Search for the WD-Tenant value
```

**Steps:**
1. Extract the tenant ID from the error logs
2. Verify tenant exists in the **WD Tenant MetaData** DynamoDB dataset (see tables above)
3. If missing → Contact tenant onboarding team
4. If exists → Check data format and structure
5. Check if tenant was recently added (may need cache refresh)

**2. DATA_CENTER_NOT_FOUND Errors:**
```bash
# Check logs for the specific data center
kubectl logs <pod-name> -n envoy-egress-proxy | grep "DATA_CENTER_NOT_FOUND" | grep -o "dc_name:[^,]*"

# Verify data center exists in DynamoDB (service metadata)
# Use AWS Console, CLI, or your DC registration process
# Search for the data center name
```

**Steps:**
1. Extract the data center name from the error logs
2. Verify data center exists in the **Data Center MetaData** DynamoDB dataset (see tables above)
3. If missing → Data center needs to be registered
4. If exists → Check that it has correct Galahad PrivateLink SNI configured
5. Verify data center name format

**3. CACHE_LOAD_FAILED Errors:**
```bash
# Check Tenant Mapping Reader service logs
kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy | grep -i "dynamodb\|cache\|error"

# Check DynamoDB connectivity from the reader pod
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-egress-proxy -- curl -s http://localhost:8080/health/dynamodb
```

**Steps:**
1. Check AWS DynamoDB availability for the account/region
2. Verify the pod’s IAM role can call DynamoDB on the expected tables
3. Confirm `AWS_REGION` and `HIREDSCORE_ENVIRONMENT` match the prefixed table names
4. Review Tenant Mapping Reader logs for throttling (`ProvisionedThroughputExceededException`, retries)
5. In CloudWatch, review DynamoDB consumed capacity, latency, and user errors for the tables

**4. DynamoDB performance issues:**

**Symptoms:**
- High latency on cache miss scenarios (> 1 second)
- Frequent `CACHE_LOAD_FAILED` errors
- Tenant Mapping Reader timeouts

**Investigation:**
```bash
# CloudWatch: DynamoDB → Tables → Metrics (latency, throttles, errors)
# Reader: kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy --tail=200
```

**Actions:**
1. Check for hot partitions or sustained throttling; adjust capacity mode or traffic if needed
2. Verify GSIs and access patterns match Tenant Mapping Reader operations
3. Confirm no VPC endpoint or security-group regressions blocking DynamoDB

#### **DynamoDB access**

**Connection details:**
- **Service:** Tenant Mapping Reader (Go service)
- **Protocol:** AWS DynamoDB API (AWS SDK for Go v2)
- **Data:** Logical **WD Tenant MetaData** and **Data Center MetaData** are stored across tables such as `{env}-{region}-wd-hs-mapping`, `{env}-{region}-hs-tenant-metadata`, `{env}-{region}-hs-service-metadata`

**Deployment:**
- Tenant Mapping Reader is deployed as a Go service in Kubernetes
- Also exposed via AWS Lambda Function URL for external access
- In-cluster communication uses Kubernetes service DNS for lower latency

#### **Monitoring DynamoDB health**

**Key metrics to watch:**
1. **Successful request latency** (GetItem, Query, Scan as used by operations)
2. **Throttled requests** — should be near zero
3. **User errors** (4xx from application) — should be 0
4. **Tenant Mapping Reader** `/health/dynamodb` and Prometheus metrics

**Alert thresholds:**
- Elevated read latency or throttling → investigate table capacity and hot keys
- Rising `dynamodb_errors_total` in reader metrics → check IAM and table names

#### **Cache Behavior**

**Cache Strategy:**
- **Cache Hit:** Mapping served from local WASM cache (1-2ms)
- **Cache Miss:** Query DynamoDB via Tenant Mapping Reader (100-500ms)
- **Cache Duration:** Until pod restart or explicit invalidation
- **Cache Scope:** Per Envoy pod (not shared across pods)
- **Two-Level Cache:**
  - **Level 1:** WD Tenant → Data Center Name
  - **Level 2:** Data Center Name → Galahad PrivateLink SNI

**Cache Invalidation:**
```bash
# To force cache refresh, restart Envoy pods
kubectl rollout restart deployment <deployment-name> -n envoy-egress-proxy

# Or delete specific pod to refresh cache
kubectl delete pod <pod-name> -n envoy-egress-proxy
```

**Note:** After DynamoDB data updates, changes are eventually consistent across all Envoy pods as their caches expire or pods restart.

---

## Monitoring & Alerting

### Alert Configuration
- **Location:** `/obseravbility/monitoring/prometheus-rules.yaml`
- **Type:** PrometheusRules (monitoring.coreos.com/v1)
- **Alert Manager:** Configured in the `monitoring` namespace
- **Alert Documentation:** See `/obseravbility/monitoring/PROMETHEUS_ALERTS.md` for detailed alert analysis

### Grafana Dashboards

Three comprehensive dashboards are available for monitoring:

1. **WD Envoy Egress Proxy** (`grafana-general-clusters.json`)
   - Main operational dashboard
   - HTTP traffic, WASM filter, upstream clusters, tenant mapping reader, resource utilization
   - **Location:** `/obseravbility/grafana/grafana-general-clusters.json`

2. **Envoy Egress Proxy Load - Groundcover** (`envoy-egress-proxy-groundcover-dashboard.json`)
   - Capacity and load monitoring using Groundcover metrics
   - CPU/Memory by pod, request rates, latency, error rates
   - **Location:** `/obseravbility/grafana/envoy-egress-proxy-groundcover-dashboard.json`

3. **Envoy Egress Proxy Network Monitoring** (`grafana-envoy-egress-proxy-network.json`)
   - Network-level metrics and deep analysis
   - Connection metrics, latency percentiles, network traffic, gRPC status codes
   - **Location:** `/obseravbility/grafana/grafana-envoy-egress-proxy-network.json`

### Alert Groups
The Prometheus rules include the following alert groups:
1. **envoy.http.requests** - HTTP request processing & errors
2. **envoy.http.latency** - Request latency & performance
3. **envoy.connections** - Connections & active requests
4. **envoy.health** - Envoy proxy health
5. **envoy.wasm.vm** - WASM VM health
6. **envoy.clusters** - Upstream cluster health
7. **envoy.upstream.tenant_mapping_reader** - Tenant Mapping Reader service monitoring
8. **envoy.resources** - Resource utilization (CPU, memory)
9. **envoy.egress.capacity_ddos** - Egress proxy capacity & DDoS detection

See [PROMETHEUS_ALERTS.md](obseravbility/monitoring/PROMETHEUS_ALERTS.md) for complete alert documentation.

---

## Critical Alerts & Action Items

### 🚨 **1. EnvoyProxyDown**
**Severity:** Critical  
**Condition:** Envoy proxy pod is not responding for 1+ minute  
**Impact:** Complete service outage for affected pod  
**Alert Expression:** `absent(up{job="egress-proxy"})`

#### **Action Steps:**
1. **Check pod status:**
   ```bash
   kubectl get pods -n envoy-egress-proxy
   kubectl describe pod <pod-name> -n envoy-egress-proxy
   ```

2. **Check for OOMKill events:**
   ```bash
   kubectl get events -n envoy-egress-proxy --sort-by='.lastTimestamp' | grep -i oom
   ```

3. **Review pod logs:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy --tail=200
   ```

4. **Check resource limits:**
   ```bash
   kubectl get pod <pod-name> -n envoy-egress-proxy -o yaml | grep -A 5 resources
   ```

5. **If pod is in CrashLoopBackOff:**
   - Check previous logs: `kubectl logs <pod-name> -n envoy-egress-proxy --previous`
   - Verify configuration issues
   - Check WASM module integrity (see `/filters/wasm-modules/analyzer/`)

6. **Escalate if:**
   - Pod cannot be recovered after restart
   - Multiple pods are down simultaneously
   - Issue persists for >5 minutes

---

### 🚨 **2. EnvoyHighServerErrorRate**
**Severity:** Critical  
**Condition:** 5xx error rate > 5% for 3+ minutes  
**Impact:** Service reliability degradation, user-facing errors

#### **Possible Causes:**
- WASM filter errors (tenant not found, cache issues)
- Upstream service failures (Workday Galahad/Venice connectivity)
- Configuration errors

#### **Action Steps:**
1. **Check error distribution in Groundcover:**
   - Filter by namespace: `envoy-egress-proxy`
   - Look for error patterns in logs

2. **Verify WASM filter health:**
   ```bash
   # Check for WASM-related errors
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "wasm\|analyzer"
   ```

3. **Check analyzer readiness endpoint:**
   - Use port-forward: `kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000`
   - Check: `curl http://localhost:19000/envoy/analyzer/health/readiness`

4. **Verify upstream connectivity:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "upstream\|connection\|venice\|galahad"
   ```

5. **Check Grafana Dashboard:**
   - Navigate to "WD Envoy Egress Proxy" dashboard (`grafana-general-clusters.json`)
   - Review "Response Codes (Stacked)" panel
   - Check "Upstream Errors & Timeouts" panel
   - Or check "Error Rate (5xx)" panel in "Envoy Egress Proxy Load - Groundcover" dashboard

6. **If WASM filter issues:**
   - Check tenant-mapping-reader service health
   - Verify cache loading status (WD Tenant MetaData and Data Center MetaData)
   - Review recent tenant configuration changes in DynamoDB

7. **Escalate if:**
   - Error rate continues to rise
   - Multiple Workday Data Centers affected
   - Upstream services (Venice/Galahad) report as healthy

---

### ⚠️ **3. EnvoyHighP95Latency**
**Severity:** Warning  
**Condition:** P95 request latency > 500ms for 5+ minutes  
**Impact:** Degraded user experience

#### **Expected Latency:**
- Cache hit: 1-2ms (WASM processing)
- Cache miss (first request): 100-500ms (loads from tenant-mapping-reader)

#### **Possible Causes:**
- Cache not loaded (analyzer not ready)
- Tenant mapping reader service slow
- Upstream service delays

#### **Action Steps:**
1. **Check latency metrics in Grafana:**
   - Open "WD Envoy Egress Proxy" dashboard
   - Review "Downstream Request Latency (P50/P75/P95/P99)" panel
   - Or check "P95 Latency (Downstream)" panel in "Envoy Egress Proxy Load - Groundcover" dashboard
   - Compare P50 vs P95 to identify if it's widespread

2. **Verify analyzer cache status:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000
   curl http://localhost:19000/envoy/analyzer/health/readiness
   ```

3. **Check tenant-mapping-reader latency:**
   - Navigate to "WD Envoy Egress Proxy" dashboard
   - Review "Tenant Mapping Reader P95 Latency" panel in the "Tenant Mapping Reader Service" section

4. **Check upstream cluster latency:**
   - Review "Upstream Request Latency (P50/P75/P95/P99)" panel in "WD Envoy Egress Proxy" dashboard
   - Or check "Upstream P95 Latency by Cluster" panel in "Envoy Egress Proxy Load - Groundcover" dashboard
   - Identify which Workday Data Center cluster is slow

5. **Review active requests:**
   ```bash
   # Check if requests are queuing
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "active\|pending"
   ```

6. **Mitigate:**
   - If cache issue: Restart affected pods to reload cache
   - If upstream issue: Check with service owners
   - If tenant-mapping-reader issue: Check AWS Lambda health

7. **Escalate if:**
   - Latency exceeds 2000ms (P99)
   - Issue affects multiple environments
   - Root cause unclear after initial investigation

---

### 🚨 **4. EnvoyHighP99Latency**
**Severity:** Critical  
**Condition:** P99 request latency > 2 seconds for 3+ minutes  
**Impact:** Severe performance degradation

#### **Action Steps:**
1. **Immediate investigation required**
2. **Check for cache loading issues:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "cache\|loading"
   ```

3. **Review active request count:**
   - Check "Active Connections & Requests" panel in "WD Envoy Egress Proxy" dashboard
   - High active requests may indicate blocking

4. **Check WASM VM status:**
   - Review "WASM Analyzer Filter" section in "WD Envoy Egress Proxy" dashboard
   - Check "WASM VM Reload Failures", "WASM VM Reload Backoff" panels
   - Look for VM reload failures or backoff

5. **Consider pod restart if:**
   - Cache appears corrupted
   - WASM VM in failed state
   - No upstream issues identified

6. **Escalate immediately if:**
   - Issue affects production environment
   - Multiple pods showing same symptoms
   - Latency continues to increase

---

### 🚨 **5. EnvoyMemoryNearLimit**
**Severity:** Critical  
**Condition:** Memory usage > 95% of limit for 2+ minutes  
**Impact:** Imminent pod OOMKill

#### **Action Steps:**
1. **Check current memory usage:**
   ```bash
   kubectl top pod -n envoy-egress-proxy
   ```

2. **Review memory growth in Grafana:**
   - Check "Memory Usage Percentage" panel in "WD Envoy Egress Proxy" dashboard
   - Or check "Memory Usage % by Pod (Groundcover)" panel in "Envoy Egress Proxy Load - Groundcover" dashboard
   - Check "Envoy Memory Internals" panel for heap + allocated memory details

3. **Immediate mitigation:**
   ```bash
   # Restart pod before OOMKill
   kubectl delete pod <pod-name> -n envoy-egress-proxy
   ```

4. **Check for memory leak indicators:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "memory\|allocation"
   ```

5. **Review WASM filter cache size:**
   - WASM filter cache may be growing too large
   - Check tenant count and cache policies

6. **Post-incident:**
   - Review memory limits: May need to increase
   - Check for connection leaks
   - Analyze request accumulation patterns

7. **Escalate if:**
   - Issue recurs after pod restart
   - Memory limits appear insufficient for workload
   - Memory leak suspected

---

### 🚨 **6. EnvoyWasmVMReloadFailure**
**Severity:** Critical  
**Condition:** WASM Analyzer VM reload failed (any failures in 5 minutes)  
**Impact:** WASM filter not functioning, traffic processing affected

#### **Action Steps:**
1. **Check WASM module integrity:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "wasm.*fail\|compilation\|module"
   ```

2. **Verify WASM file availability:**
   - Check if ConfigMap/Volume with WASM module is mounted correctly
   ```bash
   kubectl describe pod <pod-name> -n envoy-egress-proxy | grep -A 10 "Volumes"
   ```
   - Verify WASM file exists: `/etc/envoy/wasm-analyzer/analyzer.wasm`
   - Check init container logs: `kubectl logs <pod-name> -n envoy-egress-proxy -c copy-wasm`

3. **Check for configuration errors:**
   ```bash
   kubectl get envoyfilter -n envoy-egress-proxy
   kubectl describe envoyfilter <filter-name> -n envoy-egress-proxy
   ```

4. **Review Envoy admin logs:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000
   curl http://localhost:19000/logging
   ```

5. **Check recent deployments:**
   - Verify if recent WASM module updates occurred
   - Check WASM filter image: `proxy/egress-analyzer-wasm` (see `/filters/wasm-modules/analyzer/`)
   - Roll back if newly deployed module is faulty

6. **Escalate immediately:**
   - Contact WASM filter development team
   - Provide full error logs
   - Prepare to roll back to last known good version
   - Reference: `/filters/wasm-modules/analyzer/` for source code

---

### 🚨 **7. TenantMappingReaderUnavailable**
**Severity:** Critical  
**Condition:** Tenant mapping reader returning 5xx errors or timeouts for 2+ minutes  
**Impact:** 
- Analyzer cache loading fails → `CACHE_LOAD_FAILED` errors
- New tenant requests receive 503 errors
- Existing cached tenants continue to work

**Related Errors:**
- `CACHE_LOAD_FAILED` - Cannot load tenant mapping from reader
- `TENANT_NOT_FOUND` - Tenant not in DynamoDB (wd-hs-mapping / tenant metadata)
- `DATA_CENTER_NOT_FOUND` - Data Center not registered in DynamoDB

#### **Action Steps:**
1. **Check tenant-mapping-reader service health:**
   ```bash
   kubectl get svc tenant-mapping-reader-service -n envoy-egress-proxy
   kubectl get endpoints tenant-mapping-reader-service -n envoy-egress-proxy
   ```

2. **Review service logs for specific errors:**
   ```bash
   kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy --tail=200
   
   # Look for specific error patterns
   kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy | grep -i "CACHE_LOAD_FAILED\|TENANT_NOT_FOUND\|DATA_CENTER_NOT_FOUND\|dynamodb\|error"
   ```

3. **Check DynamoDB connectivity and health:**
   ```bash
   kubectl exec -it <tenant-mapping-reader-pod> -n envoy-egress-proxy -- curl -s http://localhost:8080/health/dynamodb
   ```
   
   - Navigate to DynamoDB console for the account/region
   - Confirm tables exist for **WD Tenant MetaData** and **Data Center MetaData** (see [DynamoDB dependency](#dynamodb-dependency))
   - Review CloudWatch metrics: throttles, latency, user errors

4. **Check AWS configuration:**
   - Verify the pod service account / IAM role allows `dynamodb:GetItem`, `dynamodb:Query`, `dynamodb:Scan` as needed
   - Confirm `AWS_REGION` and `HIREDSCORE_ENVIRONMENT` match the prefixed table names

5. **Check in Grafana:**
   - Navigate to "WD Envoy Egress Proxy" dashboard
   - Review "Tenant Mapping Reader RPS" panel
   - Review "Tenant Mapping Reader Errors" panel
   - Review "Tenant Mapping Reader P95 Latency" panel

6. **For specific error types:**
   - **CACHE_LOAD_FAILED:** DynamoDB connectivity, IAM, throttling, or Tenant Mapping Reader issue
   - **TENANT_NOT_FOUND:** Verify tenant exists in **WD Tenant MetaData** DynamoDB data
   - **DATA_CENTER_NOT_FOUND:** Verify data center exists in **Data Center MetaData** DynamoDB data

7. **Temporary mitigation:**
   - Existing cached tenants unaffected
   - New tenants will fail until service recovered
   - Consider restarting pods to refresh cache if data recently added

8. **Escalate if:**
   - Service does not recover within 5 minutes
   - Sustained DynamoDB throttling or elevated read latency
   - IAM or table configuration regressions
   - Requires infrastructure team intervention

**See also:** [DynamoDB Dependency](#dynamodb-dependency) section for detailed troubleshooting

---

### ⚠️ **8. EnvoyClusterNoHealthyHosts**
**Severity:** Critical  
**Condition:** Upstream cluster has 0 healthy hosts for 1+ minute  
**Impact:** All traffic to that cluster fails

#### **Action Steps:**
1. **Identify affected cluster:**
   - Check alert label: `envoy_cluster_name`

2. **Check cluster health in Grafana:**
   - Navigate to "WD Envoy Egress Proxy" dashboard
   - Review "Cluster Health Percentage" panel in the "Upstream Clusters" section
   - Or check "Cluster State" panel in "Envoy Egress Proxy Network Monitoring" dashboard

3. **Verify backend service:**
   ```bash
   # Find backend service name from cluster name
   kubectl get svc -A | grep <cluster-name>
   kubectl get endpoints <service-name> -n <namespace>
   ```

4. **Check backend pod health:**
   ```bash
   kubectl get pods -n <backend-namespace> -l app=<backend-app>
   kubectl describe pods -n <backend-namespace> -l app=<backend-app>
   ```

5. **Verify network connectivity:**
   ```bash
   kubectl exec -it <envoy-pod> -n envoy-egress-proxy -- curl <backend-service-url>
   ```

6. **Check Envoy cluster configuration:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000
   curl http://localhost:19000/clusters | grep <cluster-name>
   ```

7. **Escalate to:**
   - Backend service team
   - Network team if connectivity issues
   - Platform team if configuration issues

---

### ⚠️ **9. EnvoyHighCPUUsage**
**Severity:** Warning  
**Condition:** CPU usage > 80% for 5+ minutes  
**Impact:** Potential throttling and latency increase

#### **Action Steps:**
1. **Check current CPU usage:**
   ```bash
   kubectl top pod -n envoy-egress-proxy
   ```

2. **Review CPU metrics in Grafana:**
   - Check "CPU Usage Percentage" panel in "WD Envoy Egress Proxy" dashboard
   - Or check "CPU Usage % by Pod (Groundcover)" panel in "Envoy Egress Proxy Load - Groundcover" dashboard

3. **Check request rate:**
   - Review "Total Request Rate" panel
   - Determine if high load is justified by traffic

4. **Consider scaling:**
   ```bash
   # Check current replica count
   kubectl get deployment -n envoy-egress-proxy
   
   # Scale up if needed
   kubectl scale deployment <deployment-name> -n envoy-egress-proxy --replicas=<new-count>
   ```

5. **Check for inefficient processing:**
   - High CPU with low traffic may indicate issue
   - Review WASM filter CPU usage patterns

6. **Long-term actions:**
   - Review CPU limits and requests
   - Consider HPA (Horizontal Pod Autoscaler)
   - Optimize WASM filter if needed

---

### ⚠️ **10. EnvoyHighConnectionCount**
**Severity:** Warning  
**Condition:** Active connections > 5000 for 5+ minutes  
**Impact:** Potential capacity issues

#### **Action Steps:**
1. **Check connection metrics:**
   - Review "Active Connections & Requests" panel in "WD Envoy Egress Proxy" dashboard
   - Or check "Active Connections (Downstream)" panel in "Envoy Egress Proxy Load - Groundcover" dashboard
   - Or check "All HTTP Response & Active Downstream Connections" panel in "Envoy Egress Proxy Network Monitoring" dashboard

2. **Verify if connections are legitimate:**
   ```bash
   kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "connection"
   ```

3. **Check for connection leaks:**
   - Review connection duration in "Envoy Egress Proxy Network Monitoring" dashboard
   - Check "Connection Resets" panel in "WD Envoy Egress Proxy" or "Envoy Egress Proxy Network Monitoring" dashboard
   - Review "Total Failed Connections" and "Total Destroyed Connections" panels

4. **Consider scaling:**
   ```bash
   kubectl scale deployment <deployment-name> -n envoy-egress-proxy --replicas=<new-count>
   ```

5. **Check for DDoS or abnormal traffic:**
   - Review traffic patterns in Groundcover
   - Check for unusual source IPs

6. **Review connection timeouts:**
   - May need to adjust connection timeout settings

---

## Grafana Dashboard Guide

The WD Gateway Proxy uses three Grafana dashboards for comprehensive monitoring:

1. **WD Envoy Egress Proxy** (`grafana-general-clusters.json`) - Main operational dashboard
2. **Envoy Egress Proxy Load - Groundcover** (`envoy-egress-proxy-groundcover-dashboard.json`) - Capacity and load monitoring
3. **Envoy Egress Proxy Network Monitoring** (`grafana-envoy-egress-proxy-network.json`) - Network-level metrics

---

### Dashboard 1: WD Envoy Egress Proxy
**File:** `/obseravbility/grafana/grafana-general-clusters.json`  
**Dashboard Title:** "WD Envoy Egress Proxy"

#### **SNI Configuration**
- **SNI - envoy-egress-proxy:** Service name indicator for egress proxy
- **SNI - tenant-mapping-reader:** Service name indicator for tenant mapping reader

#### **Global Health Overview**
- **Live Servers:** Number of active Envoy servers
- **Avg Uptime:** Average uptime across nodes
- **Success Rate (2xx):** Overall 2xx response rate (should be > 99%)
- **Active Connections:** Current active downstream connections
- **Cluster State:** Overall cluster health (OK/NOT WELL)

#### **HTTP Traffic & Performance**
- **Downstream Traffic (Bytes In/Out):** Network throughput
- **Downstream Request Latency (P50/P75/P95/P99):** Response time percentiles
- **Response Codes (Stacked):** Breakdown by 2xx/3xx/4xx/5xx
- **Active Connections & Requests:** Real-time connection stats
- **Connection Resets:** Connection reset tracking

#### **WASM Analyzer Filter**
- **WASM VM Reload Failures:** Critical indicator (should be 0)
- **WASM VM Reload Backoff:** Warning indicator
- **WASM VM Reload Success:** Successful reloads count
- **WASM VM Reload Attempts:** Total reload attempts

#### **Upstream Clusters (Workday Data Centers)**
- **Upstream Request Rate by Cluster:** RPS per Workday DC cluster
- **Upstream Request Latency (P50/P75/P95/P99):** Performance per cluster
- **Cluster Health Percentage:** Health status (should be 100%)
- **Upstream Errors & Timeouts:** Error tracking

#### **Tenant Mapping Reader Service**
- **Tenant Mapping Reader RPS:** Request rate to service
- **Tenant Mapping Reader P95 Latency:** Performance (should be < 5000ms)
- **Tenant Mapping Reader Errors:** 5xx errors and timeouts

#### **Resource Utilization**
- **CPU Usage Percentage:** Should be < 80%
- **Memory Usage Percentage:** Should be < 85%
- **Envoy Memory Internals:** Heap and allocated memory

---

### Dashboard 2: Envoy Egress Proxy Load - Groundcover
**File:** `/obseravbility/grafana/envoy-egress-proxy-groundcover-dashboard.json`  
**Dashboard Title:** "Envoy Egress Proxy Load - Groundcover"

#### **Resource Monitoring (Groundcover Metrics)**
- **CPU Usage % by Pod (Groundcover):** CPU utilization per pod
- **Memory Usage % by Pod (Groundcover):** Memory utilization per pod

#### **Overview: Envoy Egress Proxy Load Metrics**
- **Total Requests/sec (Downstream):** Total request rate
- **Active Connections (Downstream):** Active connection count
- **P95 Latency (Downstream):** P95 latency monitoring
- **Error Rate (5xx):** 5xx error rate percentage

#### **Traffic by Cluster/Cell**
- **Request Rate by Cluster:** Request rate per Workday DC cluster
- **Latency Percentiles by Cluster:** Latency breakdown per cluster

#### **Per-Pod/Instance Breakdown**
- **Request Rate by Pod:** Request rate per pod
- **Ingress Bandwidth by Pod:** Incoming bandwidth per pod

#### **Top Cells/Clusters Summary Table**
- **Cluster Summary Table:** Summary of cluster metrics

#### **Upstream Traffic (Envoy → Backend Services)**
- **Upstream Request Rate by Cluster:** Upstream RPS per cluster
- **Upstream P95 Latency by Cluster:** Upstream latency per cluster

**Use Cases:**
- Capacity planning and DDoS detection
- Resource utilization monitoring
- Per-cluster and per-pod performance analysis
- Groundcover-specific metrics integration

---

### Dashboard 3: Envoy Egress Proxy Network Monitoring
**File:** `/obseravbility/grafana/grafana-envoy-egress-proxy-network.json`  
**Dashboard Title:** "Envoy Egress Proxy Network Monitoring"

#### **System Health**
- **Live servers:** Number of active Envoy servers
- **Avg uptime per node:** Average uptime across nodes
- **Memory usage:** Total memory consumption
- **Heap Size:** Envoy heap size
- **Unhealthy Clusters:** Count of unhealthy upstream clusters
- **Cluster State:** Overall cluster health (OK/NOT WELL)

#### **Network Traffic**
- **Downstream Traffic (Bytes In/Out):** Network throughput
- **Upstream Network Traffic:** Per-cluster bandwidth usage
- **Cluster Endpoint Level Upstream Network Traffic:** Endpoint-level traffic

#### **Connection Metrics**
- **Total Connections MSec Buckets:** Connection duration distribution
- **Total Failed Connections:** Connection failure rate
- **Total Destroyed Connections:** Abnormal connection terminations
- **Connection Resets:** Connection reset tracking
- **Upstream/Downstream active clients RPS:** Active client request rates
- **Pods Level Upstream/Downstream active clients RPS:** Per-pod active clients

#### **Request Metrics**
- **Downstream Requests:** Downstream request tracking
- **Total requests on response_code_class:** Requests by response code class
- **All HTTP Response & Active Downstream Connections:** Combined HTTP and connection metrics
- **gRPC Status Codes:** gRPC status code distribution

#### **Latency Metrics**
- **Total 50th 75th 95th & 99th Percentile Upstream Latency:** Upstream latency percentiles
- **Cluster Level 50th 75th 95th & 99th Percentile Upstream Latency:** Per-cluster upstream latency
- **50th 75th 95th & 99th Percentile Downstream Latency:** Downstream latency percentiles

#### **Error Tracking**
- **Error Rate (4xx/5xx):** Error rates as percentage

**Use Cases:**
- Deep network-level analysis
- Connection pool monitoring
- Latency percentile analysis
- gRPC and HTTP protocol monitoring
- Network bandwidth utilization

---

## Common Troubleshooting Procedures

### Procedure 1: Pod Restart
```bash
# Graceful restart
kubectl delete pod <pod-name> -n envoy-egress-proxy

# Force delete if stuck
kubectl delete pod <pod-name> -n envoy-egress-proxy --force --grace-period=0
```

### Procedure 2: Check Envoy Admin Interface
```bash
# Port-forward to admin interface
kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000

# Useful endpoints:
# - http://localhost:19000/stats - All statistics
# - http://localhost:19000/clusters - Cluster status
# - http://localhost:19000/config_dump - Full configuration
# - http://localhost:19000/logging - Logging levels
# - http://localhost:19000/envoy/analyzer/health/readiness - WASM filter health
```

### Procedure 3: Collect Diagnostics
```bash
# Get pod details
kubectl describe pod <pod-name> -n envoy-egress-proxy > pod-describe.txt

# Get logs
kubectl logs <pod-name> -n envoy-egress-proxy --tail=1000 > envoy-logs.txt

# Get previous logs if pod restarted
kubectl logs <pod-name> -n envoy-egress-proxy --previous > envoy-logs-previous.txt

# Get events
kubectl get events -n envoy-egress-proxy --sort-by='.lastTimestamp' > events.txt

# Export configuration
kubectl get pod <pod-name> -n envoy-egress-proxy -o yaml > pod-config.yaml
```

### Procedure 4: Scale Deployment
```bash
# Check current scale
kubectl get deployment -n envoy-egress-proxy

# Scale up
kubectl scale deployment <deployment-name> -n envoy-egress-proxy --replicas=<new-count>

# Watch rollout
kubectl rollout status deployment/<deployment-name> -n envoy-egress-proxy
```

### Procedure 5: Investigate DynamoDB Routing Errors

#### For TENANT_NOT_FOUND:
```bash
# 1. Extract tenant ID from logs
kubectl logs <pod-name> -n envoy-egress-proxy | grep "TENANT_NOT_FOUND" -A 5 -B 5

# 2. Check tenant-mapping-reader logs
kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy | grep <tenant-id>

# 3. Verify in DynamoDB
#    - Confirm tenant row in WD Tenant MetaData tables (wd-hs-mapping / tenant metadata)
#    - Search for tenant ID (WD-Tenant header value)
#    - If missing → Contact tenant onboarding team

# 4. If tenant recently added, refresh cache
kubectl rollout restart deployment <deployment-name> -n envoy-egress-proxy
```

#### For DATA_CENTER_NOT_FOUND:
```bash
# 1. Extract data center name from logs
kubectl logs <pod-name> -n envoy-egress-proxy | grep "DATA_CENTER_NOT_FOUND" -A 5 -B 5

# 2. Verify in DynamoDB
#    - Confirm DC row in Data Center MetaData (e.g. hs-service-metadata)
#    - Search for data center name
#    - If missing → Data center needs registration

# 3. Check data center name format
kubectl logs <pod-name> -n envoy-egress-proxy | grep "dc_name"
```

#### For CACHE_LOAD_FAILED:
```bash
# 1. Check tenant-mapping-reader service health
kubectl get pods -l app=tenant-mapping-reader -n envoy-egress-proxy
kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy --tail=100

# 2. Check DynamoDB connectivity from the reader
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-egress-proxy -- \
  curl -s http://localhost:8080/health/dynamodb

# 3. Check DynamoDB in CloudWatch (throttles, latency, errors)

# 4. Verify environment and IAM
kubectl describe pod <tenant-mapping-reader-pod> -n envoy-egress-proxy | grep -A 10 "Environment"

# 5. Verify tables exist for WD Tenant MetaData and Data Center MetaData (see DynamoDB dependency)
```

---

## Quick Reference - Groundcover Queries

### Finding Error Patterns
1. Navigate to Groundcover
2. Filter by:
   - Namespace: `envoy-egress-proxy`
   - Log Level: `ERROR` or `WARN`
3. Time range: Align with alert time
4. Search for keywords:
   - `wasm`
   - `analyzer`
   - `upstream`
   - `timeout`
   - `connection refused`
   - `TENANT_NOT_FOUND`
   - `DATA_CENTER_NOT_FOUND`
   - `CACHE_LOAD_FAILED`
   - `dynamodb`

### Finding DynamoDB-Related Issues
1. Filter by namespace: `envoy-egress-proxy`
2. Search for error codes:
   - `TENANT_NOT_FOUND` - Missing tenant mapping in DynamoDB
   - `DATA_CENTER_NOT_FOUND` - Missing data center registration
   - `CACHE_LOAD_FAILED` - DynamoDB connectivity or service issues
3. Check tenant-mapping-reader service logs:
   - Filter by service: `tenant-mapping-reader`
   - Look for DynamoDB query errors
   - Check for connection or timeout errors

### Tracing Requests
1. Use distributed tracing in Groundcover
2. Filter by:
   - Service: `envoy-egress-proxy`
   - Status code: 5xx or 4xx
3. Analyze trace spans for slow operations
4. Check for DynamoDB query latency in tenant-mapping-reader spans

---

## Advanced Error Patterns & Debugging Guide

### 🔍 Overview

This section provides detailed error patterns, root causes, and solutions based on the system's architecture and common failure modes.

---

### 1. Cache Loading & Initialization Errors

#### Symptoms
- First requests are slow (~300-500ms) or fail entirely
- Subsequent requests work fine (1-2ms)
- Errors during pod startup

#### Root Causes & Timing

**Background Loading Process:**
```
T+0s:   Pod starts (clusters not ready yet)
T+5s:   First tick attempts cache load (may fail - clusters warming)
T+10s:  Second tick retries (clusters usually ready by now)
T+15s:  Both caches should be populated:
        - WD Tenant MetaData cache (WD-Tenant → Data Center Name)
        - Data Center MetaData cache (DC Name → Galahad SNI)
```

**Common Failure Scenarios:**

| Scenario | Symptom | Resolution |
|----------|---------|------------|
| **Background load failed** | First request takes 300-500ms | Wait 10-15s after pod start before traffic |
| **All ticks failed** | Every first request slow | Check Tenant Mapping Reader connectivity to DynamoDB |
| **Cluster not ready** | Early requests timeout | Normal during pod startup, self-corrects |
| **Partial cache load** | Some lookups fail | Check which cache (tenant or DC) failed to load |

#### Log Patterns

```bash
# Successful background loading
kubectl logs <pod-name> -n envoy-egress-proxy | grep "⏰"
# Look for:
# "⏰ Tick #1: Attempting background cache load"
# "✅ Background cache load initiated successfully"
# "✅ Tenant cache populated with X entries"
# "✅ Data Center cache populated with Y entries"
# "⏰ Cache already populated, stopping periodic attempts"

# Failed background loading (triggering lazy load)
kubectl logs <pod-name> -n envoy-egress-proxy | grep "⏸️"
# Look for:
# "⏸️  WD-Tenant 'xxx' not in cache, loading from tenant-mapping-reader..."
# "⏸️  Request paused, waiting for response..."
# "▶️  Resuming paused request with headers set..."
```

#### Performance Impact

| Loading Strategy | First Request | Subsequent Requests |
|-----------------|---------------|---------------------|
| Background load success (95%) | 1-2ms (both cache hits) | 1-2ms (both cache hits) |
| Background load fails, lazy load (4%) | 300-500ms (loads both caches) | 1-2ms (both cache hits) |
| Complete failure (1%) | 503 error | 503 error |

---

### 2. WASM VM & Module Issues

#### Critical Errors

**EnvoyWasmVMReloadFailure**
- **Meaning:** WASM module failed to compile or load
- **Impact:** Traffic processing completely broken
- **Urgency:** CRITICAL - Immediate escalation

**Common Causes:**

```bash
# 1. WASM file missing or corrupted
kubectl exec <pod-name> -n envoy-egress-proxy -- ls -lh /etc/envoy/wasm-analyzer/
# Expected: analyzer.wasm (~150-200KB)

# 2. Init container failed
kubectl describe pod <pod-name> -n envoy-egress-proxy | grep -A 20 "Init Containers"
# Check: copy-wasm container status

# 3. Invalid configuration
kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "wasm.*fail\|compilation\|module"

# 4. Memory limits too low
kubectl get pod <pod-name> -n envoy-egress-proxy -o yaml | grep -A 5 resources
```

#### Resolution Steps

1. **Verify WASM file integrity:**
```bash
# Check file exists and has correct size
kubectl exec <pod-name> -n envoy-egress-proxy -- ls -lh /etc/envoy/wasm-analyzer/analyzer.wasm

# Expected output: -rw-r--r-- 1 root root 150K Dec 24 analyzer.wasm
```

2. **Check init container logs:**
```bash
kubectl logs <pod-name> -n envoy-egress-proxy -c copy-wasm
# Should show successful copy operation
```

3. **Verify Envoy configuration:**
```bash
kubectl exec <pod-name> -n envoy-egress-proxy -- curl http://localhost:19000/config_dump | grep -A 20 "wasm-analyzer"
```

4. **Rollback if needed:**
```bash
# Roll back to last known good version
kubectl set image deployment/<deployment-name> \
  copy-wasm=<registry>/proxy/ingress-analyzer-wasm:v0.x.x \
  -n envoy-egress-proxy
```

---

### 3. Request Latency Analysis

#### Expected Latency Breakdown

**Cache Hit Request (Normal: 1-2ms):**
```
Total: ~1-2ms
├─ Hostcalls (get/set headers): 400-750μs (50-70%)
├─ Cache Lookup 1 (WD-Tenant → DC Name): 3-8μs (<1%)
├─ Cache Lookup 2 (DC Name → Galahad SNI): 3-8μs (<1%)
├─ Template rendering: 200-500μs (15-25%)
└─ String operations: 100-200μs (10-15%)
```

**Cache Miss Request (First request: 100-500ms):**
```
Total: ~100-500ms
├─ Request pause: <1ms
├─ Tenant Mapping Reader call: 100-500ms (99%)
│  ├─ DynamoDB query for WD Tenant MetaData
│  └─ DynamoDB query for Data Center MetaData
├─ Cache population (both caches): 1-5ms
└─ Request resume + processing: 1-2ms
```

#### Warning Thresholds

| Metric | Warning | Critical | Investigation |
|--------|---------|----------|---------------|
| **P50 Latency** | >100ms | >500ms | Check cache hit rate |
| **P95 Latency** | >500ms | >1000ms | Check cache loading, upstream latency |
| **P99 Latency** | >2000ms | >5000ms | CRITICAL - Check WASM VM, cache corruption |

#### Latency Troubleshooting Decision Tree

```
High P99 Latency Detected (>2s)
│
├─ Check cache population
│  └─ kubectl logs <pod> | grep "populated with.*entries"
│     ├─ Both caches empty → Pod just started (wait 15s) OR background load failed
│     ├─ Only one cache populated → Partial load failure, check Tenant Mapping Reader
│     └─ Both caches populated → Continue investigating
│
├─ Check analyzer readiness
│  └─ kubectl port-forward <pod> 19000:19000
│     └─ curl http://localhost:19000/envoy/analyzer/health/readiness
│        ├─ Not ready → Cache not loaded, restart pod
│        └─ Ready → Continue investigating
│
├─ Check for cache misses
│  └─ kubectl logs <pod> | grep -E "ANALYZER MISS|TENANT_NOT_FOUND|DATA_CENTER_NOT_FOUND"
│     ├─ Many misses → Cache eviction issue OR new tenants/data centers
│     └─ No misses → Upstream latency issue (Venice/Galahad)
│
└─ Check WASM VM status in Grafana
   └─ "WD Envoy Egress Proxy" dashboard → "WASM Analyzer Filter" section
      ├─ VM reload failures > 0 → WASM module issue
      └─ VM reload backoff > 0 → WASM unstable
```

#### What Changed in v0.4.0+ (Performance Optimization)

**Before (v0.3.0 and earlier):**
```
RwLock overhead: 50-150μs per cache access
Clone overhead: 50-100ns + heap fragmentation
Total cache overhead: 200-750μs per request
```

**After (v0.4.0+):**
```
RefCell overhead: 3-8μs per cache access (15-30× faster)
Rc overhead: 2-3ns (zero allocations, no fragmentation)
Total cache overhead: 12-55μs per request (93-97% reduction)
```

**Key Achievement:** Eliminated 16,000-20,000 heap operations/second

---

### 4. Memory & Resource Issues

#### Memory Pressure Indicators

**EnvoyMemoryNearLimit (>95%):**

```bash
# 1. Check current memory usage
kubectl top pod -n envoy-egress-proxy

# 2. Review memory growth in Grafana
# Navigate to "Memory Usage Percentage" panel

# 3. Check for memory leak indicators
kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "memory\|allocation\|oom"

# 4. Review WASM cache size
kubectl logs <pod-name> -n envoy-egress-proxy | grep "populated with.*entries"
```

**Heap Fragmentation (Pre-v0.4.0 Only):**
- **Cause:** Variable-sized String cloning on every cache lookup
- **Symptom:** 16,000-20,000 heap operations/sec
- **Impact:** Allocator overhead, cache misses, wasted memory
- **Resolution:** Upgrade to v0.4.0+ (uses `Rc<T>` for zero-copy)

**Modern Heap Behavior (v0.4.0+):**
```
Cache entry allocated ONCE (during cache population)
Request lookups: Rc::clone() (2-3ns, no heap allocation)
Zero fragmentation: All requests access same memory location
```

#### Memory Investigation

```bash
# Check memory internals in Envoy admin
kubectl port-forward <pod-name> -n envoy-egress-proxy 19000:19000
curl http://localhost:19000/stats | grep -E "heap|allocated|memory"

# Expected metrics:
# - envoy.server.memory.allocated (should be stable)
# - envoy.server.memory.heap_size (should not grow continuously)
# - envoy.server.memory.physical_size (OS allocated)
```

---

### 5. Header & Validation Errors

#### Error Code Reference

| Error Code | HTTP Status | Cause | User Impact |
|------------|-------------|-------|-------------|
| `MISSING_HEADER` | 400 | Required header missing | Request rejected immediately |
| `TENANT_NOT_FOUND` | 404 | Tenant not in cache/DynamoDB | Routing fails |
| `DATA_CENTER_NOT_FOUND` | 500 | Data Center not in cache/DynamoDB | Routing fails |
| `CACHE_LOAD_FAILED` | 503 | Cannot load from Tenant Mapping Reader | New tenants fail, cached OK |

#### Header Requirements

**Required Headers (case-sensitive):**
```
WD-Tenant: <workday-tenant-id>       # ✅ CORRECT (e.g., "acme_prod")

# Common mistakes:
wd-tenant: <tenant>     # ❌ WRONG (lowercase)
WD_TENANT: <tenant>     # ❌ WRONG (underscore)
Wd-Tenant: <tenant>     # ❌ WRONG (mixed case)
```

**Note:** The WD Gateway Proxy only requires the `WD-Tenant` header. Unlike the ingress proxy, it does not require `hs-servicename` as it routes to Workday services, not HiredScore services.

#### Validation Error Investigation

```bash
# 1. Check for missing headers
kubectl logs <pod-name> -n envoy-egress-proxy | grep "MISSING_HEADER"

# 2. Extract problematic requests
kubectl logs <pod-name> -n envoy-egress-proxy | grep "MISSING_HEADER" -B 5 -A 5

# 3. Verify header names in requests
kubectl logs <pod-name> -n envoy-egress-proxy | grep -i "header.*WD-Tenant"
```

#### Common Patterns

**Pattern 1: Intermittent MISSING_HEADER**
- **Cause:** Some clients sending headers, others not
- **Investigation:** Group by source IP or user agent
```bash
kubectl logs <pod> | grep "MISSING_HEADER" | grep -o "source_ip:[^,]*" | sort | uniq -c
```

**Pattern 2: All requests missing headers**
- **Cause:** Load balancer stripping headers OR misconfigured client
- **Investigation:** Test directly vs through load balancer

**Pattern 3: TENANT_NOT_FOUND**
- **Cause:** Workday tenant not registered in DynamoDB
- **Investigation:** Verify tenant exists in WD Tenant MetaData DynamoDB data
```bash
kubectl logs <pod> | grep "TENANT_NOT_FOUND" | grep -o "WD-Tenant:[^,]*" | sort | uniq -c
```

---

### 6. External Service Errors (Tenant Mapping Reader)

#### TenantMappingReaderUnavailable Alert

**Impact:**
- New tenant requests fail with `CACHE_LOAD_FAILED`
- Existing cached tenants continue to work (no impact)
- Background cache loading fails during pod startup

**Investigation Steps:**

```bash
# 1. Check service health
kubectl get svc tenant-mapping-reader-service -n envoy-egress-proxy
kubectl get endpoints tenant-mapping-reader-service -n envoy-egress-proxy

# 2. Check service logs
kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy --tail=200

# 3. Look for specific error patterns
kubectl logs -l app=tenant-mapping-reader | grep -E "error|timeout|dynamodb|connection"

# 4. Check DynamoDB connectivity
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-egress-proxy -- \
  curl -s http://localhost:8080/health/dynamodb

# 5. Check IAM permissions
kubectl describe pod <tenant-mapping-reader-pod> | grep "Service Account"
```

#### Error Pattern Analysis

**Error: CACHE_LOAD_FAILED (503)**

**Possible Causes:**
1. **Tenant Mapping Reader service down**
```bash
kubectl get pods -l app=tenant-mapping-reader -n envoy-egress-proxy
# Check for CrashLoopBackOff, ImagePullBackOff
```

2. **DynamoDB connectivity or throttling**
```bash
# CloudWatch: table throttles, latency, errors
# kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy --tail=200
```

3. **IAM or region/table misconfiguration**
```bash
kubectl logs -l app=tenant-mapping-reader -n envoy-egress-proxy | grep -i "dynamodb\|connection\|error"
```

4. **Network connectivity**
```bash
# Test from Envoy pod
kubectl exec <envoy-pod> -n envoy-egress-proxy -- \
  curl -v http://tenant-mapping-reader-service:8080/health
```

#### Mitigation

**Short-term:**
- Existing cached tenants unaffected (continue serving)
- New tenants will fail until service recovered
- Consider restarting pods to refresh cache if data recently added

**Long-term:**
- Implement cache TTL with automatic refresh
- Add circuit breaker to Tenant Mapping Reader calls
- Scale Tenant Mapping Reader horizontally

---

### 7. WASM Hostcall Boundary Overhead (Technical Deep Dive)

#### What is a Hostcall?

A **hostcall** is the expensive process of transitioning from WASM VM to Envoy's native C++ code and back.

**Cost Breakdown per Hostcall (~100-150μs):**
```
Total: ~100-150 microseconds per hostcall

├─ Context switch (WASM → Host): 30-50μs
│  └─ Save WASM stack frame
│  └─ Flush CPU cache (memory barrier)
│  └─ Enter Envoy native code
│
├─ WASM address translation: 10-20μs
│  └─ Convert WASM pointer → Host memory reference
│  └─ WASM_base_address + offset = actual_host_pointer
│
├─ Envoy logic execution: 30-80μs
│  └─ Hash table lookup in HTTP headers
│  └─ String comparison
│  └─ Data retrieval
│
├─ Memory copy (Host → WASM): 10-30μs
│  └─ Allocate WASM heap space for result
│  └─ Copy string bytes to WASM linear memory
│
└─ Context switch (Host → WASM): 30-50μs
   └─ Restore WASM execution context
   └─ Resume WASM code
```

#### Why It's Expensive

1. **Memory Isolation:** WASM runs in sandboxed 4GB linear memory, completely isolated from Envoy's host memory
2. **Address Translation:** Every WASM pointer must be translated to host address space
3. **Cache Coherency:** CPU cache flushes on every boundary crossing (memory barriers)
4. **Type Conversion:** Rust types → C FFI types → C++ types (validation overhead)

#### Per-Request Hostcall Count

**Typical Request (WD Gateway Proxy - Egress):**
```
1. get_http_request_header("WD-Tenant")        ~100-150μs
2. set_http_request_header(":authority", ...)  ~100-150μs  (Galahad SNI)
3. set_http_request_header("proxy-cluster-id") ~100-150μs  (Data Center Name)

Total: 3 hostcalls × 125μs = ~375μs = 0.375ms
This is 20-30% of total request processing time!
```

**Note:** The egress proxy uses fewer hostcalls than the ingress proxy because it only needs to:
- Extract `WD-Tenant` header
- Set `:authority` header (for Galahad SNI routing)
- Set `proxy-cluster-id` header (for static cluster selection)

#### Optimization Strategies (Future)

**Current (v0.4.0+):**
- Cache optimized with RefCell + Rc (minimal overhead)
- Still 7 hostcalls per request (cannot eliminate)

**Possible Future Optimizations:**
1. **Batch header operations:** Single dynamic metadata call instead of 5-6 set_header calls
2. **Pre-render templates:** At cache load time instead of per-request
3. **Native C++ filter:** Eliminate WASM boundary entirely (10-20× faster, loses safety)

---

### 8. Test & Build Environment Issues

#### Error: "unresolved import 'analyzer'" during testing

**Cause:** Cargo.toml has `crate-type = ["cdylib"]` only (required for WASM), but Rust tests need `rlib`

**Solution:**
```bash
# Use the test script (handles this automatically)
cd filters/wasm-modules/analyzer
./test.sh

# Manual fix (NOT recommended):
sed -i.bak 's/crate-type = \["cdylib"\]/crate-type = ["cdylib", "rlib"]/' Cargo.toml
cargo test
git checkout Cargo.toml  # IMPORTANT: restore!
```

#### Error: Docker build fails after running tests

**Cause:** Forgot to restore Cargo.toml (left `rlib` in crate-type)

**Symptoms:**
```
ERROR: failed to solve: dockerfile parse error on line X
# or
ERROR: dummy dependency caching step includes rlib
```

**Solution:**
```bash
git checkout filters/wasm-modules/analyzer/Cargo.toml
# Verify:
grep crate-type filters/wasm-modules/analyzer/Cargo.toml
# Should show: crate-type = ["cdylib"]
```

---

### 9. Metrics & Observability Gaps

#### Currently Available Metrics

**Standard Envoy Metrics (✅ Available Now):**
- `envoy_http_downstream_rq_total` - Total requests
- `envoy_http_downstream_rq_xx` - Requests by status code (2xx, 3xx, 4xx, 5xx)
- `envoy_cluster_membership_healthy` - Healthy upstream hosts
- `envoy_cluster_upstream_rq_timeout` - Upstream timeouts

**WASM VM Infrastructure Metrics (✅ Available Now):**
- `envoy_wasm_wasm_analyzer_vm_reload` - VM reload attempts
- `envoy_wasm_wasm_analyzer_vm_reload_failure` - VM reload failures
- `envoy_wasm_wasm_analyzer_vm_reload_success` - VM reload successes

#### Missing Custom Metrics (⚠️ Needs Implementation)

**These require Rust code implementation in WASM filter:**
- `envoy_wasm_analyzer_tenant_hits_total` - Cache hit counter
- `envoy_wasm_analyzer_tenant_misses_total` - Cache miss counter
- `envoy_wasm_analyzer_cache_size` - Current cache size
- `envoy_wasm_analyzer_request_duration_ms` - Processing latency histogram

**Why They're Missing:**
- Metrics require explicit implementation using proxy-wasm APIs:
```rust
// Example implementation needed:
let counter_id = self.define_metric(MetricType::Counter, "tenant_hits")?;
self.increment_metric(counter_id, 1)?;
```

**Workaround:**
- Use structured logging and parse from Groundcover
- Monitor standard Envoy metrics as proxies:
  - High 4xx rate → likely TENANT_NOT_FOUND
  - High P99 latency → likely cache misses

---

### 10. Configuration Issues

#### Invalid WASM Filter Configuration

**Valid Configuration:**
```json
{
  "enabled": true,
  "fetch_on_start": true,
  "cache_metrics_prefix": "analyzer.cache",
  "tenant_mapping_service_url": "tenant-mapping-reader.tenant-mapping-reader.svc.cluster.local"
}
```

**WASM Filter Location:** `/filters/wasm-modules/analyzer/`

**Common Mistakes:**

| Issue | Symptom | Fix |
|-------|---------|-----|
| Missing comma in JSON | WASM VM fails to load | Validate JSON syntax |
| Wrong service URL | Cache never loads | Use Kubernetes service DNS or Lambda Function URL |
| `fetch_on_start: false` | First requests always slow | Set to `true` for background loading |
| Invalid metrics prefix | Metrics not exposed | Use alphanumeric + dots only |
| Wrong WASM file path | WASM VM fails to load | Verify `/etc/envoy/wasm-analyzer/analyzer.wasm` exists |

#### Validation

```bash
# Check current configuration
kubectl get configmap envoy-config -n envoy-egress-proxy -o yaml | grep -A 20 "wasm-analyzer"

# Validate JSON syntax
kubectl get configmap envoy-config -n envoy-egress-proxy -o yaml | \
  yq '.data."envoy.yaml"' | \
  grep -A 10 "wasm-analyzer" | \
  jq .  # Will fail if invalid JSON

# Verify WASM file exists
kubectl exec <pod-name> -n envoy-egress-proxy -- ls -lh /etc/envoy/wasm-analyzer/analyzer.wasm
```

---

### 🚨 Top 5 Most Common Issues - Quick Reference

| # | Error | Quick Check | Quick Fix | Priority |
|---|-------|-------------|-----------|----------|
| 1 | **Slow first request (300-500ms)** | `kubectl logs <pod> \| grep "⏰ Tick"` | Wait 15s after pod start | ⚠️ Medium |
| 2 | **TENANT_NOT_FOUND** | Check DynamoDB **WD Tenant MetaData** tables | Add tenant or verify WD-Tenant header | 🔥 High |
| 3 | **High P99 latency (>2s)** | `kubectl logs <pod> \| grep "cache_size"` | Restart pod to refresh cache | 🔥 High |
| 4 | **EnvoyMemoryNearLimit** | Check Grafana "Memory Usage Percentage" (WD Envoy Egress Proxy) or "Memory Usage % by Pod" (Groundcover) | Scale deployment or increase limits | 🚨 Critical |
| 5 | **CACHE_LOAD_FAILED** | `kubectl get svc tenant-mapping-reader` | Check service health + DynamoDB access | 🔥 High |

---

### 📊 Performance Baselines & Thresholds

**Normal Operation (Healthy System):**
```
P50 Latency: 1-5ms
P95 Latency: 50-100ms
P99 Latency: 100-500ms
Error Rate: <0.1%
Cache Hit Rate: >99% (after warmup)
Memory Usage: 50-70%
CPU Usage: 30-50%
```

**Degraded Operation (Investigate):**
```
P50 Latency: 5-50ms
P95 Latency: 100-500ms
P99 Latency: 500-2000ms
Error Rate: 0.1-1%
Cache Hit Rate: 90-99%
Memory Usage: 70-85%
CPU Usage: 50-80%
```

**Critical (Immediate Action Required):**
```
P50 Latency: >50ms
P95 Latency: >500ms
P99 Latency: >2000ms
Error Rate: >1%
Cache Hit Rate: <90%
Memory Usage: >85%
CPU Usage: >80%
```

---

## Environment-Specific Information

### Production Data Plane
- **Critical SLA:** 99.9% uptime
- **Maximum Tolerable Downtime:** 5 minutes
- **Auto-scaling:** Enabled
- **Alert Escalation:** Immediate for critical alerts

### Preprod Data Plane
- **Purpose:** Pre-production testing
- **Alert Escalation:** Standard hours only
- **Downtime Tolerance:** Higher than production

### Dev Data Plane
- **Purpose:** Development and testing
- **Alert Escalation:** Best effort
- **Maintenance Windows:** Flexible

---

## Escalation Path

### Level 1 - On-call DevOps (You)
- **Response Time:** Immediate for critical, 30 min for warnings
- **Responsibilities:**
  - Initial investigation
  - Pod restarts
  - Scaling operations
  - Basic troubleshooting

### Level 2 - Platform Engineering Team
- **When to Escalate:**
  - Issue not resolved in 15 minutes
  - Infrastructure-level problems
  - Configuration issues
  - WASM module failures
  - Requires deployment or rollback

### Level 3 - Service Development Team
- **When to Escalate:**
  - Code-level issues
  - WASM filter bugs
  - Architecture changes needed
  - Performance optimization required

### Level 4 - Infrastructure / Network Team
- **When to Escalate:**
  - AWS infrastructure issues
  - Network connectivity problems
  - VPC / Security group issues
  - Backend service unavailability

---

## Contact Information

### Primary Contacts
- **Cloud Platform Engineering Team:** [Slack: #devopsim ]
- **DevOps On-Call:** @oncall_ops 
- **Service Development Team:** [Slack: @yossi.cohn, @leonid.podolinskiy ]

### Useful Links
- **Grafana Dashboards:** 
  - [WD Envoy Egress Proxy](https://grafana.cplane.omcomcom.com/d/wd-envoy-egress-proxy/wd-envoy-egress-proxy?orgId=1&from=now-15m&to=now&timezone=browser&var-datasource=deiywp0a7kglcrr&var-namespace=envoy-egress-proxy&var-pod=$__all&var-cluster=$__all&refresh=30s) - Main operational dashboard (`grafana-general-clusters.json`)
  - [Envoy Egress Proxy Load - Groundcover](https://grafana.cplane.omcomcom.com/d/envoy-egress-proxy-load-groundcover/envoy-egress-proxy-load-groundcover?orgId=1&from=now-15m&to=now&timezone=browser&refresh=30s) - Capacity monitoring (`envoy-egress-proxy-groundcover-dashboard.json`)
  - [Envoy Egress Proxy Network Monitoring](https://grafana.cplane.omcomcom.com/d/envoy-egress-proxy-network/envoy-egress-proxy-network-monitoring?orgId=1&from=now-6h&to=now&timezone=browser&var-cluster=one-service-0002&var-hosts=$__all&var-datasource=deiywp0a7kglcr3&refresh=5s) - Network-level metrics (`grafana-envoy-egress-proxy-network.json`)
- **Groundcover:** 
  - [production-shared-network-us-east-1](https://app.groundcover.com/traces?backendId=prod-us-east-1&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&duration=Last+5+minutes&src_cluster=production-shared-network-us-east-1&filters=%255B%2522namespace%253Aenvoy-egress-proxy%2522%255D)
  - [production-shared-network-eu-central-1](https://app.groundcover.com/traces?backendId=prod-eu-central-1&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&duration=Last+5+minutes&filters=%255B%2522namespace%253Aenvoy-egress-proxy%2522%255D&src_cluster=production-shared-network-eu-central-1)

- **Service Documentation:** 
  - [Main README](https://github.com/HiredScore/wd-gateway-proxy/blob/master/.github/README.md)
  - [WASM Filter Architecture](https://github.com/HiredScore/wd-gateway-proxy/blob/master/filters/wasm-modules/PROXY_WASM_ARCHITECTURE.md)
  - [Cache Model](https://github.com/HiredScore/wd-gateway-proxy/blob/master/.github/README_CACHE_MODEL.md)
  - [Prometheus Alerts](https://github.com/HiredScore/wd-gateway-proxy/blob/master/obseravbility/monitoring/PROMETHEUS_ALERTS.md)

---

## Additional Resources

- **Envoy Proxy Documentation:** https://www.envoyproxy.io/docs
- **WASM Filter Source Code:** `/filters/wasm-modules/analyzer/`
- **Prometheus Rules:** `/obseravbility/monitoring/prometheus-rules.yaml`
- **Grafana Dashboards:** `/obseravbility/grafana/`

- **Envoy Proxy Documentation:** https://www.envoyproxy.io/docs


