# Demo Output — Typeahead Service FMA

This is a format reference only. Do not copy specific values from this example into new FMA documents.

---

## Resilience Failure Mode Analysis (FMA) — Typeahead Service

**I. System Overview**

1. **Service Description:**

   - **Primary Function:** Autocomplete.
   - **Request Types:** REST HTTP requests.
   - **Main Users/Clients:** Screenit client-facing app and users via browser (both internal and external).

2. **Architecture Components:**

   - **Frontend:**
     - **Load Balancers:** Public ALB and Internal ALB (AWS Application Load Balancers).
     - **Facing:** Both client-facing and internal traffic.
   - **Application Layer:**
     - **Language/Framework:** Golang version 1.24.
     - **Instance Management:** AWS EKS Kubernetes.
   - **Data Layer:**
     - **Database:** Opensearch.
     - **Data Architecture:** Opensearch cluster with 2 data nodes and 3 master nodes. 100GB storage (scalable).
   - **Network:**
     - **Infrastructure:** AWS Cell Architecture, VPCs isolated, ALB managed by AWS Load Balancer Controller.
     - **Restrictions:** WAF (Web Application Firewall) for DDoS protection and restricted endpoints.
   - **Other Components:**
     - **Runtime:** None besides Opensearch.
     - **Onboarding:** Argo Workflows and Jenkins pipelines for data creation and indexing into Opensearch. Data is tenant-segregated.

3. **Critical Workflows:**

   - **User Request Flow (Public/Internal):**
     1. User browses Screenit application.
     2. Screenit application sends GraphQL requests to itself.
     3. Screenit application makes a request to the `typeahead-service`.
     4. Request arrives at the ALB (either public or internal).
     5. ALB routes to a `typeahead-service` pod.
     6. Go application (go-gin server) processes the request, identifies data type and index, and creates an Opensearch request.
     7. Opensearch request is sent to Opensearch.
     8. Opensearch response is filtered and sent back to Screenit.

**II. Failure Mode Analysis**

4. **Dependencies and Potential Failures:**

   | Component | Dependency | Potential Failure | Impact | Severity (1-4) |
   |:---|:---|:---|:---|:---|
   | Frontend (ALB) | AWS Cloud, Request RPS, Certificates, DNS | ALB failure preventing ingress (AWS outage, config error, cert expiry, exceeded RPS, DDoS) | Downtime — inability to route traffic | 1 |
   | Application Layer | Golang, Pod Health, EKS, Opensearch Health | Pod unhealthy/crashing, runtime issues, EKS instability, Opensearch connection failures | Downtime — inability to process requests | 1 |
   | Data Layer (Opensearch) | AWS Cloud, Data Usage, Query RPS | Cluster failure (node failure, resource exhaustion, too many shards), slow queries | High latency, degraded UX, potential downtime | 1 |
   | Network | AWS, Cell Architecture, WAF Configuration | Connectivity issues, WAF blocking legitimate traffic, routing problems | Inability to access service | 1 |
   | Other (Onboarding) | Argo Workflows, EKS, Brain team, Jenkins, Opensearch indexing | Failure during data creation or indexing, Argo infrastructure issues | Delay in onboarding, stale data | 2 |

   Severity: 1 = Critical (Service Outage), 2 = Major Degradation, 3 = Partial Degradation, 4 = Minimal Impact.

5. **Detailed Failure Mode Analysis:**

   | Failure Mode | Potential Causes | Detection Method | Current Mitigations | Recovery Steps | Prevention Recommendations | MTTD | MTTR |
   |:---|:---|:---|:---|:---|:---|:---|:---|
   | ALB Failure | DDoS, wrong cert/validation issue, AWS outage, exceeding RPS | Blackbox prober | Warning alerts on cert TTL (probe_ssl_earliest_cert_expiry), WAF | Automated recovery (AWS), manual reconfig | Robust WAF config, validate cert expiry, review WAF rules | < 5 min | < 30 min |
   | Application Layer — Pod Unhealthy | Resource exhaustion, unhandled exceptions, bugs, Opensearch connection issues | Blackbox prober, ALB latency/5XX alerts, Pod Health Status alert | K8s health checks, auto-scaling, multiple pods, retry logic with circuit breaker | K8s auto-restart, scale out, manual intervention | Code reviews, performance testing, resource monitoring, error handling | < 1 min | < 3 min |
   | Data Layer — Opensearch High Latency | Too many shards, concurrent requests, JVM pressure, AWS infra issues | Opensearch alerts on Disk/IO/CPU, performance dashboards, slow query logs | Tenant limit to avoid shard explosion, cluster scaling, query optimization | Add nodes, optimize/throttle queries, restart nodes | Capacity planning, automated shard management, proactive monitoring | < 5 min | < 15 min |
   | Onboarding Failure | Opensearch issues, Argo infra issues, Jenkins failures | DevOps alerts, Jenkins job failure notifications, Argo monitoring | Tenant limit, robust pipeline design, alerting | Investigate logs, restart workflow, manual intervention | Robust error handling, Argo monitoring, documentation | < 1 hr | < 4 hrs |

**III. Resilience Improvement Plan**

6. **High-Priority Mitigations:**

   | Failure Mode | Mitigation | Complexity | Impact | Timeline |
   |:---|:---|:---|:---|:---|
   | Opensearch High Latency | Limit tenants to prevent shard explosion | Low | High | Immediate |
   | Opensearch Onboarding Failures | Improve Argo workflow resilience and monitoring | Medium | Medium | Current Sprint |
   | Application — Opensearch Disconnects | Implement connection pooling and retry with circuit breaker | Medium | High | Next Sprint |

7. **Operational Recommendations:**

   | Component | Metric | Threshold | Alert Priority |
   |:---|:---|:---|:---|
   | OpenSearch | Cluster Health Status | Yellow/Red | Critical |
   | OpenSearch | CPU Utilization | > 80% | Warning |
   | OpenSearch | Memory Usage | > 80% | Warning |
   | OpenSearch | Disk Space Utilization | > 80% | Warning |
   | OpenSearch | Search Latency (95th percentile) | > 500ms | Warning |
   | Application Layer | CPU Utilization | > 80% | Warning |
   | Application Layer | Memory Usage | > 80% | Warning |
   | Application Layer | Connection Errors to Opensearch | > 5% | Critical |
   | ALB | 5XX Error Rate | > 1% | Critical |
   | ALB | Latency (Average Response Time) | > 500ms | Warning |
   | Argo Workflows | Workflow Failure Rate | > 5% | Warning |
   | Jenkins Pipelines | Pipeline Failure Rate | > 5% | Warning |

---

## Protocol Rates & Error Rates

| Protocol | Avg Request Rate | Error Rate |
|:---|:---|:---|
| HTTP REST (Public ALB) | 120 rps | 0.3% |
| HTTP REST (Internal ALB) | 85 rps | 0.1% |
| TCP (Opensearch) | 205 rps | 0.2% |

---

## Dependency Diagram

```mermaid
graph LR
    Browser["Browser / Screenit"] -->|"HTTP GraphQL, avg: 120rps, err: 0.3%"| PublicALB["Public ALB"]
    ScreenitInternal["Screenit Internal"] -->|"HTTP REST, avg: 85rps, err: 0.1%"| InternalALB["Internal ALB"]
    PublicALB -->|"HTTP, avg: 120rps, err: 0.3%"| TypeaheadPod["typeahead-service Pod"]
    InternalALB -->|"HTTP, avg: 85rps, err: 0.1%"| TypeaheadPod
    TypeaheadPod -->|"TCP, avg: 205rps, err: 0.2%"| Opensearch["Opensearch Cluster"]
    ArgoWorkflows["Argo Workflows"] -->|"Batch indexing"| Opensearch
    Jenkins["Jenkins Pipeline"] -->|"Data creation"| ArgoWorkflows
```
