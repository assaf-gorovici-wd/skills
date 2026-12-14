# Venice, shared network, and PrivateLink (us-east-1)

Bundled excerpt for **envoy-ingress-proxy-oncaller**. **Canonical source:** [wd-reverse-proxy `DEVOPS_HANDOFF.md`](https://github.com/HiredScore/wd-reverse-proxy/blob/master/DEVOPS_HANDOFF.md) — section **Shared network and Venice (us-east-1 AZ topology)**. Prefer updating the repo handoff first, then sync this file.

---

### Shared network and Venice (us-east-1 AZ topology)

This section summarizes **shared-network** connectivity in **us-east-1**: **Venice** (ingress from Galahad to **wd-reverse-proxy**), **AZ** layout, and the separate **PrivateLink** path from **production / preprod** Envoy to **legacy one-service**. It aligns with Confluence **[Legacy connection to prod/preprod shared network](https://confluence.workday.com/pages/viewpage.action?pageId=4193923964)** (HSINFRA; **HSDEV-38858**).

#### Overview (HSDEV-38858)

The **legacy connection shared network** solution enables **cross-account** communication between **Production / Preprod** and the **Legacy** account using **AWS PrivateLink**. It bridges the **one-service** application in Legacy so workloads in shared network (including **Envoy** in prod/preprod) can reach WD-related flows via the proxy pattern documented on Confluence. **Venice** is the path **Galahad** uses to deliver traffic **into** **wd-reverse-proxy**; the **one-service** PrivateLink path is **outbound from Envoy** in the shared-network VPC toward Legacy.

#### Availability zones and subnets (us-east-1)

HiredScore infrastructure spans multiple AWS accounts; **availability zone** placement differs by account in the **shared network VPC** (us-east-1):

| Footprint | Availability zones (us-east-1) |
|-----------|--------------------------------|
| **Venice account** | 2, 4, 6 |
| **Legacy account** | 2, 4 |
| **Production / Preprod Kubernetes** | 1, 6 |
| **Shared network VPC** | Subnets across AZs required for cross-account connectivity |

**Sketch — Venice AZs vs HiredScore K8s AZs (logical AZ IDs in us-east-1):** “HiredScore” here means **Prod/Preprod Kubernetes** (where **Envoy** and cell workloads run). **Venice** is a separate account used for the **ingress** path from Galahad. **AZ 6** is the only AZ where **both** Venice and Prod/Preprod K8s have a footprint.

```text
Logical AZ ID:        1         2         4         6
                      |         |         |         |
Prod/Preprod K8s      ●         ·         ·         ●      ← HiredScore K8s / Envoy cells
Venice account        ·         ●         ●         ●      ← Galahad → wd-reverse-proxy ingress
Legacy account        ·         ●         ●         ·      ← one-service / PrivateLink provider

  ● = used by that footprint        · = not used (per network design)
```

```mermaid
flowchart LR
  subgraph sketch["Venice vs HiredScore K8s — us-east-1 logical AZs"]
    direction LR
    subgraph az1["AZ 1"]
      k1["K8s only"]
    end
    subgraph az2["AZ 2"]
      direction TB
      v2["Venice"]
      l2["Legacy"]
    end
    subgraph az4["AZ 4"]
      direction TB
      v4["Venice"]
      l4["Legacy"]
    end
    subgraph az6["AZ 6 overlap"]
      direction TB
      k6["K8s"]
      v6["Venice"]
    end
  end
```

**Overlap:** Only **AZ 6** carries both **Venice** and **Prod/Preprod K8s**. **AZ 1** is **K8s-only**; **AZs 2** and **4** are **Venice + Legacy** without Prod/Preprod K8s in this layout—so traffic between **K8s** (**1** / **6**) and **Venice/Legacy** (**2** / **4** / **6**) often **crosses AZs**.

**Additional private subnets (shared network VPC):** Two **extra private subnets** were added in **AZ 2** and **AZ 4** (us-east-1–only). They exist to:

1. **NLB deployment** — Network Load Balancers need subnets in **multiple AZs** for high availability.
2. **Cross-AZ connectivity** — Allow traffic from **K8s** (AZs **1** and **6**) to reach **Legacy** (AZs **2** and **4**).
3. **PrivateLink** — Support **VPC endpoint service** networking across the matching AZs.

#### Cross-AZ traffic patterns

Because **K8s** (AZs **1** and **6**) does not align with **Venice / Legacy** (AZs **2–4** and **6**), **cross-AZ** traffic is **normal**, not a misconfiguration:

- **Venice → Shared network → Legacy** flows across **AZs 2–4** where Venice/Legacy attach.
- **K8s → Shared network → Legacy** must traverse from **AZs 1–6** into **AZs 2–4** as needed.

When investigating latency or path oddities, start from this topology instead of assuming same-AZ routing.

#### PrivateLink: legacy one-service path

Applications in **Production / Preprod** VPCs (including **Envoy** in the shared-network cell) may call legacy **one-service** using **private DNS** names that resolve to **interface VPC endpoints** (PrivateLink **consumers**). Traffic is **private** (no internet transit): **VPC endpoint** → **endpoint service** (Legacy) → **NLB** → **ALB** → **Kubernetes pods**.

```mermaid
flowchart LR
  subgraph prod["Prod / Preprod"]
    E["Envoy / clients<br/>shared-network VPC"]
    DNS["Private DNS<br/>one-service-0000-us-east-1-*.omcomcom.com"]
    EP["VPC endpoint<br/>PrivateLink consumer"]
  end
  subgraph legacy["Legacy account"]
    SVC["VPC endpoint service<br/>PrivateLink provider"]
    NLB["Internal NLB"]
    ALB["ALB"]
    POD["Pods"]
  end
  E --> DNS
  DNS --> EP
  EP --> SVC
  SVC --> NLB
  NLB --> ALB
  ALB --> POD
```

#### Components (NLB, ALB, PrivateLink)

| Layer | Role |
|-------|------|
| **VPC endpoint (consumer)** | In **Production / Preprod** accounts; **interface** endpoint; **private DNS** enabled; placed in private subnets. References the **endpoint service** in Legacy. |
| **VPC endpoint service (provider)** | In **Legacy**; fronts the **NLB**; private DNS names per environment. **Terragrunt:** [`hiredscore/aws/us-east-1/applications/one-service/private-links`](https://github.com/HiredScore/terragrunt/tree/master/hiredscore/aws/us-east-1/applications/one-service/private-links). Module: [`modules/aws/private-link/endpoint-service/v1`](https://github.com/HiredScore/terragrunt/tree/master/modules/aws/private-link/endpoint-service/v1). |
| **NLB** | **Internal** NLB, **TCP 443**; forwards **as-is** to the **ALB** (no TLS termination on NLB). Created by **AWS Load Balancer Controller** from **Ingress** annotations (not standalone Terraform NLB modules). |
| **ALB** | **Kubernetes**-managed; **L7** routing (host/path) to services. **NLB** registers the **ALB** as a target (native ALB-as-target). |
| **Private DNS (per env)** | Examples: `one-service-0000-us-east-1-production.omcomcom.com`, `one-service-0000-us-east-1-preprod.omcomcom.com`. |

**NLB via Kubernetes (legacy Ingress):** The **NLB** is created by **ALB Controller** using annotations such as:

- `alb.ingress.kubernetes.io/enable-frontend-nlb: "true"`
- `alb.ingress.kubernetes.io/frontend-nlb-scheme: "internal"`
- `alb.ingress.kubernetes.io/frontend-nlb-healthcheck-port: "443"`
- `alb.ingress.kubernetes.io/frontend-nlb-healthcheck-protocol: "HTTPS"`
- `alb.ingress.kubernetes.io/frontend-nlb-healthcheck-path: "/"`
- `alb.ingress.kubernetes.io/frontend-nlb-healthcheck-success-codes: "404"` (see **NLB health checks (ALB target)** below)

**Ingress definition:** [`k8s_resources` — `applications/common/role/dplane/one-service-alb-legacy-application.yaml`](https://github.com/HiredScore/k8s_resources/blob/master/applications/common/role/dplane/one-service-alb-legacy-application.yaml).

**Endpoint service names (examples):** `one-service-production`, `one-service-preprod` — tied to **NLB ARNs** (from Kubernetes) in Terragrunt `endpoint_services` configuration. **Allowed principals** restrict which AWS accounts can create consuming endpoints (e.g. Production vs Preprod account roots).

**Consumer VPC endpoints:** Declared in **dplane** Terragrunt per region (example pattern: `aws/preprod/dplane/us-east-1/region.hcl` and the production equivalent) — **interface** endpoints, **private DNS**, subnets in each environment’s VPC.

#### Request flow: Envoy → one-service

1. **Client request** — **Envoy** in the **production / preprod** shared-network VPC initiates **HTTPS** to `https://one-service-0000-us-east-1-<production|preprod>.omcomcom.com` (or the active hostname for the environment).
2. **DNS** — **Private DNS** resolves to the **VPC endpoint** ENI addresses in that VPC.
3. **PrivateLink** — Traffic crosses the **endpoint service** tunnel; path stays **private**.
4. **NLB** — **TCP 443** forwarded to **ALB** target; see health checks below.
5. **ALB** — **HTTPS**, **L7** routing to the right **Kubernetes** service.
6. **Application** — Pods handle the request; response returns on the same path.

#### NLB health checks (ALB target)

The **NLB** health checks are **not** full **application** health checks — they only prove the **ALB** responds:

| Setting | Value |
|---------|--------|
| Protocol | **HTTPS** |
| Port | **443** (traffic port) |
| Matcher | **404** |
| Interval | 30s |
| Healthy threshold | 3 successes |
| Unhealthy threshold | 3 failures |
| Timeout | 10s |

**Why 404:** The **ALB** often returns **404** on the health check path when **host-based** routing has no matching rule; that still indicates the **ALB** is **alive**. **Host headers** cannot be set on **NLB** health checks, so the check hits the **default** rule.

**Implications:** Targets can show **healthy** while **backend pods** are **unhealthy**; limited **visibility** into real **service** health; **not** configurable away for **ALB**-type targets — a **design trade-off** for this **PrivateLink** layout.

#### Security

- **Endpoint service** access is restricted by **IAM allowed principals** (e.g. **Production** endpoint only from the **Production** account, **Preprod** only from **Preprod**).
- **NLB** is **internal** (VPC-private).

#### Infra and code locations

| What | Where |
|------|--------|
| **Kubernetes Ingress + NLB + ALB** | [`k8s_resources` — `one-service-alb-legacy-application.yaml`](https://github.com/HiredScore/k8s_resources/blob/master/applications/common/role/dplane/one-service-alb-legacy-application.yaml) |
| **VPC endpoint services (provider)** | [`terragrunt` — `hiredscore/aws/us-east-1/applications/one-service/private-links/terragrunt.hcl`](https://github.com/HiredScore/terragrunt/tree/master/hiredscore/aws/us-east-1/applications/one-service/private-links) |
| **VPC endpoints (consumer)** | Production / Preprod **dplane** — interface endpoints and private DNS typically wired from **us-east-1** **region** config (example: [preprod `aws/preprod/dplane/us-east-1/region.hcl`](https://github.com/HiredScore/terragrunt/blob/master/aws/preprod/dplane/us-east-1/region.hcl); mirror under **production** tree). |

**Terragrunt apply ordering (endpoint services):** Because of **DNS verification** for **private** service names, you may need to **apply endpoint services first**, then complete verification records — example pattern from runbooks:

```text
terragrunt apply -target 'aws_vpc_endpoint_service.endpoint_services["one-service-production"]'
terragrunt apply -target 'aws_vpc_endpoint_service.endpoint_services["one-service-preprod"]'
terragrunt apply
```

(Exact **target** addresses depend on the current module layout — confirm in **terragrunt** before running.)

#### Migration: Terraform NLB → Kubernetes NLB

**Before (Terraform):** **NLB** built with **`nlb-for-alb/v1`** (e.g. separate `nlb/production` / `nlb/preprod` **Terragrunt**), **ALB** discovered by **ARN**.

**After (Kubernetes):** PRs such as **terragrunt #627** and **k8s_resources #2052** moved **NLB** creation to **ALB Controller** from **Ingress** annotations; **Terragrunt** only references **NLB ARNs** for **endpoint services**. **Benefits:** single **Ingress** source of truth, fewer **Terraform** lines, **lifecycle** tied to the app.

| PR / area | Topic |
|-----------|--------|
| [terragrunt #613](https://github.com/HiredScore/terragrunt/pull/613/files) | HSDEV-38858 — legacy shared-network connection |
| [terragrunt #627](https://github.com/HiredScore/terragrunt/pull/627/files) | HSDEV-39127 — **NLB** creation via **Ingress** |
| [k8s_resources #2052](https://github.com/HiredScore/k8s_resources/pull/2052/files) | **ALB Controller** **NLB** annotations |

#### References

- **Confluence (canonical):** [Legacy connection to prod/preprod shared network](https://confluence.workday.com/pages/viewpage.action?pageId=4193923964)
- [AWS PrivateLink](https://docs.aws.amazon.com/vpc/latest/privatelink/)
- [NLB documentation](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/)
- [Register ALB as NLB target](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/target-group-register-targets.html#register-alb-as-target)
- [AWS Load Balancer Controller](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/)
