# SUV Environment Constraints — Tiers, Confidence Levels, and Venice Mesh

This reference covers the three independent classification systems that govern what SUVs can and cannot do, and how they interact.

---

## 1. Infrastructure Tiers (AWS Security Standard)

Workday classifies all AWS/GCP accounts into tiers based on whether they handle customer data.

| Tier | Criteria | Examples |
|------|----------|----------|
| Tier 0 | Accounts that process, store, transmit customer data (PEC audit scope) | Scylla CUST, Workday Extend CUST, Peakon, WMC, Benchmarking (DaaS) |
| Tier 1 | Customer-facing services, no customer data | Workday Website, Education, Community |
| Tier 2 | Internal business services | Confluence, Jira, AD |
| Tier 3 | Development, testing, proof of concepts | SUV accounts, dev pipelines, test instances |

SUVs are **always Tier 3** — they never handle customer data and lack Tier 0 security requirements (CMK encryption, PEC audit scope, authenticated vulnerability scanning).

Source: [AWS Security Standard - Tier 0, Tier 1 and Tier 2](https://confluence.workday.com/pages/viewpage.action?pageId=750411190) and [Tier 3](https://confluence.workday.com/pages/viewpage.action?pageId=750411262) (InfoSec space).

---

## 2. Confidence Levels (Software Feature Gating)

Confidence level controls **which features and toggles are active** on a tenant. It is a software-level concept, independent of infrastructure tier.

| Confidence Level | What it means | SUV support |
|-----------------|---------------|-------------|
| Internal | All features enabled, including unreleased | Trunk Internal SUV |
| Preview | Features that passed Internal testing | Trunk Preview SUV |
| Production | Features shipped to customers | Trunk Prod SUV |

SUV Launcher offers all three: **Trunk Internal**, **Trunk Preview**, **Trunk Prod**. Running a Trunk Prod SUV is standard Workday QA practice — the [QA Guidelines](https://confluence.workday.com/pages/viewpage.action?pageId=1039525585) explicitly instruct teams to "Spin up a Trunk Prod SUV" for Production Testing.

A Trunk Prod SUV runs Production-confidence features **on Tier 3 infrastructure** — it simulates what customers see without actually being production infrastructure.

### TenantConfidenceLevel Validator

The Workday platform enforces a guard against **escalating** a loaded tenant's confidence level on a running SUV. This is validated by `TenantConfidenceLevel.validateStoredTenantConfidenceLevel`.

| Scenario | Result |
|----------|--------|
| Launch Trunk Prod SUV from scratch | Works normally |
| Launch Trunk Internal SUV, then change tenant CL to Prod | **Rejected** — tenant load fails |
| Launch Trunk Prod SUV, then change tenant CL to Internal | Allowed |

When escalation is attempted, the system rejects with:

```
SEVERE  TenantConfidenceLevel:260
  Loading a tenant with previous confidence: Internal, and now: Prod
SEVERE  TenantLoad...LoadSchedulingTask:901
  Failed to schedule tenant load operation for 'oms':
  com.workday.exceptions.ProcessingException:
  Loading a tenant with previous confidence: Internal, and now: Prod
```

This was tested on both SoloORS and 2-ORS SUVs. In both cases, the tenant was NOT allowed to load, and tenant import also failed.

Source: [Confidence Level Persistence and Confidence Level vs. Tenant Load](https://confluence.workday.com/pages/viewpage.action?pageId=4188709977)

### WCPMLC PROD/IMPL/SBOX Exception

Certain WCP MLC teams have special Proteus pool configurations that set environment IDs like `WD_OMS_WCPMLC_ENVIRONMENT_ID=PROD`. These SUVs simulate PROD-like behavior but:

- Require special Proteus API configuration (`set_extra_payload` endpoint)
- Require PDX Alpaca (`WD_DOCKER_ALPACA=false`)
- Require larger instances (r5d.4xlarge)
- Require a PIPELINE Jira ticket (component: "Pipeline Pooling - User Requests")
- Still run on **Tier 3 infrastructure** and the **Dev Venice mesh**

Source: [How to create WCPMLC PROD/IMPL/SBOX SUVs in proteus pool](https://confluence.workday.com/pages/viewpage.action?pageId=1510026641) (DEVQA space)

---

## 3. Venice Mesh Isolation (Network Boundary)

Venice is Workday's internal service mesh (built on HashiCorp Consul). It enforces strict mesh separation — linkages can only be created within the same mesh.

### Mesh Mapping

| Mesh | API Base URL | Environments |
|------|-------------|--------------|
| **Dev** | `https://dev.api.venice.inday.io/v1` | All SUV pools, SVT, ENG, PERF |
| **Prod/Cust** | `https://cust.api.venice.inday.io/v1` | WD1/WD3/WD5 Prod + DR, IMPO, IMPL |

### The Rule

> "Linkages can only be created within the same mesh (prod-to-prod or dev-to-dev, never cross-mesh). An ingress in prod and a service in dev cannot be linked."

Source: [Venice Service Mesh: Terraform, Linkages & Virtual Services](https://confluence.workday.com/pages/viewpage.action?pageId=4316598477) (INT space)

### What This Means for SUVs

- SUVs can link to other Dev mesh services (HiredScore Dev Proxy, SVT environments, ENG)
- SUVs **cannot** link to Prod mesh services (Scylla CUST/IMPL clusters, WD Prod)
- No service on the Prod mesh can directly reach an SUV
- This is enforced at the Venice API level — the request will fail, not just be denied by policy

### Venice Ingress Scaling Limitation

SUV Galahad exposure on Venice uses a **per-SUV model**: each SUV that registers its Galahad on Venice gets its own VPC Endpoint. This does not scale because:

| Constraint | Detail |
|-----------|--------|
| **VPCE limit** | AWS allows ~150–200 VPC Endpoints per account |
| **Churn** | SUVs are ephemeral — they spin up and down constantly |
| **Current capacity** | Venice Dev infra handles ~2K concurrent services, but churn is limited to ~150/day |
| **No shared proxy** | Unlike Scylla (which uses Istio to multiplex hundreds of services behind one VPCE), each SUV gets its own |

The ideal solution would be a shared reverse proxy that multiplexes many SUVs behind a single VPCE, routing by TLS SNI. This requires ~3 months of engineering and would need to handle the lifecycle of SUVs appearing and disappearing dynamically. As of now, only specific Proteus pools (e.g. `wcpdev`) have Venice ingress enabled via a Lambda-based lifecycle manager.

Source: [SUV and Venice](https://confluence.workday.com/display/DEVQA/SUV+and+Venice) (DEVQA space)

### SUV AWS Accounts on the Dev Mesh

All SUV accounts are registered on the Dev mesh:

| Pool Name | AWS Account | Description |
|-----------|-------------|-------------|
| appqa ("prod") | `844498511985` | Main pool — SUVs engineers get from the launcher |
| dev | `608515572852` | SUV team's dev pool (testing their own pipeline) |
| staging | `588169308524` | SUV team's staging pool |
| integration | `909970334954` | Integration testing pool |
| km | `167183066539` | Knowledge Management pool |
| salesdemo | `875256635915` | Sales demo pool |
| wcpmlc | `302317853626` | WCP MLC special pool |

GCP Projects: `wd-engenv-suvongcp-prod`, `wd-engenv-suvongcp-staging`, `wd-epx-suvgcpmr-prod`, `wd-epx-suvgcpmr-staging`

Source: [How to establish Venice connections to SUV accounts](https://confluence.workday.com/pages/viewpage.action?pageId=3640328964) (DEVQA space)

---

## 4. Putting It All Together

### What You Want → What To Use

| Goal | Environment | Tier | Mesh |
|------|-------------|------|------|
| Dev/integration testing with HiredScore | SUV | Tier 3 | Dev |
| Feature testing at Prod confidence level | Trunk Prod SUV | Tier 3 | Dev |
| IMPL-like testing with customer config | Scylla IMPL clusters (WD501-IMPL, etc.) | Tier 0 | Prod/Cust |
| Production validation | Scylla CUST clusters (WD501-PROD, etc.) | Tier 0 | Prod/Cust |

### Can I Connect an SUV to Production/IMPL?

**No.** Three independent systems prevent this:

1. **Venice mesh isolation** — SUVs are on Dev mesh, Prod/IMPL are on Cust mesh. Cross-mesh linkages are impossible.
2. **TenantConfidenceLevel validator** — even if you could network to IMPL, you can't escalate a loaded Internal tenant to Prod in-place on an SUV.
3. **Infrastructure tier** — SUV accounts lack Tier 0 security controls (CMK, PEC audit, vuln scanning). They are not approved for customer data.

### Can I Run Production-Confidence Code on an SUV?

**Yes.** Launch a **Trunk Prod** SUV from the launcher. This runs Production-confidence features on Tier 3 dev infrastructure. This is standard QA practice for verifying features before release.

---

## 5. References

| Resource | URL |
|----------|-----|
| AWS Security Standard - Tier 0/1/2 | https://confluence.workday.com/pages/viewpage.action?pageId=750411190 |
| AWS Security Standard - Tier 3 | https://confluence.workday.com/pages/viewpage.action?pageId=750411262 |
| Confidence Level Persistence | https://confluence.workday.com/pages/viewpage.action?pageId=4188709977 |
| WCPMLC PROD/IMPL/SBOX SUVs | https://confluence.workday.com/pages/viewpage.action?pageId=1510026641 |
| Venice Service Mesh (linkages, meshes) | https://confluence.workday.com/pages/viewpage.action?pageId=4316598477 |
| Venice connections to SUV accounts | https://confluence.workday.com/pages/viewpage.action?pageId=3640328964 |
| SUV and Venice (architecture, scaling) | https://confluence.workday.com/display/DEVQA/SUV+and+Venice |
| SUV to Venice Service Connection Architecture | https://confluence.workday.com/display/DEVQA/SUV+to+Venice+Service+Connection+Architecture |
| How to establish Venice connections to SUV accounts | https://confluence.workday.com/display/DEVQA/How+to+establish+Venice+connections+to+SUV+accounts |
| Linkages to SUV Ark Prod Venice services | https://confluence.workday.com/display/TLE/Linkages+to+SUV+Ark+Prod+venice+services |
| SUV Support Charter | https://confluence.workday.com/pages/viewpage.action?pageId=3963344506 |
| QA Feature Release Testing Guidelines | https://confluence.workday.com/pages/viewpage.action?pageId=1039525585 |
