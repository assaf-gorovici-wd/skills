# WD Reverse Proxy - DevOps Handoff Guide

## Table of Contents

1. [Service Overview](#service-overview)
2. [Architecture & Traffic Flow](#architecture--traffic-flow)
   - [Upstream path: Workday data center, Galahad, CPS, Venice](#upstream-path-workday-data-center-galahad-cps-venice)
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
   - [Dashboard: WD Egress - Ingress Proxy](#dashboard-wd-egress---ingress-proxy)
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

**Service Name:** WD Reverse Proxy (Envoy Ingress Proxy)  
**Namespace:** `envoy-ingress-proxy`  
**Deployment Locations:** All Cells (AWS VPCs) in Shared-Network  
**Environments:**
- Production Data Plane
- Preprod Data Plane
- Dev Data Plane

**Observability Platform:** Groundcover

---

## Architecture & Traffic Flow

### Upstream path: Workday data center, Galahad, CPS, Venice

Traffic to **this** service is **ingress**: HTTP originates at the **Workday data center** and is destined for HiredScore. Before the request hits **wd-reverse-proxy** (Envoy Ingress), Workday’s edge resolves where to send it.

1. The request reaches **Workday Galahad** from the Workday data center.
2. **Galahad** reads the **`X-Tenant`** header to identify the **Workday tenant**.
3. Using the **WD environment** from **Galahad’s own configuration**, Galahad queries **CPS** in the **`HIREDSCORE-INGRESS`** namespace.
4. CPS returns the **proxy SNI** for this ingress Envoy: the TLS hostname for **wd-reverse-proxy** over **Venice** (the HiredScore ingress front door).
5. Galahad **forwards** the request to that SNI; it then arrives at this proxy with **`X-Tenant`** and **`hs-servicename`** for WASM routing and cell/ALB selection. **Tenant Mapping Reader** is the service that **reads** tenant and service **mappings from DynamoDB**; the WASM filter invokes it to populate caches and on cache miss, as shown below.

The **complementary egress** path (HiredScore → Workday), which uses **`WD-Tenant`** and **wd-gateway-proxy**, is documented in **[wd-gateway-proxy](https://github.com/HiredScore/wd-gateway-proxy)** (`DEVOPS_HANDOFF.md`).

### Sequence Diagram

The following diagram illustrates the request flow through the WD Reverse Proxy service:

```mermaid
sequenceDiagram
    participant WDC as WD Data Center
    participant Galahad as Galahad
    participant CPS as CPS<br/>(HIREDSCORE-INGRESS)
    participant Venice as Venice
    participant Envoy as Envoy Ingress Proxy<br/>(envoy-ingress-proxy)
    participant WASM as WASM Analyzer Filter<br/>(Tenant Analysis)
    participant TMR as Tenant Mapping Reader<br/>(Service)
    participant DDB as DynamoDB<br/>(WDToHSMapping,<br/>HSTenantMetadata,<br/>HSServiceMetadata)
    participant Router as Cell/ALB Router<br/>(Decision Logic)
    participant ALB as Target ALB<br/>(AWS Load Balancer)
    participant Service as Backend Service<br/>(Target Cell)

    Note over WDC,Venice: Upstream path (before Envoy ingress)

    WDC->>Galahad: HTTP/HTTPS (X-Tenant, hs-servicename)
    activate Galahad
    Note over Galahad: Resolve tenant from X-Tenant<br/>WD environment from Galahad config
    Galahad->>CPS: Query ingress proxy config
    activate CPS
    CPS-->>Galahad: Proxy SNI for wd-reverse-proxy
    deactivate CPS
    Galahad->>Venice: Forward to ingress SNI (TLS)
    deactivate Galahad
    Venice->>Envoy: Request arrives at wd-reverse-proxy
    deactivate Venice

    Note over Envoy,Service: Inside Envoy ingress

    activate Envoy
    Envoy->>WASM: 1. Process Request<br/>(Extract tenant info)
    activate WASM
    
    alt Tenant in Cache
        WASM->>WASM: 2a. Cache Hit<br/>(1-2ms)
        Note over WASM: Tenant mapping found<br/>in local cache
    else Tenant NOT in Cache
        WASM->>TMR: 2b. Cache Miss - Fetch Mapping<br/>(100-500ms)
        activate TMR
        TMR->>DDB: Query WDToHSMapping<br/>(Get HS Tenant ID)
        activate DDB
        DDB-->>TMR: HS Tenant ID
        deactivate DDB
        
        TMR->>DDB: Query HSTenantMetadata<br/>(Get Cell/Cluster info)
        activate DDB
        DDB-->>TMR: Cell & Cluster Data
        deactivate DDB
        
        TMR->>DDB: Query HSServiceMetadata<br/>(Get Service routing)
        activate DDB
        DDB-->>TMR: Service Routing Rules
        deactivate DDB
        
        TMR-->>WASM: Tenant Mapping Data<br/>(or error: TENANT_NOT_FOUND,<br/>SERVICE_NOT_FOUND,<br/>CACHE_LOAD_FAILED)
        deactivate TMR
        WASM->>WASM: Store in Cache
    end
    
    WASM->>Router: 3. Tenant Mapping Result<br/>(Cell + ALB info)
    deactivate WASM
    
    Router->>Router: 4. Determine Target<br/>- Cell Selection<br/>- ALB Selection<br/>- Route Configuration
    
    Router->>ALB: 5. Forward Request<br/>(to target ALB in cell)
    activate ALB
    
    ALB->>Service: 6. Route to Backend<br/>(within selected cell)
    activate Service
    
    Service->>Service: 7. Process Request
    
    Service-->>ALB: 8. Response
    deactivate Service
    
    ALB-->>Envoy: 9. Response
    deactivate ALB
    
    Envoy-->>Venice: 10. Response
    Venice-->>Galahad: 11. Response
    Galahad-->>WDC: 12. HTTP Response<br/>(back to WD data center)

    deactivate Envoy

    Note over WDC,Service: Total Latency (inside Envoy):<br/>Cache Hit: 1-2ms + upstream latency<br/>Cache Miss: 100-500ms + upstream latency
    Note over DDB: DynamoDB Tables:<br/>- WDToHSMapping<br/>- HSTenantMetadata<br/>- HSServiceMetadata
```

### Traffic Flow Description

#### **1. Request Ingress (WD Data Center → Envoy)**
- Requests originate at the **Workday data center**, pass through **Galahad**, and reach this Envoy after Galahad resolves the **proxy SNI** from **CPS** (`HIREDSCORE-INGRESS` namespace) and forwards over **Venice** (see [Upstream path](#upstream-path-workday-data-center-galahad-cps-venice)).
- The Envoy Ingress Proxy receives requests with:
  - `X-Tenant`: Tenant identifier
  - `hs-servicename`: Target service name
- Traffic uses the shared network infrastructure into the HiredScore cells

#### **2. WASM Filter Processing**
- **WASM Analyzer Filter** intercepts every request
- Extracts tenant information from headers
- Performs tenant-to-cell mapping lookup

#### **3. Tenant Mapping Resolution**
Two scenarios:
- **Cache Hit (Fast Path):** 
  - Tenant mapping found in local cache
  - Latency: 1-2ms
  - Most common case after warmup


#### **4. Cell & ALB Decision**
- WASM filter provides tenant mapping to routing logic
- Router determines:
  - Target AWS VPC Cell (e.g., `cell-0001`, `cell-0002`)
  - Target ALB within the cell
  - Appropriate upstream cluster configuration

#### **5. Request Forwarding**
- Envoy forwards request to selected ALB
- Uses upstream cluster configuration (e.g., `one-service-0002`)
- Maintains connection pooling and load balancing

#### **6. ALB → Backend Service**
- ALB receives request in target cell
- Routes to healthy backend service instances
- Applies ALB-level health checks and load balancing

#### **7. Response Path**
- Backend service processes request
- Response flows back through ALB → Envoy → Client
- Envoy applies response transformations if configured

#### **Key Components:**

| Component | Purpose | Critical For |
|-----------|---------|--------------|
| **Envoy Ingress Proxy** | Entry point, request routing | All traffic |
| **WASM Analyzer Filter** | Tenant analysis, cell routing | Multi-tenancy |
| **Tenant Mapping Reader** | Tenant-to-cell mapping data | Cache population |
| **DynamoDB (3 tables)** | Authoritative source for tenant/service mappings | Routing decisions |
| **Router Logic** | Cell and ALB selection | Traffic distribution |
| **Target ALB** | Per-cell load balancing | Backend distribution |
| **Backend Service** | Application logic | Business functionality |

#### **Failure Scenarios:**

1. **Envoy Proxy Down** → Complete outage for affected pod
2. **WASM Filter Failure** → Unable to determine tenant routing → 503 errors
3. **Tenant Mapping Reader Unavailable** → New tenants fail, cached tenants OK → `CACHE_LOAD_FAILED`
4. **DynamoDB Issues** → Cannot load tenant mappings → `CACHE_LOAD_FAILED`
5. **Missing Tenant Data** → Tenant not found in DynamoDB → `TENANT_NOT_FOUND`
6. **Missing Service Data** → Service not registered in DynamoDB → `SERVICE_NOT_FOUND`
7. **No Healthy ALB/Cluster** → Traffic to specific cell fails
8. **Backend Service Down** → ALB health checks fail, traffic rerouted

---

### DynamoDB Dependency

The WD Reverse Proxy relies on **AWS DynamoDB** as the authoritative source for routing decisions. The Tenant Mapping Reader service queries DynamoDB tables to determine which Cell and ALB should handle traffic for specific tenant/service combinations.

#### **DynamoDB Tables**

| Table Name | Purpose | Impact if Missing/Incorrect |
|------------|---------|---------------------------|
| **WDToHSMapping** | Maps Workday tenant identifiers to HiredScore tenant metadata | `TENANT_NOT_FOUND` errors |
| **HSTenantMetadata** | Contains HiredScore tenant configuration including cell/cluster assignments | Routing failures, incorrect cell selection |
| **HSServiceMetadata** | Defines service-specific routing rules and configurations | `SERVICE_NOT_FOUND` errors |

#### **Data Flow:**

```
Request Headers (X-Tenant, hs-servicename)
         ↓
  WASM Analyzer Filter
         ↓
Tenant Mapping Reader Service
         ↓
    DynamoDB Query
         ↓
1. WDToHSMapping → Get HS Tenant ID
2. HSTenantMetadata → Get Cell/Cluster info
3. HSServiceMetadata → Get Service routing rules
         ↓
    Return Mapping Data
         ↓
    Cache in WASM Filter
         ↓
  Route to Target ALB/Cell
```

#### **Common Error Scenarios**

| Error Code | Cause | Resolution |
|------------|-------|------------|
| `TENANT_NOT_FOUND` | No entry in **WDToHSMapping** for the provided `X-Tenant` header | Verify tenant exists in DynamoDB<br/>Check tenant onboarding process<br/>Validate header value |
| `SERVICE_NOT_FOUND` | No entry in **HSServiceMetadata** for the provided `hs-servicename` header | Verify service is registered in DynamoDB<br/>Check service name spelling<br/>Confirm service deployment |
| `CACHE_LOAD_FAILED` | Tenant Mapping Reader cannot access DynamoDB<br/>OR<br/>DynamoDB query failed/timed out | Check DynamoDB service health<br/>Verify IAM permissions<br/>Check network connectivity<br/>Review Tenant Mapping Reader logs |

#### **Troubleshooting DynamoDB-Related Issues**

**1. TENANT_NOT_FOUND Errors:**
```bash
# Check logs for the specific tenant
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "TENANT_NOT_FOUND" | grep -o "X-Tenant:[^,]*"

# Verify tenant exists in DynamoDB
# Access AWS Console → DynamoDB → WDToHSMapping table
# Search for the X-Tenant value
```

**Steps:**
1. Extract the tenant ID from the error logs
2. Verify tenant exists in `WDToHSMapping` DynamoDB table
3. If missing → Contact tenant onboarding team
4. If exists → Check data format and structure
5. Check if tenant was recently added (may need cache refresh)

**2. SERVICE_NOT_FOUND Errors:**
```bash
# Check logs for the specific service
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "SERVICE_NOT_FOUND" | grep -o "hs-servicename:[^,]*"

# Verify service exists in DynamoDB
# Access AWS Console → DynamoDB → HSServiceMetadata table
# Search for the service name
```

**Steps:**
1. Extract the service name from the error logs
2. Verify service exists in `HSServiceMetadata` DynamoDB table
3. If missing → Service needs to be registered
4. If exists → Check that it's mapped to the correct cell/cluster
5. Verify service name spelling in request headers

**3. CACHE_LOAD_FAILED Errors:**
```bash
# Check Tenant Mapping Reader service logs
kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy | grep -i "dynamodb\|cache"

# Check for DynamoDB connectivity issues
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-ingress-proxy -- curl https://dynamodb.us-east-1.amazonaws.com
```

**Steps:**
1. Check DynamoDB service health in AWS Console
2. Verify IAM role has correct permissions:
   - `dynamodb:GetItem`
   - `dynamodb:Query`
   - `dynamodb:Scan`
3. Check for DynamoDB throttling in CloudWatch
4. Verify network connectivity to DynamoDB endpoints
5. Check Tenant Mapping Reader service logs for specific errors
6. Review CloudWatch logs for DynamoDB API errors

**4. DynamoDB Performance Issues:**

**Symptoms:**
- High latency on cache miss scenarios (> 1 second)
- Frequent `CACHE_LOAD_FAILED` errors
- Tenant Mapping Reader timeouts

**Investigation:**
```bash
# Check CloudWatch for DynamoDB metrics:
# - Read Capacity Units
# - Throttled Requests
# - System Errors
# - User Errors
```

**Actions:**
1. Review DynamoDB provisioned capacity
2. Check for hot partition issues
3. Consider increasing read capacity units
4. Review query patterns (full table scans vs. indexed queries)
5. Check if on-demand capacity mode is more appropriate

#### **DynamoDB Table Access**

**AWS Console Access:**
- Region: `us-east-1` (Primary) / `eu-central-1` (EU)
- Service: DynamoDB
- Tables:
  - `WDToHSMapping`
  - `HSTenantMetadata`
  - `HSServiceMetadata`

  ```

#### **Monitoring DynamoDB Health**

**Key Metrics to Watch:**
1. **Read Capacity Units Consumed** - Should be < 80% of provisioned
2. **Throttled Read Requests** - Should be 0
3. **Successful Request Latency** - P95 should be < 10ms
4. **System Errors** - Should be 0

**Alert Thresholds:**
- Throttled requests > 0 for 5 minutes → Increase capacity
- Read latency P95 > 50ms → Investigate query patterns
- System errors > 1% → Check AWS service health

#### **Cache Behavior**

**Cache Strategy:**
- **Cache Hit:** Mapping served from local WASM cache (1-2ms)
- **Cache Miss:** Query DynamoDB via Tenant Mapping Reader (100-500ms)
- **Cache Duration:** Until pod restart or explicit invalidation
- **Cache Scope:** Per Envoy pod (not shared across pods)

**Cache Invalidation:**
```bash
# To force cache refresh, restart Envoy pods
kubectl rollout restart deployment <deployment-name> -n envoy-ingress-proxy

# Or delete specific pod to refresh cache
kubectl delete pod <pod-name> -n envoy-ingress-proxy
```

**Note:** After DynamoDB data updates, changes are eventually consistent across all Envoy pods as their caches expire or pods restart.

---

## Monitoring & Alerting

### Alert Configuration
- **Location:** `/obseravbility/monitoring/prometheus-rules.yaml`
- **Type:** PrometheusRules (monitoring.coreos.com/v1)
- **Alert Manager:** Configured in the `monitoring` namespace
- **Total Alerts:** 32 alerts across 9 rule groups (15 critical, 17 warning)
- **Evaluation Interval:** 30 seconds
- **PrometheusRule Name:** `wd-reverse-proxy-envoy-rules`

### Prometheus Rule Groups

The monitoring setup includes 9 rule groups:

1. **HTTP Request Processing & Errors** (`envoy.http.requests`) - Request rates, success/error rates
2. **HTTP Latency & Performance** (`envoy.http.latency`) - P50, P95, P99 latency calculations
3. **Connections & Active Requests** (`envoy.connections`) - Active connection/request tracking
4. **Envoy Proxy Health** (`envoy.health`) - Pod availability and restart monitoring
5. **WASM VM Health** (`envoy.wasm.vm`) - VM reload tracking
6. **Upstream Cluster Health** (`envoy.clusters`) - Healthy host tracking, timeout monitoring
7. **Tenant Mapping Reader Service** (`envoy.upstream.tenant_mapping_reader`) - Service availability and latency
8. **Resource Utilization** (`envoy.resources`) - CPU and memory usage tracking
9. **Ingress Proxy Capacity & DDoS Detection** (`envoy.ingress.capacity_ddos`) - Capacity exhaustion and DDoS pattern detection

### Alert Severity Levels

- **Critical Alerts (15):** Immediate action required, response time < 5 minutes
  - Includes: High error rates, pod down, resource exhaustion, DDoS patterns, capacity exhaustion
  - New ingress-specific alerts: EnvoyIngressCriticalCPUUsage, EnvoyIngressCriticalMemoryUsage, EnvoyIngressCriticalRequestRate, EnvoyIngressCriticalActiveConnections, EnvoyIngressCriticalLatency, EnvoyIngressDDoSPattern, EnvoyIngressCapacityExhaustion, EnvoyIngressProxyFailure

- **Warning Alerts (17):** Investigation needed, response time < 30 minutes
  - Includes: High latency, connection counts, resource pressure, capacity warnings
  - New ingress-specific warnings: EnvoyIngressHighCPUUsage, EnvoyIngressHighMemoryUsage, EnvoyIngressHighRequestRate, EnvoyIngressHighActiveConnections, EnvoyIngressHighLatency

**For detailed alert documentation, see:** [`obseravbility/monitoring/README.md`](obseravbility/monitoring/README.md)

### Grafana Dashboards

The WD Reverse Proxy service has three comprehensive Grafana dashboards:

1. **WD Envoy Ingress Proxy General Dashboard** (`grafana-wd-envoy-ingress-proxy-general.json`)
   - Comprehensive monitoring with WASM filter metrics
   - Dashboard UID: `wd-envoy-ingress-proxy`
   - Key sections: Global health, SNI monitoring, HTTP traffic, WASM filter, upstream clusters, tenant mapping reader, resource utilization

2. **Network Monitoring Dashboard** (`grafana-envoy-proxy-network.json`)
   - Network-focused monitoring with IP/cluster filtering
   - Dashboard UID: `envoy-ingress-monitoring-network`
   - Key sections: Server status, cluster health, network traffic, connections, latency analysis

3. **Groundcover Load Dashboard** (`envoy-ingress-proxy-groundcover.json`)
   - Load and capacity monitoring using Groundcover metrics
   - Dashboard UID: `envoy-ingress-proxy-groundcover`
   - Key sections: Overview metrics, traffic by cluster/cell, per-pod breakdown, cluster summary, upstream traffic
   - Thresholds: Request Rate (Green < 1k/s, Yellow 1k-5k/s, Red > 5k/s), Connections (Green < 1k, Yellow 1k-5k, Red > 5k), Latency (Green < 500ms, Yellow 500ms-1s, Red > 1s), Error Rate (Green < 1%, Yellow 1%-5%, Red > 5%)

**Dashboard Files Location:**
- `/obseravbility/grafana/grafana-wd-envoy-ingress-proxy-general.json`
- `/obseravbility/grafana/grafana-envoy-proxy-network.json`
- `/obseravbility/grafana/envoy-ingress-proxy-groundcover.json`

**For detailed dashboard documentation, see:** [`obseravbility/grafana/README.md`](obseravbility/grafana/README.md)

---

## Critical Alerts & Action Items

**Note:** This section covers the primary alerts. For complete alert documentation including all 32 alerts (15 critical, 17 warning) and ingress-specific capacity/DDoS alerts, see: [`obseravbility/monitoring/README.md`](obseravbility/monitoring/README.md)

**New Ingress-Specific Capacity Alerts:** The monitoring setup includes specialized alerts for ingress proxy capacity and DDoS detection. When investigating capacity issues, prioritize checking the Groundcover Load Dashboard and look for alerts such as EnvoyIngressCriticalCPUUsage, EnvoyIngressCriticalMemoryUsage, EnvoyIngressDDoSPattern, EnvoyIngressCapacityExhaustion, and EnvoyIngressProxyFailure.

### 🚨 **1. EnvoyProxyDown**
**Severity:** Critical  
**Condition:** Envoy proxy pod is not responding for 1+ minute  
**Impact:** Complete service outage for affected pod

#### **Action Steps:**
1. **Check pod status:**
   ```bash
   kubectl get pods -n envoy-ingress-proxy
   kubectl describe pod <pod-name> -n envoy-ingress-proxy
   ```

2. **Check for OOMKill events:**
   ```bash
   kubectl get events -n envoy-ingress-proxy --sort-by='.lastTimestamp' | grep -i oom
   ```

3. **Review pod logs:**
   ```bash
   kubectl logs <pod-name> -n envoy-ingress-proxy --tail=200
   ```

4. **Check resource limits:**
   ```bash
   kubectl get pod <pod-name> -n envoy-ingress-proxy -o yaml | grep -A 5 resources
   ```

5. **If pod is in CrashLoopBackOff:**
   - Check previous logs: `kubectl logs <pod-name> -n envoy-ingress-proxy --previous`
   - Verify configuration issues
   - Check WASM module integrity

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
- Upstream service failures
- Configuration errors

#### **Action Steps:**
1. **Check error distribution in Groundcover:**
   - Filter by namespace: `envoy-ingress-proxy`
   - Look for error patterns in logs

2. **Verify WASM filter health:**
   ```bash
   # Check for WASM-related errors
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "wasm\|analyzer"
   ```

3. **Check analyzer readiness endpoint:**
   - Use port-forward: `kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000`
   - Check: `curl http://localhost:19000/envoy/analyzer/health/readiness`

4. **Verify upstream connectivity:**
   ```bash
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "upstream\|connection"
   ```

5. **Check Grafana Dashboard:**
   - Navigate to "WD Envoy Ingress Proxy General" dashboard (uid: wd-envoy-ingress-proxy)
   - Review "Response Codes (Stacked)" panel
   - Check "Upstream Errors & Timeouts" panel
   - For capacity/DDoS issues, check "Envoy Ingress Proxy Load - Groundcover" dashboard (uid: envoy-ingress-proxy-groundcover)

6. **If WASM filter issues:**
   - Check tenant-mapping-reader service health
   - Verify cache loading status
   - Review recent tenant configuration changes

7. **Escalate if:**
   - Error rate continues to rise
   - Multiple clusters affected
   - Upstream services report as healthy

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
   - Open "Request Latency (P50/P95/P99)" panel
   - Compare P50 vs P95 to identify if it's widespread

2. **Verify analyzer cache status:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000
   curl http://localhost:19000/envoy/analyzer/health/readiness
   ```

3. **Check tenant-mapping-reader latency:**
   - Navigate to "Tenant Mapping Reader Service" section in Grafana
   - Review P95 latency panel

4. **Check upstream cluster latency:**
   - Review "Upstream P95 Latency by Cluster" panel
   - Identify which cluster is slow

5. **Review active requests:**
   ```bash
   # Check if requests are queuing
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "active\|pending"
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
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "cache\|loading"
   ```

3. **Review active request count:**
   - Check "Active Connections & Requests" panel in Grafana
   - High active requests may indicate blocking

4. **Check WASM VM status:**
   - Review "WASM Analyzer Filter" section in Grafana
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
   kubectl top pod -n envoy-ingress-proxy
   ```

2. **Review memory growth in Grafana:**
   - Check "Memory Usage Percentage" panel
   - Check "Envoy Memory Internals" (heap + allocated)

3. **Immediate mitigation:**
   ```bash
   # Restart pod before OOMKill
   kubectl delete pod <pod-name> -n envoy-ingress-proxy
   ```

4. **Check for memory leak indicators:**
   ```bash
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "memory\|allocation"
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
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "wasm.*fail\|compilation\|module"
   ```

2. **Verify WASM file availability:**
   - Check if ConfigMap/Volume with WASM module is mounted correctly
   ```bash
   kubectl describe pod <pod-name> -n envoy-ingress-proxy | grep -A 10 "Volumes"
   ```

3. **Check for configuration errors:**
   ```bash
   kubectl get envoyfilter -n envoy-ingress-proxy
   kubectl describe envoyfilter <filter-name> -n envoy-ingress-proxy
   ```

4. **Review Envoy admin logs:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000
   curl http://localhost:19000/logging
   ```

5. **Check recent deployments:**
   - Verify if recent WASM module updates occurred
   - Roll back if newly deployed module is faulty

6. **Escalate immediately:**
   - Contact WASM filter development team
   - Provide full error logs
   - Prepare to roll back to last known good version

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
- `TENANT_NOT_FOUND` - Tenant not in DynamoDB tables
- `SERVICE_NOT_FOUND` - Service not registered in DynamoDB

#### **Action Steps:**
1. **Check tenant-mapping-reader service health:**
   ```bash
   kubectl get svc tenant-mapping-reader-service -n envoy-ingress-proxy
   kubectl get endpoints tenant-mapping-reader-service -n envoy-ingress-proxy
   ```

2. **Review service logs for specific errors:**
   ```bash
   kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy --tail=200
   
   # Look for specific error patterns
   kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy | grep -i "CACHE_LOAD_FAILED\|TENANT_NOT_FOUND\|SERVICE_NOT_FOUND\|dynamodb"
   ```

3. **Check DynamoDB connectivity and health:**
   ```bash
   # Check if service can reach DynamoDB
   kubectl exec -it <tenant-mapping-reader-pod> -n envoy-ingress-proxy -- curl https://dynamodb.us-east-1.amazonaws.com
   ```
   
   - Navigate to AWS Console → DynamoDB
   - Check table status: `WDToHSMapping`, `HSTenantMetadata`, `HSServiceMetadata`
   - Review CloudWatch metrics for throttling or errors

4. **Check IAM permissions:**
   - Verify service role has required DynamoDB permissions
   - Check for recent IAM policy changes

5. **Check in Grafana:**
   - "Tenant Mapping Reader RPS" panel
   - "Tenant Mapping Reader Errors" panel
   - "Tenant Mapping Reader P95 Latency" panel

6. **For specific error types:**
   - **CACHE_LOAD_FAILED:** DynamoDB connectivity or service issue
   - **TENANT_NOT_FOUND:** Verify tenant exists in `WDToHSMapping` table
   - **SERVICE_NOT_FOUND:** Verify service exists in `HSServiceMetadata` table

7. **Temporary mitigation:**
   - Existing cached tenants unaffected
   - New tenants will fail until service recovered
   - Consider restarting pods to refresh cache if data recently added

8. **Escalate if:**
   - Service does not recover within 5 minutes
   - DynamoDB throttling or capacity issues identified
   - IAM permission issues found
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
   - Navigate to "Upstream Clusters" section
   - Review "Cluster Health Percentage" panel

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
   kubectl exec -it <envoy-pod> -n envoy-ingress-proxy -- curl <backend-service-url>
   ```

6. **Check Envoy cluster configuration:**
   ```bash
   kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000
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
   kubectl top pod -n envoy-ingress-proxy
   ```

2. **Review CPU metrics in Grafana:**
   - "CPU Usage Percentage" panel
   - "Smoothed CPU Usage Percentage" panel

3. **Check request rate:**
   - Review "Total Request Rate" panel
   - Determine if high load is justified by traffic

4. **Consider scaling:**
   ```bash
   # Check current replica count
   kubectl get deployment -n envoy-ingress-proxy
   
   # Scale up if needed
   kubectl scale deployment <deployment-name> -n envoy-ingress-proxy --replicas=<new-count>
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
   - Review "Active Connections & Requests" panel in Grafana

2. **Verify if connections are legitimate:**
   ```bash
   kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "connection"
   ```

3. **Check for connection leaks:**
   - Review connection duration
   - Check "Connection Resets" panel in Grafana

4. **Consider scaling:**
   ```bash
   kubectl scale deployment <deployment-name> -n envoy-ingress-proxy --replicas=<new-count>
   ```

5. **Check for DDoS or abnormal traffic:**
   - Review traffic patterns in Groundcover
   - Check for unusual source IPs

6. **Review connection timeouts:**
   - May need to adjust connection timeout settings

---

### 🚨 **11. Ingress-Specific Capacity & DDoS Alerts**

**Note:** The monitoring setup includes specialized alerts for ingress proxy capacity and DDoS detection. These alerts use Groundcover metrics and provide early warning of capacity exhaustion or attack patterns.

#### **Critical Capacity Alerts:**

**EnvoyIngressCriticalCPUUsage** (CPU > 90% for 3m)
- **Action:** Immediate scaling required or investigate DDoS attack
- **Dashboard:** Groundcover Load Dashboard (uid: envoy-ingress-proxy-groundcover)

**EnvoyIngressCriticalMemoryUsage** (Memory > 90% for 3m)
- **Action:** Immediate action required - pod may be OOMKilled soon
- **Dashboard:** Groundcover Load Dashboard

**EnvoyIngressCriticalRequestRate** (Request rate > 5000 req/s for 3m)
- **Action:** Immediate investigation required - potential DDoS attack
- **Dashboard:** Groundcover Load Dashboard

**EnvoyIngressCriticalActiveConnections** (Connections > 5000 for 3m)
- **Action:** Immediate investigation - check for slow clients, connection leaks, or DDoS
- **Dashboard:** Network Monitoring Dashboard (uid: envoy-ingress-monitoring-network)

**EnvoyIngressCriticalLatency** (P95 > 1000ms for 3m)
- **Action:** Immediate scaling required - system failing to handle load
- **Dashboard:** Groundcover Load Dashboard

**EnvoyIngressDDoSPattern** (High traffic + high errors for 3m)
- **Action:** Immediate DDoS mitigation required - check traffic sources, implement rate limiting
- **Dashboard:** Groundcover Load Dashboard

**EnvoyIngressCapacityExhaustion** (High resources + high traffic for 5m)
- **Action:** Immediate scaling required - increase replicas or resource limits
- **Dashboard:** Groundcover Load Dashboard

**EnvoyIngressProxyFailure** (High errors + high latency for 3m)
- **Action:** Immediate investigation - check resource utilization, traffic patterns, upstream health
- **Dashboard:** Groundcover Load Dashboard

#### **Warning Capacity Alerts:**

**EnvoyIngressHighCPUUsage** (CPU > 70% for 5m)
- **Action:** Monitor traffic patterns and consider scaling if sustained

**EnvoyIngressHighMemoryUsage** (Memory > 70% for 5m)
- **Action:** Monitor memory trends and consider increasing limits or scaling

**EnvoyIngressHighRequestRate** (Request rate > 1000 req/s for 5m)
- **Action:** Investigate traffic sources and patterns

**EnvoyIngressHighActiveConnections** (Connections > 1000 for 5m)
- **Action:** Monitor connection patterns and check for connection leaks

**EnvoyIngressHighLatency** (P95 > 500ms for 5m)
- **Action:** Check resource utilization and request rates, consider scaling

**For complete alert details and thresholds, see:** [`obseravbility/monitoring/README.md`](obseravbility/monitoring/README.md)

---

## Grafana Dashboard Guide

For comprehensive dashboard documentation, import instructions, and troubleshooting, see: [`obseravbility/grafana/README.md`](obseravbility/grafana/README.md)

### Dashboard 1: WD Envoy Ingress Proxy General Dashboard

**Dashboard File:** `grafana-wd-envoy-ingress-proxy-general.json`  
**Dashboard UID:** `wd-envoy-ingress-proxy`  
**Purpose:** Comprehensive monitoring dashboard for WD Reverse Proxy (Envoy + WASM Analyzer Filter)

#### **Key Sections:**

**Global Health Overview:**
- Live servers count
- Average uptime
- Success rate (2xx) - should be > 99%
- Active connections
- Cluster state

**SNI Monitoring:**
- envoy-ingress-proxy SNI metrics
- tenant-mapping-reader SNI metrics

**HTTP Traffic & Performance:**
- Downstream request latency (P50/P75/P95/P99)
- Response codes (stacked by 2xx/3xx/4xx/5xx)
- Active connections & requests
- Connection resets
- Downstream traffic (bytes in/out)

**WASM Analyzer Filter:**
- VM reload failures (critical - should be 0)
- VM reload backoff (warning indicator)
- VM reload success
- VM reload attempts

**Upstream Clusters:**
- Request rate by cluster
- Latency percentiles (P50/P75/P95/P99) by cluster
- Cluster health percentage (should be 100%)
- Upstream errors & timeouts

**Tenant Mapping Reader Service:**
- RPS (requests per second)
- P95 latency (should be < 5000ms)
- Error tracking (5xx errors and timeouts)

**Resource Utilization:**
- CPU usage percentage (should be < 80%)
- Memory usage percentage (should be < 85%)
- Envoy memory internals (heap and allocated)

**When to Use:**
- Overall system health monitoring
- Performance analysis and troubleshooting
- WASM filter health tracking
- Upstream service monitoring
- Resource capacity planning

### Dashboard 2: Network Monitoring Dashboard

**Dashboard File:** `grafana-envoy-proxy-network.json`  
**Dashboard UID:** `envoy-ingress-monitoring-network`  
**Purpose:** Network-focused monitoring with IP/cluster filtering

#### **Key Sections:**

**Server Status:**
- Live servers count
- Average uptime per node
- Memory usage
- Heap size

**Cluster Health:**
- Unhealthy clusters count
- Cluster state overview

**Network Traffic:**
- Upstream/downstream request rates
- Traffic bandwidth (in/out)
- gRPC status codes

**Connections:**
- Connection resets
- Connection duration distribution
- Failed and destroyed connections

**Latency Analysis:**
- Latency percentiles (P95, P99)
- Upstream and downstream latency breakdowns

**When to Use:**
- Network performance analysis
- Connection pool monitoring
- Bandwidth utilization tracking
- gRPC service monitoring
- Network troubleshooting
- Cluster health monitoring

### Dashboard 3: Groundcover Load Dashboard

**Dashboard File:** `envoy-ingress-proxy-groundcover.json`  
**Dashboard UID:** `envoy-ingress-proxy-groundcover`  
**Purpose:** Load and capacity monitoring using Groundcover metrics

#### **Key Sections:**

**Overview Metrics:**
- CPU usage % by pod
- Memory usage % by pod
- Total requests/sec (downstream)
- Active connections (downstream)
- P95 latency (downstream)
- Error rate (5xx)

**Traffic by Cluster/Cell:**
- Request rate by cluster
- Latency percentiles by cluster (P50/P75/P95/P99)

**Per-Pod/Instance Breakdown:**
- Request rate by pod
- Ingress bandwidth by pod

**Cluster Summary Table:**
- Aggregated metrics per cluster/cell
- Request rates, latency, error rates, resource utilization

**Upstream Traffic:**
- Upstream request rate by cluster
- Upstream P95 latency by cluster

**Thresholds:**
- Request Rate: Green < 1k/s, Yellow 1k-5k/s, Red > 5k/s
- Connections: Green < 1k, Yellow 1k-5k, Red > 5k
- Latency: Green < 500ms, Yellow 500ms-1s, Red > 1s
- Error Rate: Green < 1%, Yellow 1%-5%, Red > 5%

**When to Use:**
- Capacity planning and scaling decisions
- DDoS detection and analysis
- Per-cluster/cell performance comparison
- Load distribution monitoring
- Performance optimization
- Resource exhaustion investigation

---

## Common Troubleshooting Procedures

### Procedure 1: Pod Restart
```bash
# Graceful restart
kubectl delete pod <pod-name> -n envoy-ingress-proxy

# Force delete if stuck
kubectl delete pod <pod-name> -n envoy-ingress-proxy --force --grace-period=0
```

### Procedure 2: Check Envoy Admin Interface
```bash
# Port-forward to admin interface
kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000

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
kubectl describe pod <pod-name> -n envoy-ingress-proxy > pod-describe.txt

# Get logs
kubectl logs <pod-name> -n envoy-ingress-proxy --tail=1000 > envoy-logs.txt

# Get previous logs if pod restarted
kubectl logs <pod-name> -n envoy-ingress-proxy --previous > envoy-logs-previous.txt

# Get events
kubectl get events -n envoy-ingress-proxy --sort-by='.lastTimestamp' > events.txt

# Export configuration
kubectl get pod <pod-name> -n envoy-ingress-proxy -o yaml > pod-config.yaml
```

### Procedure 4: Scale Deployment
```bash
# Check current scale
kubectl get deployment -n envoy-ingress-proxy

# Scale up
kubectl scale deployment <deployment-name> -n envoy-ingress-proxy --replicas=<new-count>

# Watch rollout
kubectl rollout status deployment/<deployment-name> -n envoy-ingress-proxy
```

### Procedure 5: Investigate DynamoDB Routing Errors

#### For TENANT_NOT_FOUND:
```bash
# 1. Extract tenant ID from logs
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "TENANT_NOT_FOUND" -A 5 -B 5

# 2. Check tenant-mapping-reader logs
kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy | grep <tenant-id>

# 3. Verify in DynamoDB (AWS Console)
#    - Open DynamoDB → WDToHSMapping table
#    - Search for tenant ID
#    - If missing → Contact tenant onboarding team

# 4. If tenant recently added, refresh cache
kubectl rollout restart deployment <deployment-name> -n envoy-ingress-proxy
```

#### For SERVICE_NOT_FOUND:
```bash
# 1. Extract service name from logs
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "SERVICE_NOT_FOUND" -A 5 -B 5

# 2. Verify in DynamoDB (AWS Console)
#    - Open DynamoDB → HSServiceMetadata table
#    - Search for service name
#    - If missing → Service needs registration

# 3. Check service name spelling in request headers
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "hs-servicename"
```

#### For CACHE_LOAD_FAILED:
```bash
# 1. Check tenant-mapping-reader service health
kubectl get pods -l app=tenant-mapping-reader -n envoy-ingress-proxy
kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy --tail=100

# 2. Check DynamoDB connectivity
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-ingress-proxy -- \
  curl -I https://dynamodb.us-east-1.amazonaws.com

# 3. Check AWS CloudWatch for DynamoDB issues
#    - Throttled requests
#    - System errors
#    - High latency

# 4. Verify IAM permissions
kubectl describe pod <tenant-mapping-reader-pod> -n envoy-ingress-proxy | grep -A 10 "Service Account"

# 5. Check DynamoDB table status (AWS Console)
#    - All tables should be ACTIVE
#    - Check for maintenance windows
```

---

## Quick Reference - Groundcover Queries

### Finding Error Patterns
1. Navigate to Groundcover
2. Filter by:
   - Namespace: `envoy-ingress-proxy`
   - Log Level: `ERROR` or `WARN`
3. Time range: Align with alert time
4. Search for keywords:
   - `wasm`
   - `analyzer`
   - `upstream`
   - `timeout`
   - `connection refused`
   - `TENANT_NOT_FOUND`
   - `SERVICE_NOT_FOUND`
   - `CACHE_LOAD_FAILED`
   - `dynamodb`

### Finding DynamoDB-Related Issues
1. Filter by namespace: `envoy-ingress-proxy`
2. Search for error codes:
   - `TENANT_NOT_FOUND` - Missing tenant mapping in DynamoDB
   - `SERVICE_NOT_FOUND` - Missing service registration
   - `CACHE_LOAD_FAILED` - DynamoDB connectivity or permission issues
3. Check tenant-mapping-reader service logs:
   - Filter by service: `tenant-mapping-reader`
   - Look for DynamoDB API errors
   - Check for throttling or timeout errors

### Tracing Requests
1. Use distributed tracing in Groundcover
2. Filter by:
   - Service: `envoy-ingress-proxy`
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
T+15s:  Cache should be populated
```

**Common Failure Scenarios:**

| Scenario | Symptom | Resolution |
|----------|---------|------------|
| **Background load failed** | First request takes 300-500ms | Wait 10-15s after pod start before traffic |
| **All ticks failed** | Every first request slow | Check Tenant Mapping Reader connectivity |
| **Cluster not ready** | Early requests timeout | Normal during pod startup, self-corrects |

#### Log Patterns

```bash
# Successful background loading
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "⏰"
# Look for:
# "⏰ Tick #1: Attempting background cache load"
# "✅ Background cache load initiated successfully"
# "✅ Tenant cache populated with X entries"
# "⏰ Cache already populated, stopping periodic attempts"

# Failed background loading (triggering lazy load)
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "⏸️"
# Look for:
# "⏸️  Tenant 'xxx' not in cache, loading from Lambda..."
# "⏸️  Request paused, waiting for response..."
# "▶️  Resuming paused request with headers set..."
```

#### Performance Impact

| Loading Strategy | First Request | Subsequent Requests |
|-----------------|---------------|---------------------|
| Background load success (95%) | 1-2ms | 1-2ms |
| Background load fails, lazy load (4%) | 300-500ms | 1-2ms |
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
kubectl exec <pod-name> -n envoy-ingress-proxy -- ls -lh /etc/envoy/wasm-analyzer/
# Expected: analyzer.wasm (~150-200KB)

# 2. Init container failed
kubectl describe pod <pod-name> -n envoy-ingress-proxy | grep -A 20 "Init Containers"
# Check: copy-wasm container status

# 3. Invalid configuration
kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "wasm.*fail\|compilation\|module"

# 4. Memory limits too low
kubectl get pod <pod-name> -n envoy-ingress-proxy -o yaml | grep -A 5 resources
```

#### Resolution Steps

1. **Verify WASM file integrity:**
```bash
# Check file exists and has correct size
kubectl exec <pod-name> -n envoy-ingress-proxy -- ls -lh /etc/envoy/wasm-analyzer/analyzer.wasm

# Expected output: -rw-r--r-- 1 root root 150K Dec 24 analyzer.wasm
```

2. **Check init container logs:**
```bash
kubectl logs <pod-name> -n envoy-ingress-proxy -c copy-wasm
# Should show successful copy operation
```

3. **Verify Envoy configuration:**
```bash
kubectl exec <pod-name> -n envoy-ingress-proxy -- curl http://localhost:19000/config_dump | grep -A 20 "wasm-analyzer"
```

4. **Rollback if needed:**
```bash
# Roll back to last known good version
kubectl set image deployment/<deployment-name> \
  copy-wasm=<registry>/proxy/ingress-analyzer-wasm:v0.x.x \
  -n envoy-ingress-proxy
```

---

### 3. Request Latency Analysis

#### Expected Latency Breakdown

**Cache Hit Request (Normal: 1-2ms):**
```
Total: ~1-2ms
├─ Hostcalls (get/set headers): 400-750μs (50-70%)
├─ Template rendering: 200-500μs (15-25%)
├─ Cache access (RefCell): 3-8μs per lookup (<5%)
└─ String operations: 100-200μs (10-15%)
```

**Cache Miss Request (First request: 100-500ms):**
```
Total: ~100-500ms
├─ Request pause: <1ms
├─ Tenant Mapping Reader call: 100-500ms (99%)
├─ Cache population: 1-5ms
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
│  └─ kubectl logs <pod> | grep "cache_size"
│     ├─ Cache empty → Pod just started (wait 15s) OR background load failed
│     └─ Cache populated → Continue investigating
│
├─ Check analyzer readiness
│  └─ kubectl port-forward <pod> 19000:19000
│     └─ curl http://localhost:19000/envoy/analyzer/health/readiness
│        ├─ Not ready → Cache not loaded, restart pod
│        └─ Ready → Continue investigating
│
├─ Check for cache misses
│  └─ kubectl logs <pod> | grep "ANALYZER MISS"
│     ├─ Many misses → Cache eviction issue OR new tenants
│     └─ No misses → Upstream latency issue
│
└─ Check WASM VM status in Grafana
   └─ "WASM Analyzer Filter" section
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
kubectl top pod -n envoy-ingress-proxy

# 2. Review memory growth in Grafana
# Navigate to "Memory Usage Percentage" panel

# 3. Check for memory leak indicators
kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "memory\|allocation\|oom"

# 4. Review WASM cache size
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "populated with.*entries"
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
kubectl port-forward <pod-name> -n envoy-ingress-proxy 19000:19000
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
| `SERVICE_NOT_FOUND` | 404 | Service not registered | Routing fails |
| `CACHE_LOAD_FAILED` | 503 | Cannot load from Tenant Mapping Reader | New tenants fail, cached OK |

#### Header Requirements

**Required Headers:**

> **Note:** HTTP headers are case-insensitive. Envoy normalizes all HTTP/1.1 headers to lowercase internally. You can send `X-Tenant`, `x-tenant`, or `X-TENANT` - all will work correctly.

```
X-Tenant: <workday-tenant-id>       # ✅ RECOMMENDED (standard HTTP convention)
x-tenant: <tenant>                   # ✅ ALSO WORKS (Envoy normalizes to this)
X-TENANT: <tenant>                   # ✅ ALSO WORKS (but unconventional)
hs-servicename: <hiredscore-service> # ✅ CORRECT

# Common mistakes:
x_tenant: <tenant>     # ❌ WRONG (underscore instead of hyphen)
wd-tenant: <tenant>    # ❌ WRONG (old header name - deprecated)
```

#### Understanding Header Case Sensitivity

**How Envoy Handles Headers:**

1. **Client sends request:** Can use any case (`X-Tenant`, `x-tenant`, `X-TENANT`)
2. **Envoy normalizes:** Converts all HTTP/1.1 headers to lowercase internally (`x-tenant`)
3. **Filter processes:** WASM and Lua filters use lowercase (`x-tenant`) to match normalized format
4. **Result:** All case variations work correctly

**Technical Details:**
- Per HTTP specification (RFC 7230), header names are case-insensitive
- Envoy's default behavior: normalize to lowercase for HTTP/1.1
- Filter code uses `x-tenant` internally to match Envoy's normalized format
- No performance penalty for case variations - normalization happens once at ingress

**Example:**
```bash
# All of these produce identical results:
curl -H "X-Tenant: acme-corp" https://api.example.com/endpoint
curl -H "x-tenant: acme-corp" https://api.example.com/endpoint
curl -H "X-TENANT: acme-corp" https://api.example.com/endpoint
```

**Best Practice:** Use `X-Tenant` (capital X, capital T) as it follows standard HTTP header conventions.

#### Validation Error Investigation

```bash
# 1. Check for missing headers
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "MISSING_HEADER"

# 2. Extract problematic requests
kubectl logs <pod-name> -n envoy-ingress-proxy | grep "MISSING_HEADER" -B 5 -A 5

# 3. Verify header names in requests
kubectl logs <pod-name> -n envoy-ingress-proxy | grep -i "header.*X-Tenant\|header.*hs-servicename"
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
kubectl get svc tenant-mapping-reader-service -n envoy-ingress-proxy
kubectl get endpoints tenant-mapping-reader-service -n envoy-ingress-proxy

# 2. Check service logs
kubectl logs -l app=tenant-mapping-reader -n envoy-ingress-proxy --tail=200

# 3. Look for specific error patterns
kubectl logs -l app=tenant-mapping-reader | grep -E "error|timeout|dynamodb|throttl"

# 4. Check DynamoDB connectivity (if applicable)
kubectl exec -it <tenant-mapping-reader-pod> -n envoy-ingress-proxy -- \
  curl -I https://dynamodb.us-east-1.amazonaws.com

# 5. Check IAM permissions
kubectl describe pod <tenant-mapping-reader-pod> | grep "Service Account"
```

#### Error Pattern Analysis

**Error: CACHE_LOAD_FAILED (503)**

**Possible Causes:**
1. **Tenant Mapping Reader service down**
```bash
kubectl get pods -l app=tenant-mapping-reader -n envoy-ingress-proxy
# Check for CrashLoopBackOff, ImagePullBackOff
```

2. **DynamoDB throttling**
```bash
# Check AWS CloudWatch for:
# - ThrottledRequests metric
# - ConsumedReadCapacityUnits > ProvisionedReadCapacityUnits
```

3. **IAM permission denied**
```bash
# Check service logs for:
kubectl logs -l app=tenant-mapping-reader | grep -i "access denied\|unauthorized\|permission"
```

4. **Network connectivity**
```bash
# Test from Envoy pod
kubectl exec <envoy-pod> -n envoy-ingress-proxy -- \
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

**Typical Request:**
```
1. get_http_request_header("x-tenant")        ~100-150μs
2. get_http_request_header("hs-servicename")   ~100-150μs
3. set_http_request_header(":authority", ...)  ~100-150μs
4. set_http_request_header("proxy-cluster-id") ~100-150μs
5. set_http_request_header("proxy-hs-tenant")  ~100-150μs
6. set_http_request_header("proxy-cell-id")    ~100-150μs
7. set_http_request_header("proxy-target-url") ~100-150μs

Total: 7 hostcalls × 125μs = ~875μs = 0.875ms
This is 50-70% of total request processing time!
```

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

**Common Mistakes:**

| Issue | Symptom | Fix |
|-------|---------|-----|
| Missing comma in JSON | WASM VM fails to load | Validate JSON syntax |
| Wrong service URL | Cache never loads | Use Kubernetes service DNS |
| `fetch_on_start: false` | First requests always slow | Set to `true` for background loading |
| Invalid metrics prefix | Metrics not exposed | Use alphanumeric + dots only |

#### Validation

```bash
# Check current configuration
kubectl get configmap envoy-config -n envoy-ingress-proxy -o yaml | grep -A 20 "wasm-analyzer"

# Validate JSON syntax
kubectl get configmap envoy-config -n envoy-ingress-proxy -o yaml | \
  yq '.data."envoy.yaml"' | \
  grep -A 10 "wasm-analyzer" | \
  jq .  # Will fail if invalid JSON
```

---

### 🚨 Top 5 Most Common Issues - Quick Reference

| # | Error | Quick Check | Quick Fix | Priority |
|---|-------|-------------|-----------|----------|
| 1 | **Slow first request (300-500ms)** | `kubectl logs <pod> \| grep "⏰ Tick"` | Wait 15s after pod start | ⚠️ Medium |
| 2 | **TENANT_NOT_FOUND** | Check DynamoDB `WDToHSMapping` table | Add tenant or verify header | 🔥 High |
| 3 | **High P99 latency (>2s)** | `kubectl logs <pod> \| grep "cache_size"` | Restart pod to refresh cache | 🔥 High |
| 4 | **EnvoyMemoryNearLimit** | Check Grafana "Memory Usage Percentage" | Scale deployment or increase limits | 🚨 Critical |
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
  - [WD Envoy Ingress Proxy General](https://grafana.cplane.omcomcom.com/d/wd-envoy-ingress-proxy/wd-envoy-ingress-proxy?orgId=1&from=now-15m&to=now&timezone=browser&var-datasource=deiywp0a7kglcrr&var-namespace=envoy-ingress-proxy&var-pod=$__all&var-cluster=$__all&refresh=30s)
  - [Network Monitoring](https://grafana.cplane.omcomcom.com/d/envoy-ingress-monitoring-network/envoy-ingress-proxy-network-monitoring?orgId=1&from=now-6h&to=now&timezone=browser&var-cluster=one-service-0002&var-hosts=$__all&var-datasource=deiywp0a7kglcr3&refresh=5s)
  - [Groundcover Load](https://grafana.cplane.omcomcom.com/d/envoy-ingress-proxy-groundcover/envoy-ingress-proxy-load-groundcover)
- **Monitoring Documentation:**
  - [Monitoring README](obseravbility/monitoring/README.md) - Prometheus rules and alerts
  - [Grafana README](obseravbility/grafana/README.md) - Dashboard documentation
- **Groundcover:** 
  - [production-shared-network-us-east-1](https://app.groundcover.com/traces?backendId=prod-us-east-1&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&duration=Last+5+minutes&src_cluster=production-shared-network-us-east-1&filters=%255B%2522namespace%253Aenvoy-ingress-proxy%2522%255D)
  - [production-shared-network-eu-central-1](https://app.groundcover.com/traces?backendId=prod-eu-central-1&tenantUUID=585a4caf-92d2-45f4-b690-a739bfb0699e&duration=Last+5+minutes&filters=%255B%2522namespace%253Aenvoy-ingress-proxy%2522%255D&src_cluster=production-shared-network-eu-central-1)

- **Service Documentation:** [ReadMe](https://github.com/HiredScore/wd-reverse-proxy/blob/master/.github/README.md)

---

## Additional Resources

- **Envoy Proxy Documentation:** https://www.envoyproxy.io/docs


