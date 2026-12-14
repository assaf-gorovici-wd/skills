# Dovah Sidecar Metrics to Pharos — Executive Summary

**Status:** Implemented (Dev), In Progress (Production)
**Owner:** Cloud / DevOps
**Date:** April 2026

---

## What

WD Sub-Org services running a **Dovah sidecar** (Workday's mTLS authentication proxy) now export operational metrics to **Pharos** — Workday's centralized metrics platform built on Grafana Mimir. This gives both WD Sub-Org and Workday teams a **single pane of glass** for Dovah health, certificate lifecycle, and service-to-service authentication telemetry across all sub-org-datacenters and environments.

---

## Why

| Problem | Impact |
|---------|--------|
| Dovah sidecar metrics (JVM, Alpaca certificate expiry, request latency) were only visible inside WD Sub-Org's internal monitoring (Groundcover/VictoriaMetrics). | Workday platform teams had no visibility into Dovah health on sub-org workloads. |
| Certificate expiry events required manual cross-team coordination. | Risk of undetected certificate expiry causing service outages. |
| No unified dashboard for Dovah across sub-org and WD ecosystems. | Incident triage required context-switching between monitoring tools. |

**Outcome:** Dovah metrics flow to Pharos with standardized `wd_*` labels, enabling Workday-native alerting and Grafana dashboards alongside all other WD services.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│  EKS Cluster (e.g. dev-shared-network-us-west-2)                   │
│                                                                     │
│  ┌──────────────────────────────────┐                               │
│  │  Pod: MyService      │                               │
│  │  ┌────────────┐  ┌────────────┐  │                               │
│  │  │  App :8080  │  │ Dovah :50010│ ◄── Alpaca mTLS sidecar        │
│  │  │  Metrics    │  │  /metrics   │     (native K8s sidecar)       │
│  │  │  :9090      │  │             │                                │
│  │  └────────────┘  └──────┬──────┘                                 │
│  └─────────────────────────┼────────┘                               │
│                            │                                        │
│  ┌─────────────────────────▼────────┐                               │
│  │  Service: *-dovah (port 50010)   │  Single-port K8s Service      │
│  │  label: component=dovah          │  for clean scrape discovery   │
│  └─────────────────────────┬────────┘                               │
│                            │                                        │
│  ┌─────────────────────────▼────────┐                               │
│  │  VMServiceScrape / ServiceMonitor│  Scrapes /metrics on :50010   │
│  │  Injects wd_* labels via relabel │  with Pharos-required labels  │
│  └─────────────────────────┬────────┘                               │
│                            │                                        │
│  ┌─────────────────────────▼────────┐                               │
│  │  VMAgent (VictoriaMetrics)       │                               │
│  │  remote_write:                   │                               │
│  │  ├─ Groundcover (internal)       │                               │
│  │  └─ Pharos (api-ingestion.*.     │                               │
│  │       wdpharos.io/api/v1/push)   │                               │
│  │  filter: keep wd_owner=wd-sub-org│                               │
│  │  drop: pod, instance labels      │                               │
│  └─────────────────────────┬────────┘                               │
│                            │ HTTPS (Workday CA trust)               │
│  ┌─────────────────────────▼────────┐                               │
│  │  VPC Endpoint (PrivateLink)      │                               │
│  └─────────────────────────┬────────┘                               │
│                            │                                        │
│  ┌─────────────────────────▼────────┐                               │
│  │  Route 53: wdpharos.io (private) │  A record → VPC endpoint     │
│  └─────────────────────────┬────────┘                               │
└────────────────────────────┼────────────────────────────────────────┘
                             │ Venice mesh (mTLS)
                             ▼
              ┌──────────────────────────────┐
              │  Pharos (Workday)             │
              │  Grafana Mimir — 18 mo retain │
              │  Grafana dashboards & alerts  │
              └──────────────────────────────┘
```

---

## Key Components

### 1. Dovah Metrics Scrape (Kubernetes)

Each service with a Dovah sidecar gets:

- **Dedicated K8s Service** (`<service>-dovah`) exposing only port 50010 — prevents vmagent from confusing app ports with Dovah ports during service discovery.
- **VMServiceScrape** (VictoriaMetrics CRD) or **ServiceMonitor** (Prometheus CRD) that scrapes `/metrics` on the Dovah port and injects all required Pharos labels via `relabelConfigs`.

**Required Pharos labels** (injected at scrape time, not by the application):

| Label | Example Value | Purpose |
|-------|---------------|---------|
| `wd_owner` | `wd-sub-org` | Owning organization |
| `wd_service` | `MyService` | Service identity |
| `wd_dc_physical` | `us-west-2` | Physical region |
| `wd_env_physical` | `nprd` / `prod` | Physical environment tier |
| `wd_logical_type` | `dev` / `production` | Logical environment |
| `wd_platform` | `kubernetes` | Runtime platform |
| `wd_dc_provider` | `aws` | Cloud provider |
| `wd_logical` | `dev` / `production` | Logical grouping |

### 2. VMAgent Remote Write to Pharos

VictoriaMetrics VMAgent is configured with an additional `remoteWrite` target pointing to Pharos:

- **Dev:** `https://api-ingestion.dev.wdpharos.io/api/v1/push`
- **Production:** `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push`

A `keep` relabel filter ensures **only series with `wd_owner=wd-sub-org`** are forwarded to Pharos — all other cluster metrics stay internal. High-cardinality labels (`pod`, `instance`) are dropped before push.

**TLS trust:** VMAgent init containers merge Workday/Alpaca root CA certificates into the Go TLS bundle (`SSL_CERT_FILE`), enabling HTTPS to `wdpharos.io` endpoints through the Venice PrivateLink path.

### 3. Venice Networking (AWS → Pharos)

Traffic from AWS to Pharos traverses the **Venice service mesh** via PrivateLink. This requires four infrastructure layers, all managed as Terragrunt IaC:

| Layer | Resource | Managed In |
|-------|----------|------------|
| **DNS Zone** | Route 53 private hosted zone `wdpharos.io` attached to VPC | `terragrunt/.../dns/zones/private/wdpharos_io/` |
| **Venice Linkage** | Linkage from sub-org ingress to Pharos service (metrics ingestion) | `terragrunt/.../venice/consume_services/pharos/` |
| **VPC Endpoint** | PrivateLink endpoint for Pharos ingress VPCE | Created by `consume_service` module |
| **OPA Policy** | Allow rule in `venice-api-opa-policies` repo | `policies-dev/linkages.rego` or `policies-cust/linkages.rego` |

**Production** additionally requires a separate Venice linkage for the **Pharos Auth Gateway** (`prod-us.auth.wdpharos.io`) to obtain JWT tokens for authenticated `remote_write`.

---

## How to Onboard a New Service

For any WD Sub-Org service that already runs a Dovah sidecar:

1. **Add a dedicated Dovah Service** — a single-port K8s Service (`<service>-dovah`, port 50010) with `component: dovah` label.
2. **Add a VMServiceScrape** (or ServiceMonitor) targeting the Dovah Service, with all `wd_*` labels injected via `relabelConfigs`.
3. **Verify** the VMAgent `/targets` UI shows the new scrape target with correct labels.
4. **Confirm** series appear in Pharos Grafana (Explore → PromQL → filter by `wd_service="<your-service>"`).

No infrastructure changes needed — the Venice linkage, DNS, and VMAgent remote_write are shared per sub-org-datacenter.

---

## Environments

| Environment | Pharos Ingestion URL | Venice Mesh | Status |
|-------------|---------------------|-------------|--------|
| **Dev** (shared-network, us-west-2) | `api-ingestion.dev.wdpharos.io` | Dev (`dev.api.venice.inday.io`) | Active |
| **Dev** (sub-org-datacenter, us-west-2) | `api-ingestion.dev.wdpharos.io` | Dev | Active |
| **Production** (shared-network, us-east-1) | `metrics-ingestion.produs.us.wdpharos.io` | Cust (`cust.api.venice.inday.io`) | In Progress |

---

## Security

- **Network:** All traffic stays within AWS PrivateLink + Venice mTLS — no public internet exposure.
- **Authentication:** Pharos Auth Gateway issues short-lived JWTs via OAuth client credentials (`/token` endpoint); VMAgent uses `bearerTokenSecret` for `remote_write`.
- **Authorization:** Venice OPA policies restrict linkage creation to specific sub-org environments, sub-org-datacenters, and Pharos service IDs.
- **Label filtering:** Only `wd_owner=wd-sub-org` series leave the cluster; all other metrics are excluded from Pharos push.
- **CA Trust:** Workday root CA certificates are injected via init containers — no custom CA distribution outside the pod lifecycle.

---

## Example: Pod with Dovah Init Container (MyService)

Dovah runs as a **native Kubernetes sidecar** — an `initContainer` with `restartPolicy: Always`. This ensures the sidecar starts before the main container and stays running for the pod's lifetime.

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: my-service
spec:
  selector:
    matchLabels:
      app.kubernetes.io/name: my-service
  template:
    metadata:
      labels:
        app.kubernetes.io/name: my-service
    spec:
      # --- Dovah Sidecar (native K8s sidecar via init container) ---
      initContainers:
        - name: dovah-sidecar
          image: docker-images-release.wdpipeline.com/dovah/dovah-sidecar/master:15.16.3
          restartPolicy: Always          # keeps running alongside the main container
          ports:
            - name: dovah
              containerPort: 50010
          env:
            - name: POD_NAMESPACE
              valueFrom:
                fieldRef:
                  fieldPath: metadata.namespace
            - name: SERVICE_NAME
              value: my-service
            - name: HIREDSCORE_ENVIRONMENT
              value: dev
            - name: AWS_REGION
              value: us-west-2
          startupProbe:
            httpGet:
              path: /health/readiness
              port: 50010
            periodSeconds: 5
            failureThreshold: 10
          livenessProbe:
            httpGet:
              path: /health/liveness
              port: 50010
            periodSeconds: 30
          readinessProbe:
            httpGet:
              path: /health/readiness
              port: 50010
            periodSeconds: 30
          resources:
            requests:
              cpu: 500m
            limits:
              cpu: "1"
              memory: 1Gi
          volumeMounts:
            - name: dovah-sidecar-config
              mountPath: /usr/local/workday/
              readOnly: true

      # --- Main Application Container ---
      containers:
        - name: my-service
          image: docker-images-release.wdpipeline.com/wd-sub-org/my-service:latest
          ports:
            - name: http
              containerPort: 8080
            - name: metrics
              containerPort: 9090
          # ... app probes, env, resources ...

      volumes:
        - name: dovah-sidecar-config
          configMap:
            name: my-service-dovah
            items:
              - key: service.properties
                path: service.properties
```

### Dedicated Dovah Service (for scrape discovery)

A single-port Service ensures VMAgent/Prometheus only discovers the Dovah metrics port — not the app's HTTP or metrics ports.

```yaml
apiVersion: v1
kind: Service
metadata:
  name: my-service-dovah
  labels:
    app.kubernetes.io/name: my-service
    app.kubernetes.io/component: dovah
spec:
  type: ClusterIP
  ports:
    - port: 50010
      targetPort: dovah
      protocol: TCP
      name: dovah
  selector:
    app.kubernetes.io/name: my-service
```

### VMServiceScrape (Pharos labels via relabel)

```yaml
apiVersion: operator.victoriametrics.com/v1beta1
kind: VMServiceScrape
metadata:
  name: my-service-pharos
spec:
  selector:
    matchLabels:
      app.kubernetes.io/name: my-service
      app.kubernetes.io/component: dovah
  endpoints:
    - port: dovah
      path: /metrics
      interval: 60s
      scrapeTimeout: 10s
      relabelConfigs:
        - action: replace
          targetLabel: wd_service
          replacement: my-service
        - action: replace
          targetLabel: wd_owner
          replacement: wd-sub-org
        - action: replace
          targetLabel: wd_dc_physical
          replacement: us-west-2
        - action: replace
          targetLabel: wd_env_physical
          replacement: nprd               # nprd | prod
        - action: replace
          targetLabel: wd_logical_type
          replacement: dev                # dev | production
        - action: replace
          targetLabel: wd_platform
          replacement: kubernetes
        - action: replace
          targetLabel: wd_dc_provider
          replacement: aws
        - action: replace
          targetLabel: wd_logical
          replacement: dev                # dev | production
```

---

## Example: VMAgent Remote Write to Pharos

This is the cluster-level VictoriaMetrics overlay that forwards scraped Dovah metrics to Pharos. Applied once per cluster — all services share it.

**VMAgent resource efficiency:** VMAgent is a lightweight, high-performance metrics forwarder. Adding the Pharos remote_write target introduces **zero additional pods** — it piggybacks on the existing VMAgent deployment already running in each cluster. The overhead of the second `remoteWrite` destination is negligible: the `keep` relabel filter discards all non-`wd_*` series before they reach the network path, so only a small subset of scraped data is actually shipped to Pharos.

| Aspect | Detail |
|--------|--------|
| Additional pods | **0** — reuses existing VMAgent |
| Additional CPU / memory | **Negligible** — relabel filtering runs in-process; only matching series are serialized and pushed |
| Network overhead | **Minimal** — `labeldrop` removes `pod`/`instance` before push, reducing payload size; only `wd_owner=wd-sub-org` series leave the cluster |
| Scrape interval | 30s (shared), Dovah endpoint scraped at 60s |
| Stream parsing | Enabled (`promscrape.streamParse`) — reduces memory spikes on large scrape targets |

```yaml
victoria-metrics-k8s-stack:
  vmagent:
    spec:
      resources:
        limits:
          cpu: "2"
          memory: 3Gi
      scrapeInterval: 30s
      extraArgs:
        promscrape.streamParse: "true"
        promscrape.maxScrapeSize: "128MB"
    additionalRemoteWrites:
      # Internal metrics (Groundcover)
      - url: http://groundcover-sensor-custom-metrics.groundcover-sensor.svc:8429/api/v1/write
      # Pharos (Workday) — only wd_owner=wd-sub-org series are forwarded
      - url: https://api-ingestion.dev.wdpharos.io/api/v1/push
        inlineUrlRelabelConfig:
          - action: keep
            sourceLabels: [wd_owner]
            regex: wd-sub-org
          - action: labeldrop
            regex: "pod|instance"
    spec:
      # Workday CA trust — required for HTTPS to wdpharos.io via Venice/PrivateLink
      extraEnvs:
        - name: SSL_CERT_FILE
          value: /etc/ssl/certs/ca-certificates.crt
      volumes:
        - name: extra-certs
          emptyDir: {}
        - name: ca-shared
          emptyDir: {}
      volumeMounts:
        - name: ca-shared
          mountPath: /etc/ssl/certs
          readOnly: true
      initContainers:
        # Step 1: Extract Workday/Alpaca root CA certs
        - name: get-alpaca-certs
          image: docker-images-release.wdpipeline.com/wd-sub-org/devops/wd-root-ca:latest
          command: ["/bin/sh", "-c"]
          args:
            - >
              cat /output/eng/*.crt > /extra-certs/ca-certificates.crt &&
              cat /output/prod/*.crt >> /extra-certs/ca-certificates.crt;
          volumeMounts:
            - mountPath: /extra-certs
              name: extra-certs
        # Step 2: Merge WD CAs with VMAgent's default CA bundle
        - name: merge-certs-to-vmagent
          image: docker-images-release.wdpipeline.com/victoriametrics/vmagent:v1.108.1
          command: ["/bin/sh", "-c"]
          args:
            - >
              cp /etc/ssl/certs/ca-certificates.crt /ca-shared/ca-certificates.crt &&
              cat /extra-certs/ca-certificates.crt >> /ca-shared/ca-certificates.crt
          volumeMounts:
            - mountPath: /extra-certs
              name: extra-certs
            - mountPath: /ca-shared
              name: ca-shared
```
