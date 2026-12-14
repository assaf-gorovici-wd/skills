# Venice Linkage Architecture — SUV ↔ HiredScore

This document explains the architecture, PrivateLink mechanics, DNS resolution, and end-to-end flows for Venice linkages between HiredScore services and Workday SUVs.

---

## Table of Contents

1. [What Is a Venice Linkage](#1-what-is-a-venice-linkage)
2. [Why SUVs Require Venice](#2-why-suvs-require-venice)
3. [AWS PrivateLink Primer](#3-aws-privatelink-primer)
4. [Direction 1: SUV → HiredScore (WD Calls HS)](#4-direction-1-suv--hiredscore-wd-calls-hs)
5. [Direction 2: HiredScore → SUV (HS Calls WD)](#5-direction-2-hiredscore--suv-hs-calls-wd)
6. [DNS Resolution Deep Dive](#6-dns-resolution-deep-dive)
7. [PrivateLink Mechanics — What Happens at Each Layer](#7-privatelink-mechanics--what-happens-at-each-layer)
8. [Symmetry Between the Two Directions](#8-symmetry-between-the-two-directions)
9. [Venice Mesh Constraint](#9-venice-mesh-constraint)
10. [OPA Policy — Authorization Gate](#10-opa-policy--authorization-gate)
11. [Component Inventory](#11-component-inventory)
12. [Failure Modes and Diagnostics](#12-failure-modes-and-diagnostics)
13. [References](#13-references)

---

## 1. What Is a Venice Linkage

Venice is Workday's internal service mesh (built on HashiCorp Consul). Services registered in Venice cannot communicate by default. A **linkage** is an explicit authorization + network provisioning record that enables one service to reach another.

A linkage creates two things simultaneously:

| What | Purpose |
|------|---------|
| **Authorization record** | Venice records that "source account X is permitted to reach destination service Y" |
| **Network path** | AWS PrivateLink tunnel + DNS record so traffic has somewhere to go at the network level |

Without a linkage, there is **no DNS entry** and **no network route** between the two services — even if both are registered in Venice. The destination SNI simply does not resolve in the caller's VPC.

### Linkage vs Ingress vs Service

```
┌──────────────────────────────────────────────────────────┐
│  Venice Concepts                                         │
│                                                          │
│  Service ─── a destination registered in Venice          │
│              Has: SNI, VPC Endpoint Service, tags        │
│              Example: HS Ingress Proxy (dev)             │
│                                                          │
│  Ingress ─── a source entry point in a specific account  │
│              Has: AWS Account ID, VPCE, Route53 record   │
│              Example: Ingress in SUV appqa account       │
│                                                          │
│  Linkage ─── binds an Ingress to a Service               │
│              "Account X's ingress may reach Service Y"   │
│              Requires OPA policy approval                │
└──────────────────────────────────────────────────────────┘
```

A **service** is the destination. An **ingress** is the source (one per AWS/GCP account that needs access). A **linkage** connects the two.

---

## 2. Why SUVs Require Venice

SUVs and HiredScore services live in **different AWS accounts** with **no shared VPC** and **no VPC peering**:

```
┌─────────────────────────┐         ┌─────────────────────────┐
│  SUV Account (appqa)    │         │  HS Account (dev)       │
│  AWS: 844498511985      │         │  AWS: 535002875351      │
│                         │         │                         │
│  VPC: 10.201.0.0/16     │  ╳ ╳ ╳  │  VPC: 10.100.0.0/16     │
│                         │ no path │                         │
│  SUV Instance           │         │  HS Service Pods        │
│  (Galahad on :11710)    │         │  (ALB, EKS)             │
└─────────────────────────┘         └─────────────────────────┘
```

There is:
- **No VPC peering** between these accounts
- **No Transit Gateway** connecting them
- **No public internet path** (SUVs have no public IPs for their services)
- **No direct DNS resolution** — the SUV VPC has no record for HS SNIs and vice versa

Venice bridges this gap using **AWS PrivateLink**, which creates a private, unidirectional tunnel between two VPCs without requiring peering, shared subnets, or internet exposure.

### How SUV Galahad Gets Registered in Venice (Lambda Lifecycle)

Not all SUVs are exposed on Venice — only specific Proteus pools have a **Lambda function** integrated into the SUV lifecycle that automates service registration:

```
SUV Launch                                    SUV Terminate
    │                                              │
    ▼                                              ▼
Lambda detects new instance                   Lambda detects shutdown
    │                                              │
    ▼                                              ▼
POST /v1/services                             DELETE /v1/services/<id>
  name: "suv-galahad"                              │
  sni: "<instance-id>.workdaysuv.com"              ▼
  addresses: [<suv-ip>:443]                   Status: "deleting"
    │
    ▼
Venice provisions VPCE Service
(backed by NLB → SUV instance)
    │
    ▼
Status: requested → provisioning → ready
```

**Key details:**

- **SNI = SUV hostname** — each SUV gets a unique SNI based on its EC2 instance ID (e.g. `i-0a2b34691b2044e55.workdaysuv.com`). Venice uses this during the TLS handshake to route traffic to the correct VPCE Service → correct SUV.
- **One VPCE per SUV** — each registered SUV consumes a VPC Endpoint. AWS limits ~150–200 VPCE per account, which is why only specific pools enable this.
- **Venice name** — Venice appends the service ID to the base name for uniqueness: `suv-galahad` → `suv-galahad-51e73e0ba32f413a80400523d28cca27`
- **Only `us-west-2`** — Venice Dev environment exists only in us-west-2, so Venice-enabled SUVs must also be in us-west-2.

**Venice-enabled pools:**

| Pool | URL | Notes |
|------|-----|-------|
| wcpdev | `https://wd5-suv.megaleo.com/proteus/projects/wcpdev/pools/dev-trunk-internal` | Primary pool for Venice ingress |

**Scaling limitation** — Unlike Scylla clusters (which use a shared Istio proxy to multiplex hundreds of services behind one VPCE), each SUV gets its own VPCE:

```
Current (per-SUV):                     Scylla (shared proxy):
┌────────┐  VPCE-1  ┌──────┐          ┌────────┐  1 VPCE  ┌───────┐  ┌──────┐
│ Caller │─────────│ SUV1 │          │ Caller │─────────│ Istio │──│ Svc1 │
│        │  VPCE-2  ┌──────┐          │        │         │ Proxy │──│ Svc2 │
│        │─────────│ SUV2 │          │        │         │       │──│ Svc3 │
│        │  VPCE-3  ┌──────┐          └────────┘         └───────┘  └──────┘
│        │─────────│ SUV3 │
└────────┘         └──────┘
```

Building a shared reverse proxy for SUVs would require ~3 months of engineering and would need to handle SUV lifecycle (start/stop) dynamically. Venice uses TLS SNI for service selection, so the proxy could route by SNI during the TLS handshake without changes to Venice itself.

---

## 3. AWS PrivateLink Primer

PrivateLink is an AWS-native mechanism for private cross-account connectivity. It has two sides:

```
┌─────────────────────────────────────────────────────────────────┐
│                     AWS PrivateLink                              │
│                                                                  │
│  VPC Endpoint Service                VPC Endpoint (Interface)    │
│  ─────────────────                   ─────────────────────────   │
│  "Server side"                       "Client side"               │
│  Lives in: destination account       Lives in: caller's account  │
│  Backed by: NLB or Gateway LB        Creates: ENI in caller VPC │
│  Exposes: a service to other accts   Gets: private IP in VPC    │
│  ID format: vpce-svc-0xxxxxxx       ID format: vpce-0xxxxxxxx  │
│                                                                  │
│  Traffic flow:                                                   │
│  Caller → VPCE ENI (local IP) → PrivateLink → VPCE Service     │
│           (in caller VPC)         (AWS infra)   (in dest VPC)   │
└─────────────────────────────────────────────────────────────────┘
```

Key properties:
- **Unidirectional** — traffic flows from VPCE (client) to VPCE Service (server). Reverse direction requires a separate PrivateLink.
- **Private** — traffic stays on the AWS backbone, never touches the public internet.
- **Cross-account** — works across different AWS accounts, even in different organizations.
- **DNS-integrated** — the VPCE gets an ENI with a private IP; Route53 maps the service SNI to that IP.

---

## 4. Direction 1: SUV → HiredScore (WD Calls HS)

This is the primary flow for HiredScore integration testing: Workday code on the SUV calls HiredScore APIs via Galahad.

### End-to-End Sequence

```
┌──────────┐    ┌──────────┐    ┌──────┐    ┌──────────────────┐    ┌──────────────┐    ┌────────────┐
│ WD Client│    │ Galahad  │    │ CPS  │    │  Venice/         │    │ HS Ingress   │    │ HS Service │
│ (tenant) │    │ (SUV)    │    │ Core │    │  PrivateLink     │    │ Proxy        │    │ Pods       │
└────┬─────┘    └────┬─────┘    └──┬───┘    └────────┬─────────┘    └──────┬───────┘    └─────┬──────┘
     │               │             │                 │                     │                  │
     │  1. API call  │             │                 │                     │                  │
     │──────────────>│             │                 │                     │                  │
     │               │             │                 │                     │                  │
     │               │ 2. CPS GET  │                 │                     │                  │
     │               │  name=suv   │                 │                     │                  │
     │               │────────────>│                 │                     │                  │
     │               │             │                 │                     │                  │
     │               │ 3. Returns  │                 │                     │                  │
     │               │  ServiceSNI │                 │                     │                  │
     │               │<────────────│                 │                     │                  │
     │               │             │                 │                     │                  │
     │               │ 4. DNS: resolve ServiceSNI    │                     │                  │
     │               │   → Route53 → VPCE ENI IP     │                     │                  │
     │               │             │                 │                     │                  │
     │               │ 5. TCP to VPCE ENI (local IP) │                     │                  │
     │               │──────────────────────────────>│                     │                  │
     │               │             │    PrivateLink  │                     │                  │
     │               │             │     tunnel      │                     │                  │
     │               │             │                 │ 6. Arrives at       │                  │
     │               │             │                 │    HS VPCE Service  │                  │
     │               │             │                 │────────────────────>│                  │
     │               │             │                 │                     │                  │
     │               │             │                 │                     │ 7. Route to pods │
     │               │             │                 │                     │─────────────────>│
     │               │             │                 │                     │                  │
     │               │             │                 │                     │  8. Response     │
     │               │             │                 │                     │<─────────────────│
     │               │             │                 │                     │                  │
     │               │             │    9. Response back through           │                  │
     │               │<──────────────────────────────────────────────────────                 │
     │               │             │                 │                     │                  │
     │ 10. Response  │             │                 │                     │                  │
     │<──────────────│             │                 │                     │                  │
```

### Step-by-Step Walkthrough

**Step 1 — WD Client triggers the call:**
A Workday tenant action (e.g. opening a candidate profile) triggers an outbound call to HiredScore via Galahad.

**Step 2 — Galahad queries CPS:**
Galahad calls CPS Core (running locally on the SUV at port `17060`):
```
GET /v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS
```
On SUVs, the CPS config name is always `suv` — there is no environment/tenant hierarchy.

**Step 3 — CPS returns the ServiceSNI:**
CPS responds with the `ServiceSNI` property — the Venice hostname of the HS Ingress Proxy:
```json
{
  "properties": {
    "ServiceSNI": "envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"
  }
}
```
Galahad caches this response for ~24 hours.

**Step 4 — DNS resolution (Route53 in SUV VPC):**
Galahad resolves the ServiceSNI. In the SUV VPC, a Route53 private hosted zone maps this SNI to the local VPCE ENI:
```
envoy-ingress-proxy-shared-network.dev.us-west-2.awswd → 10.201.47.12 (VPCE ENI in SUV VPC)
```
This Route53 record was created when the Venice linkage was established. It only exists inside the SUV VPC — it is not a public DNS record.

**Step 5 — TCP connection to local VPCE ENI:**
Galahad opens a TLS connection to `10.201.47.12:443`. This IP is a local elastic network interface (ENI) in the SUV's own VPC — Galahad does not know it's talking to a cross-account service.

**Step 6 — PrivateLink tunnel:**
The VPCE ENI forwards traffic through the AWS PrivateLink backbone to the HS account's VPC Endpoint Service. This traversal is handled entirely by AWS infrastructure — no internet, no public IPs.

**Step 7–8 — HS Proxy routes to service pods:**
The HS Ingress Proxy (Envoy) receives the request, inspects headers (`WD-Venice-SNI`, `x-tenant`), and routes to the correct Cell ALB → service pods. The response returns through the same path.

**Step 9–10 — Response returns:**
The response travels back through PrivateLink → VPCE ENI → Galahad → WD Client. From Galahad's perspective, it made a normal HTTPS call to a local IP.

### Network Components (SUV → HS Direction)

```
┌─ SUV Account (844498511985) ──────────────────────────────────────────┐
│                                                                       │
│   ┌───────────────────┐                                               │
│   │  SUV Instance      │                                              │
│   │  ┌──────────────┐  │                                              │
│   │  │  Galahad      │  │    ┌─────────────────────────┐              │
│   │  │  (:11710)     │──────>│  VPCE ENI               │              │
│   │  │              │  │    │  10.201.47.12            │              │
│   │  │  CPS Core    │  │    │  (Interface Endpoint)    │              │
│   │  │  (:17060)    │  │    └───────────┬─────────────┘              │
│   │  └──────────────┘  │               │                             │
│   └───────────────────┘               │                             │
│                                        │ AWS PrivateLink             │
│   Route53 Private Hosted Zone:         │ (private backbone)          │
│   envoy-ingress-proxy-shared-network   │                             │
│    .dev.us-west-2.awswd                │                             │
│     → 10.201.47.12                     │                             │
└────────────────────────────────────────┼─────────────────────────────┘
                                         │
                                         │ PrivateLink tunnel
                                         │
┌─ HS Account (535002875351) ────────────┼─────────────────────────────┐
│                                        │                             │
│   ┌────────────────────────────────────┴──┐                          │
│   │  VPC Endpoint Service                  │                         │
│   │  vpce-svc-0aee06051efa2556e           │                         │
│   │  (backed by NLB)                      │                         │
│   └──────────────────┬────────────────────┘                         │
│                      │                                               │
│   ┌──────────────────▼────────────────────┐                         │
│   │  HS Ingress Proxy (Envoy)              │                        │
│   │  envoy-ingress-proxy-shared-network    │                        │
│   │  .dev.us-west-2.awswd                 │                        │
│   └──────────────────┬────────────────────┘                         │
│                      │                                               │
│   ┌──────────────────▼────────────────────┐                         │
│   │  Cell ALB → Service Pods (EKS)        │                         │
│   └───────────────────────────────────────┘                         │
└──────────────────────────────────────────────────────────────────────┘
```

### Pre-Existing Status

The HS Ingress Proxy has Venice linkages **already established** for all SUV AWS and GCP accounts. No new linkage or Jira is required for this direction. You only need:
1. CPS `suv` config with the correct `ServiceSNI`
2. Galahad restart after CPS changes

---

## 5. Direction 2: HiredScore → SUV (HS Calls WD)

This flow enables HS services to call Workday APIs exposed on the SUV via Galahad.

### End-to-End Sequence

```
┌────────────┐    ┌──────────────────┐    ┌──────────┐    ┌──────────┐
│ HS Service │    │  Venice/         │    │ Galahad  │    │ WD API   │
│ Pods       │    │  PrivateLink     │    │ (SUV)    │    │ (SUV)    │
└─────┬──────┘    └────────┬─────────┘    └────┬─────┘    └────┬─────┘
      │                    │                   │               │
      │ 1. DNS: resolve SUV Galahad SNI        │               │
      │    → Route53 → VPCE ENI IP             │               │
      │                    │                   │               │
      │ 2. TCP to VPCE ENI │                   │               │
      │    (local IP in    │                   │               │
      │     HS VPC)        │                   │               │
      │───────────────────>│                   │               │
      │                    │   PrivateLink     │               │
      │                    │    tunnel         │               │
      │                    │                   │               │
      │                    │ 3. Arrives at SUV │               │
      │                    │    VPCE Service   │               │
      │                    │──────────────────>│               │
      │                    │                   │               │
      │                    │                   │ 4. Galahad    │
      │                    │                   │    routes to  │
      │                    │                   │    WD API     │
      │                    │                   │──────────────>│
      │                    │                   │               │
      │                    │                   │ 5. Response   │
      │                    │                   │<──────────────│
      │                    │                   │               │
      │  6. Response back through PrivateLink  │               │
      │<───────────────────────────────────────│               │
```

### Step-by-Step Walkthrough

**Step 1 — DNS resolution (Route53 in HS VPC):**
The HS service resolves the SUV Galahad's Venice SNI. In the HS VPC, Route53 maps this SNI to a local VPCE ENI:
```
suv-galahad.dev.us-west-2.awswd → 10.100.23.45 (VPCE ENI in HS VPC)
```
This DNS record only exists inside the HS VPC — it was created by Venice when the linkage was provisioned.

**Step 2 — TCP connection to local VPCE ENI:**
The HS service opens a connection to `10.100.23.45:443`. The service has no awareness that it's crossing account boundaries — it sees a local IP.

**Step 3 — PrivateLink tunnel:**
The VPCE ENI tunnels traffic through the AWS PrivateLink backbone to the SUV account's VPC Endpoint Service.

**Step 4 — Galahad receives the request:**
Traffic arrives at Galahad on the SUV instance (port `11710`). Galahad routes to the appropriate Workday API endpoint running on the SUV.

**Step 5–6 — Response returns:**
The response traverses the same path in reverse: Galahad → VPCE Service → PrivateLink → VPCE ENI → HS service.

### Network Components (HS → SUV Direction)

```
┌─ HS Account (535002875351) ───────────────────────────────────────────┐
│                                                                       │
│   ┌───────────────────────┐                                           │
│   │  HS Service Pods       │    ┌─────────────────────────┐           │
│   │  (EKS)                │───>│  VPCE ENI               │           │
│   └───────────────────────┘    │  10.100.23.45            │           │
│                                │  (Interface Endpoint)    │           │
│   Route53 Private Hosted Zone: └───────────┬─────────────┘           │
│   suv-galahad.dev.us-west-2.awswd          │                         │
│     → 10.100.23.45                         │ AWS PrivateLink          │
│                                            │ (private backbone)       │
└────────────────────────────────────────────┼─────────────────────────┘
                                             │
                                             │ PrivateLink tunnel
                                             │
┌─ SUV Account (844498511985) ───────────────┼─────────────────────────┐
│                                            │                         │
│   ┌────────────────────────────────────────┴──┐                      │
│   │  VPC Endpoint Service                      │                     │
│   │  (backed by NLB → SUV instance)            │                     │
│   └──────────────────┬─────────────────────────┘                     │
│                      │                                               │
│   ┌──────────────────▼──────────────┐                                │
│   │  SUV Instance                    │                               │
│   │  ┌────────────────────────────┐  │                               │
│   │  │  Galahad (:11710)          │  │                               │
│   │  │    → routes to WD APIs     │  │                               │
│   │  │                            │  │                               │
│   │  │  CPS Core (:17060)        │  │                               │
│   │  │  Tenant (super)           │  │                               │
│   │  └────────────────────────────┘  │                               │
│   └──────────────────────────────────┘                               │
└──────────────────────────────────────────────────────────────────────┘
```

### Setup Requirements

This direction requires an explicit linkage request:
1. File a Jira via the [SUV JSM portal](https://jira2.workday.com/servicedesk/customer/portal/25?q=venice)
2. SUV team creates the Venice service, ingress, linkage, VPCE, and Route53 records
3. HS engineer adds an OPA policy in `venice-api-opa-policies` allowing HS account → SUV Galahad service

---

## 6. DNS Resolution Deep Dive

DNS is the critical abstraction that makes Venice transparent to application code. Each direction has its own Route53 private hosted zone.

### How Route53 Private Hosted Zones Work

A Route53 private hosted zone is a DNS zone associated with a specific VPC. Records in that zone are **only resolvable from within that VPC** — they do not exist on the public internet.

Venice creates these private hosted zones automatically when provisioning a linkage.

### Resolution Chain — SUV → HS

```
Galahad calls: envoy-ingress-proxy-shared-network.dev.us-west-2.awswd

  1. Galahad → VPC DNS Resolver (10.201.0.2, Amazon-provided)
  2. VPC DNS Resolver checks Route53 private hosted zone for us-west-2.awswd
  3. Finds A record: envoy-ingress-proxy-shared-network.dev → 10.201.47.12
  4. Returns 10.201.47.12 to Galahad
  5. Galahad connects to 10.201.47.12:443 (VPCE ENI, local to SUV VPC)
  6. VPCE ENI → PrivateLink → HS VPC Endpoint Service → HS Proxy
```

### Resolution Chain — HS → SUV

```
HS service calls: suv-galahad.dev.us-west-2.awswd

  1. HS pod → VPC DNS Resolver (10.100.0.2, Amazon-provided)
  2. VPC DNS Resolver checks Route53 private hosted zone for us-west-2.awswd
  3. Finds A record: suv-galahad.dev → 10.100.23.45
  4. Returns 10.100.23.45 to HS pod
  5. HS pod connects to 10.100.23.45:443 (VPCE ENI, local to HS VPC)
  6. VPCE ENI → PrivateLink → SUV VPC Endpoint Service → Galahad
```

### What Does NOT Resolve

| Hostname | From SUV VPC | From HS VPC |
|----------|-------------|-------------|
| `envoy-ingress-proxy-shared-network.dev.us-west-2.awswd` | Resolves (VPCE ENI IP) | Resolves (local service IP) |
| `suv-galahad.dev.us-west-2.awswd` | N/A (local, no Venice needed) | Resolves (VPCE ENI IP) — **only if linkage exists** |
| `i-0ba30f35415e14092.workdaysuv.com` | Resolves (local) | **Does NOT resolve** — public DNS, no network path |
| `my-hs-service.internal` | **Does NOT resolve** — not in SUV DNS | Resolves (local) |

The `.workdaysuv.com` hostname is a public DNS record pointing to the SUV's EC2 instance, but:
- It resolves to a private IP in the SUV VPC (not publicly routable)
- Even if resolved, the HS VPC has no network path to that IP
- It is only useful for SSH from a developer's laptop (via VPN)

---

## 7. PrivateLink Mechanics — What Happens at Each Layer

### Layer-by-Layer Breakdown

```
Application Layer (L7)
├── Galahad sends HTTPS request with SNI header
├── TLS ClientHello contains the Venice SNI
└── Application sees a normal HTTPS connection to a hostname

Transport Layer (L4)
├── TCP connection to VPCE ENI private IP
├── Port 443 (standard HTTPS)
└── From the app's perspective, this is a local connection

Network Layer (L3)
├── Packet destination: VPCE ENI IP (e.g. 10.201.47.12)
├── Packet stays within the VPC — no internet gateway
└── VPC routing table directs to the ENI

PrivateLink Layer (AWS-managed)
├── VPCE ENI intercepts the packet
├── AWS PrivateLink backbone transports it cross-account
├── Arrives at the VPC Endpoint Service in the destination account
├── NLB (or Gateway LB) distributes to backend targets
└── Entire traversal is on the AWS private backbone — never public internet

Destination (L3/L7)
├── NLB forwards to backend (Envoy proxy / Galahad)
├── Backend receives the TLS connection
├── Processes the request and returns response
└── Response traverses the same path in reverse
```

### What PrivateLink Preserves and What It Changes

| Property | Preserved? | Notes |
|----------|-----------|-------|
| TLS/SNI | Yes | The TLS ClientHello SNI passes through unchanged |
| HTTP headers | Yes | All headers (including `WD-Venice-SNI`) are preserved |
| Source IP | **No** | Destination sees the NLB's IP, not the original caller's IP |
| TCP connection | **No** | PrivateLink terminates and re-establishes TCP (NAT) |
| Latency | ~1-2ms added | PrivateLink adds minimal latency within the same region |
| Bandwidth | High | PrivateLink supports up to 100 Gbps per endpoint |

### Why Source IP Changes

PrivateLink performs network address translation (NAT). The destination service sees the NLB's private IP as the source, not the original caller's IP. This means:
- IP-based allowlisting on the destination side won't work
- Use TLS mutual authentication (mTLS via Alpaca) or header-based auth instead
- Venice relies on OPA policies and linkage authorization, not IP filtering

---

## 8. Symmetry Between the Two Directions

The mechanism is identical in both directions, but the roles are flipped:

```
                        SUV → HS                    HS → SUV
                        ────────                    ────────
Caller:                 Galahad (SUV)               HS Service (EKS)
Caller's account:       SUV (844498511985)          HS (535002875351)
VPCE (client):          In SUV account              In HS account
VPCE ENI IP:            10.201.x.x (SUV VPC)       10.100.x.x (HS VPC)
Route53 record:         In SUV VPC (HS SNI)         In HS VPC (SUV SNI)
PrivateLink direction:  SUV → HS                    HS → SUV
VPCE Service (server):  In HS account               In SUV account
Destination:            HS Proxy (Envoy)            Galahad (SUV)
OPA policy allows:      SUV account → HS service    HS account → SUV service
```

Each direction is **independent**:
- Having SUV → HS does **not** automatically enable HS → SUV
- Each requires its own VPCE, Route53 record, and OPA policy
- They can exist independently (you can have one without the other)

### Visual Comparison

```
Direction 1 (SUV → HS):

  SUV VPC                              HS VPC
  ┌─────────┐   PrivateLink    ┌────────────────┐
  │ Galahad  │──→ VPCE ENI ═══════> VPCE Service │──→ HS Proxy
  └─────────┘   (SUV VPC)      │  (NLB → Envoy) │
                               └────────────────┘


Direction 2 (HS → SUV):

  HS VPC                               SUV VPC
  ┌───────────┐  PrivateLink    ┌────────────────┐
  │ HS Service │──→ VPCE ENI ═══════> VPCE Service │──→ Galahad
  └───────────┘   (HS VPC)      │  (NLB → SUV)   │
                                └────────────────┘
```

---

## 9. Venice Mesh Constraint

Venice enforces strict mesh isolation. All components (service, ingress, linkage) must be on the **same mesh**. SUVs are on the **Dev mesh**.

```
┌─────────────────────────────────────────────────────────────────┐
│                     Dev Mesh                                     │
│  API: https://dev.api.venice.inday.io/v1                        │
│                                                                  │
│  ┌─────────────┐  linkage   ┌──────────────────────────┐       │
│  │ SUV accounts │──────────>│ HS Dev Ingress Proxy     │       │
│  │ (appqa, km,  │           │ (shared-network, dev)    │       │
│  │  salesdemo)  │           └──────────────────────────┘       │
│  └─────────────┘                                                │
│                                                                  │
│  Also on Dev mesh: SVT, ENG, PERF environments                  │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│                   Prod/Cust Mesh                                 │
│  API: https://cust.api.venice.inday.io/v1                       │
│                                                                  │
│  ┌─────────────┐  linkage   ┌──────────────────────────┐       │
│  │ Scylla CUST  │──────────>│ HS Prod Ingress Proxy    │       │
│  │ (WD1, WD3,   │           │ (shared-network, prod)   │       │
│  │  WD5, IMPL)  │           └──────────────────────────┘       │
│  └─────────────┘                                                │
│                                                                  │
│  Also on Prod mesh: IMPO, DR environments                       │
└─────────────────────────────────────────────────────────────────┘

             ╳ ╳ ╳  No cross-mesh linkages  ╳ ╳ ╳
```

Attempting to create a cross-mesh linkage (e.g. SUV → HS Prod Proxy) fails at the Venice API level — the request is rejected, not just denied by policy.

**Implication:** SUVs can only reach HS services registered on the Dev mesh. They cannot reach the HS Prod or Preprod Ingress Proxies, and no production Scylla cluster can reach an SUV.

---

## 10. OPA Policy — Authorization Gate

Before Venice provisions the PrivateLink infrastructure, it checks OPA (Open Policy Agent) policies to determine if the linkage is authorized.

### What OPA Evaluates

```
┌──────────────────────────────────────────────────────────┐
│  Venice Linkage Request                                   │
│                                                           │
│  input.operation:          "create_linkage"               │
│  input.source_account_id:  "844498511985"  (SUV appqa)   │
│  input.destination_obj_id: "2f5b22..."     (HS Proxy)    │
│  input.roles:              [user's AD groups]            │
│                                                           │
│         ↓  OPA evaluates  ↓                              │
│                                                           │
│  policies/dev/linkages.rego:                              │
│    allow_operation if {                                   │
│      source_account_id in allowed_suv_accounts           │
│      destination_obj_id in allowed_hs_services           │
│      roles match allowed_groups                          │
│    }                                                      │
│                                                           │
│         ↓  Result  ↓                                     │
│                                                           │
│  allow = true  → Venice provisions PrivateLink + DNS      │
│  allow = false → 403 Forbidden, nothing is provisioned    │
└──────────────────────────────────────────────────────────┘
```

### OPA Policy Lifecycle in the Linkage Flow

```
  HS engineer                 OPA repo                 Venice API            AWS
  ──────────                 ────────                 ──────────           ─────
       │                        │                        │                  │
       │ 1. PR to add policy    │                        │                  │
       │───────────────────────>│                        │                  │
       │                        │                        │                  │
       │ 2. SecEng approves PR  │                        │                  │
       │   (#network-security-  │                        │                  │
       │    change-approvals)   │                        │                  │
       │<───────────────────────│                        │                  │
       │                        │                        │                  │
       │                        │ 3. Auto-merged         │                  │
       │                        │    (~5 min)            │                  │
       │                        │───────────────────────>│                  │
       │                        │  (policy deployed)     │                  │
       │                        │                        │                  │
       │                                                 │                  │
       │ 4. SUV team creates linkage via venice.sh       │                  │
       │                                                 │                  │
       │                        Venice evaluates OPA ────│                  │
       │                        policy → allow = true    │                  │
       │                                                 │                  │
       │                                                 │ 5. Provision     │
       │                                                 │    VPCE + DNS    │
       │                                                 │─────────────────>│
       │                                                 │                  │
       │                               6. Linkage active, traffic can flow  │
```

---

## 11. Component Inventory

### All Components Involved in SUV ↔ HS Venice Connectivity

| Component | Location | Purpose | Managed by |
|-----------|----------|---------|------------|
| **Venice Service (HS)** | Venice Dev mesh | Registered destination for HS Ingress Proxy | HS SRE |
| **Venice Service (SUV Galahad)** | Venice Dev mesh | Registered destination for SUV Galahad | SUV team |
| **Venice Ingress (SUV → HS)** | Per SUV AWS account | Source entry point for SUV → HS traffic | Venice (auto) |
| **Venice Ingress (HS → SUV)** | HS AWS account | Source entry point for HS → SUV traffic | Venice (auto) |
| **Venice Linkage (SUV → HS)** | Venice Dev mesh | Authorization: SUV account → HS Proxy service | SUV team (creates) |
| **Venice Linkage (HS → SUV)** | Venice Dev mesh | Authorization: HS account → SUV Galahad service | SUV team (creates) |
| **VPCE Service (HS)** | HS AWS account | PrivateLink "server" for HS Proxy | HS SRE |
| **VPCE Service (SUV)** | SUV AWS account | PrivateLink "server" for Galahad | SUV team |
| **VPCE (SUV → HS)** | SUV AWS account | PrivateLink "client" connecting to HS | Venice (auto) |
| **VPCE (HS → SUV)** | HS AWS account | PrivateLink "client" connecting to SUV | Venice (auto) |
| **Route53 (SUV VPC)** | SUV AWS account | Maps HS SNI → VPCE ENI IP | Venice (auto) / SUV team |
| **Route53 (HS VPC)** | HS AWS account | Maps SUV Galahad SNI → VPCE ENI IP | Venice (auto) |
| **OPA Policy (SUV → HS)** | `venice-api-opa-policies` | Authorizes SUV accounts → HS service | HS engineer |
| **OPA Policy (HS → SUV)** | `venice-api-opa-policies` | Authorizes HS account → SUV service | HS engineer |
| **CPS Config** | CPS Core on SUV | Tells Galahad which HS SNI to use | HS engineer |
| **Galahad** | SUV instance | API gateway, routes WD ↔ HS traffic | SUV team (infra), HS (CPS config) |

### Repository Ownership

| Repository | Owner | Role in Linkage |
|-----------|-------|-----------------|
| [venice-api-opa-policies](https://ghe.megaleo.com/INFServices/venice-api-opa-policies) | HS engineer (PR), SecEng (approval) | OPA policies authorizing linkages |
| [pipeline-cloud-snippets](https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets) | SUV team | `venice.sh` — creates linkages via Venice API |
| [suv-aws-private-deployment](https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment) | SUV team | Terraform: VPCE + Route53 in SUV accounts |

---

## 12. Failure Modes and Diagnostics

### Linkage Does Not Exist

**Symptom:** DNS resolution fails — the SNI does not resolve in the caller's VPC.

```bash
# From SUV (testing SUV → HS):
nslookup envoy-ingress-proxy-shared-network.dev.us-west-2.awswd
# Result: ** server can't find ... NXDOMAIN

# From HS pod (testing HS → SUV):
nslookup suv-galahad.dev.us-west-2.awswd
# Result: ** server can't find ... NXDOMAIN
```

**Cause:** No Venice linkage exists for this direction. Venice has not provisioned the Route53 record or VPCE.

**Fix:** File ENGENV Jira for Venice linkage creation.

### OPA Policy Missing

**Symptom:** SUV team's `venice.sh create fullLink` fails with HTTP 403 Forbidden.

```
Error: forbidden: linkage creation denied by policy
```

**Cause:** No OPA policy in `policies/dev/linkages.rego` authorizes this source account → destination service combination.

**Fix:** PR to `venice-api-opa-policies` adding the required policy. Get SecEng approval in `#network-security-change-approvals`.

### VPCE Endpoint in Error State

**Symptom:** DNS resolves, but TCP connection times out.

```bash
nc -z envoy-ingress-proxy-shared-network.dev.us-west-2.awswd 443
# Result: connection timed out
```

**Cause:** VPCE exists but the PrivateLink connection is in `rejected` or `failed` state. The VPC Endpoint Service may have a manual acceptance policy.

**Fix:** Check VPCE status in AWS Console (VPC → Endpoints). Contact the SUV team or HS SRE to accept the VPCE connection request.

### Route53 Record Stale or Wrong

**Symptom:** DNS resolves to a wrong or old IP, connections fail.

```bash
nslookup envoy-ingress-proxy-shared-network.dev.us-west-2.awswd
# Returns an IP that doesn't correspond to an active VPCE ENI
```

**Cause:** Route53 record was not updated after VPCE recreation. Can happen after infrastructure changes.

**Fix:** Verify the VPCE ENI IP in the AWS Console and compare with the Route53 record. Update if mismatched.

### CPS Cache Returns Old ServiceSNI

**Symptom:** Galahad routes to the wrong HS environment (e.g. old SNI).

**Cause:** Galahad caches CPS responses for ~24 hours.

**Fix:** `docker restart galahad` on the SUV.

### Cross-Mesh Linkage Attempt

**Symptom:** Venice API returns error when creating linkage.

```
Error: cannot create linkage across meshes
```

**Cause:** Attempting to link a Dev mesh service (SUV) to a Prod/Cust mesh service (or vice versa).

**Fix:** This is by design. SUVs can only link to services on the Dev mesh. Use IMPL/CUST Scylla clusters for Prod mesh testing.

---

## 13. References

| Resource | URL |
|----------|-----|
| SUV and Venice (architecture, scaling, Lambda lifecycle) | https://confluence.workday.com/display/DEVQA/SUV+and+Venice |
| SUV to Venice Service Connection Architecture | https://confluence.workday.com/display/DEVQA/SUV+to+Venice+Service+Connection+Architecture |
| How to establish Venice connections to SUV accounts | https://confluence.workday.com/display/DEVQA/How+to+establish+Venice+connections+to+SUV+accounts |
| Linkages to SUV Ark Prod Venice services | https://confluence.workday.com/display/TLE/Linkages+to+SUV+Ark+Prod+venice+services |
| Venice Service Mesh (meshes, linkages, Terraform) | https://confluence.workday.com/pages/viewpage.action?pageId=4316598477 |
| Venice connections to SUV accounts | https://confluence.workday.com/pages/viewpage.action?pageId=3640328964 |
| One-Service Integration: WD Egress to HiredScore | https://confluence.workday.com/pages/viewpage.action?pageId=4216752871 |
| SUV Venice connection JSM portal | https://jira2.workday.com/servicedesk/customer/portal/25?q=venice |
| SUV Venice JSM request form | https://jira2.workday.com/servicedesk/customer/portal/25/create/1745?q=venice |
| venice-api-opa-policies repo | https://ghe.megaleo.com/INFServices/venice-api-opa-policies |
| suv-aws-private-deployment repo | https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment |
| pipeline-cloud-snippets repo (venice.sh) | https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets |
| ENGENV-4157 (example SUV linkage ticket) | https://jira2.workday.com/browse/ENGENV-4157 |
| AWS PrivateLink documentation | https://docs.aws.amazon.com/vpc/latest/privatelink/ |
| Operational steps for SUV Venice connectivity | [venice-connectivity.md](venice-connectivity.md) |
| SUV tiers, confidence levels, mesh isolation | [suv-tiers-and-connectivity.md](suv-tiers-and-connectivity.md) |
