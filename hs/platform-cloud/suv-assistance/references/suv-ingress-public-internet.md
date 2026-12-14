# SUV Ingress via Public Internet (Dev Tier)

HiredScore → SUV ingress for Dev Tier uses the **public internet** with IP allowlisting, not Venice. This is an approved security exception for lower-tier environments. Production remains fully private via Venice.

---

## Why Not Venice for SUV Ingress?

Venice ingress to SUVs has fundamental scaling constraints:

| Constraint | Detail |
|-----------|--------|
| **Per-SUV VPCE** | Each SUV that exposes Galahad on Venice gets its own VPC Endpoint — a Lambda manages the lifecycle (register on start, deregister on terminate) |
| **AWS VPCE limit** | ~150–200 VPCE per account; not enough for many concurrent SUVs |
| **No shared proxy** | Unlike Scylla clusters (Istio multiplexes hundreds of services behind one VPCE), SUVs have no equivalent proxy |
| **Engineering cost** | Building a shared SUV proxy was estimated at ~3 months and historically rejected by the Pipeline/Venice teams |
| **Region constraint** | Venice Dev exists only in us-west-2; SUVs in other regions cannot participate |

The public internet path avoids all of these constraints while being security-appropriate for Dev Tier (Tier 3) infrastructure.

---

## Architecture

```
HS Service Pods
    │
    ▼
NAT Gateway (Proxy VPC)
    │  Static NAT IPs (allowlisted by Pipeline team)
    ▼
Public Internet
    │
    ▼
SUV Gateway (public endpoint, Pipeline-managed firewall)
    │  IP allowlist check
    ▼
SUV Instance (<instance-id>.workdaysuv.com)
    │
    ▼
Galahad (:11710) → WD API
```

### Key Properties

- **Unidirectional exception** — only the HS→SUV direction uses public internet; the SUV→HS direction continues to use Venice (private, existing linkages)
- **Dev Tier only** — production environments use fully private Venice linkages in both directions
- **IP-based security** — Pipeline team allowlists specific NAT IPs on SUV gateways; no open inbound access
- **Public DNS** — SUV endpoints use `.workdaysuv.com` which is publicly resolvable (unlike Venice SNIs that resolve only inside a VPC via private Route53 zones)

---

## Asymmetry: SUV Egress vs Ingress

| Direction | Method | Network | Security Model |
|-----------|--------|---------|----------------|
| SUV → HS (Galahad calls HiredScore) | Venice | Private (PrivateLink) | OPA policies + Venice linkage authorization |
| HS → SUV (HiredScore calls Galahad) | **Public internet** | Public (NAT IP allowlist) | IP allowlisting on SUV gateway firewall |

This asymmetry is deliberate:
- **SUV egress** (to HS) works through Venice because the HS Ingress Proxy already has linkages for all SUV accounts, and the traffic pattern is well-established
- **SUV ingress** (from HS) uses public internet because Venice ingress per-SUV doesn't scale, and SUVs are Tier 3 (dev/test) with public endpoints already accessible

---

## Setup Steps

### 1. Get NAT IPs from the Proxy VPC

Identify the static NAT gateway IPs that HS services use to egress to the public internet from the Dev Tier Proxy VPC.

### 2. Submit Allowlist Request to Pipeline Team

The Pipeline team manages SUV gateway firewalls. Submit a request to allowlist the NAT IPs:

- Contact: Stephen (Pipeline team, Dublin)
- Slack: `#devenv-venice-suv` or `#suvchat`
- Include: NAT IPs, purpose, environment (Dev Tier)

### 3. Configure Cluster Egress

Ensure the Dev Tier cluster/networking allows services to egress to the public internet for SUV ingress traffic. The services need to reach `*.workdaysuv.com` endpoints on port 443.

### 4. Verify Connectivity

```bash
# From an HS service pod (or a pod with internet egress)
curl -vk https://<instance-id>.workdaysuv.com:443/
# Success: connected to <instance-id>.workdaysuv.com port 443
```

---

## Tenant Collision and Alias Mapping

### The Problem

All SUVs use the default tenant `super`. When multiple SUVs send traffic to HiredScore (via Venice egress), or when HS needs to route back to a specific SUV, the shared tenant name creates a collision — HS cannot distinguish which SUV a request came from.

### The Solution: Lookup Aliases

Create a unique lookup alias by appending the SUV gateway URL (instance ID) to the tenant name:

```
super-<instance-id>
```

**Example:**
```
super-i-0ba8d9e52c11dcd48
```

### Required Metadata

For this to work, the following metadata must be propagated:
- Tenant name (e.g. `super`)
- SUV gateway URL / instance ID (e.g. `i-0ba8d9e52c11dcd48`)

The alias format allows HS to uniquely identify each SUV and route traffic correctly, even when multiple SUVs share the same tenant name.

---

## Security Rationale

| Aspect | Dev Tier (SUV) | Production (Scylla) |
|--------|---------------|---------------------|
| Infrastructure tier | Tier 3 (dev/test) | Tier 0 (customer data) |
| Internal API exposure | Accessible on public endpoint | Not publicly accessible |
| Network path | Public internet (approved exception) | Private only (Venice/PrivateLink) |
| Security controls | IP allowlisting on gateway | OPA policies, mTLS (Alpaca), Venice linkage auth |
| Customer data | Never — SUVs don't handle customer data | Yes — full PEC audit scope |

Using public internet for SUV ingress is approved because:
- SUVs are **Tier 3** — no customer data, no PEC audit scope
- Internal APIs are already accessible on public SUV endpoints (developer workflows rely on this)
- IP allowlisting provides sufficient access control for dev/test traffic
- Developer workflows remain unchanged — no extra VPN or tunnel required

---

## Long-Term Considerations

For identical networking paths across all tiers, the Pipeline and Venice teams could explore:
- Onboarding SUVs to Venice with a shared proxy (multiplexing many SUVs behind one VPCE)
- A proxy-based routing solution using TLS SNI for SUV selection

Historically this was rejected due to the ~3 months engineering cost. The Pipeline team contact is Stephen (Dublin). Slack channels: `#devenv-venice-suv`, `#ipe-venice-support`.

---

## References

| Resource | URL |
|----------|-----|
| SUV and Venice (scaling constraints) | https://confluence.workday.com/display/DEVQA/SUV+and+Venice |
| SUV to Venice Service Connection Architecture | https://confluence.workday.com/display/DEVQA/SUV+to+Venice+Service+Connection+Architecture |
| How to establish Venice connections to SUV accounts | https://confluence.workday.com/display/DEVQA/How+to+establish+Venice+connections+to+SUV+accounts |
| SUV Venice JSM portal | https://jira2.workday.com/servicedesk/customer/portal/25?q=venice |
| Venice linkage architecture (PrivateLink, DNS) | [venice-linkage-architecture.md](venice-linkage-architecture.md) |
| Venice connectivity flows (OPA, queries) | [venice-connectivity.md](venice-connectivity.md) |
| SUV tiers and mesh isolation | [suv-tiers-and-connectivity.md](suv-tiers-and-connectivity.md) |
