---
name: suv-assistance
scope: platform-cloud
description: Guides through creating, configuring, and using Workday SUVs (Single User Validation) with CPS Core, Alpaca, and Galahad. Use when creating an SUV, configuring SUV for CPS, SUV Launcher, Proteus SUV pools, Venice SUV connectivity, SUV confidence level, SUV tier classification, SUV environment constraints, OPA policy for SUV, PrivateLink SUV, integrating services with Workday SUV environments, Cloudflare SUV, prd.workdaysuv.com DNS, cloudflared SSH, FQDN SUV, SUV TLS errors via egress-proxy, CERTIFICATE_VERIFY_FAILED verify SAN list on workdaysuv.com, Cloudflare cert propagation lag, ssl.fail_verify_san on suv-dynamic-forward-proxy, SUV context persisted in Job MetaData by JobID, last-hop service re-injects x-suv-gateway-url header, Celery SQS Kafka producer includes SUV URL in payload, SUV lost callback debugging, SUV vs SVT dev routing.
---

# SUV Assistance

Guides through creating, configuring, and using Workday **Single User Validation (SUV)** environments — self-contained Workday stacks used for development and integration testing.

---

## Key Concepts

| Concept | Description |
|---------|-------------|
| **SUV** | Single-node Workday environment (AWS or GCP). Contains Galahad, CPS Core, tenant, and all WD services. |
| **Galahad** | WD API gateway running on the SUV. Handles all inbound/outbound routing. Runs as a Docker container. |
| **Proteus / SUV Launcher** | Tooling to create, pool, and manage SUVs. Pooled SUVs are pre-built for instant use. |
| **CPS Core** | Configuration Propagation System — Galahad uses it to resolve which HiredScore Proxy SNI to forward to. On SUV, config name is always `suv`. |
| **Alpaca** | Workday's internal Certificate Authority. Required for prod/preprod calls; not needed for local SUV API calls (use `authentication: ID 123` instead). |
| **suv-galahad** | Venice-registered name for the SUV Galahad virtual service (used when HS creates Venice linkages to the SUV). |
| **Cloudflare SUV** | New SUV type (account: `Cloudflare-aws`) where traffic routes through Cloudflare Tunnel instead of a public IP. DNS uses `i-<id>.prd.workdaysuv.com` format; SSH requires `cloudflared`. |
| **Enable FQDN** | Launcher checkbox that activates tenant-level Fully Qualified Domain Name routing on the SUV (`WD_FQDN_TENANT_URL_ENABLED=true`). Creates tenant-prefixed DNS entries like `super2.i-<id>.prd.workdaysuv.com` for multi-tenant URL routing (TRP). Requires a Cloudflare-account SUV. |
| **cloudflared** | Cloudflare's open-source tunnel daemon. Required on your laptop to SSH into Cloudflare SUVs — acts as a `ProxyCommand` so standard `ssh` commands work transparently. |

---

## Architecture: Traffic Flows

### Flow 1 — WD SUV (Galahad) → HiredScore Proxy (Egress from WD) — via Venice

```
WD Client → Galahad → [CPS lookup: name=suv] → ServiceSNI → Venice → HS Proxy → HS Cell ALB → Service Pods
```

1. Galahad receives a request from a WD client (tenant = e.g. `super`)
2. Galahad queries CPS: `GET /v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS`
3. CPS returns `serviceSNI` (the HiredScore Proxy hostname)
4. Galahad sets the `WD-Venice-SNI` header and forwards the request via Venice to the HS Proxy
5. HS Proxy routes to the correct Cell ALB and then to service pods

> **CPS name on SUV is always `suv`** — Galahad on SUV only looks up `name=suv`, no env/tenant hierarchy.

### Flow 2 — HiredScore → WD SUV Ingress (Egress from HS) — via Public Internet

```
HS Service → Public Internet (NAT IP allowlisted) → SUV Galahad (public endpoint) → WD API
```

SUV ingress from HiredScore uses the **public internet**, not Venice. This is an approved exception for Dev Tier:

1. HS services egress to the public internet via NAT gateway IPs from the Proxy VPC
2. Pipeline team allowlists those NAT IPs on the SUV gateway firewalls
3. Traffic reaches the SUV's public endpoint (`<instance-id>.workdaysuv.com`)
4. Galahad receives the request and routes to the WD API on the SUV

**Why not Venice for ingress?** Venice ingress to SUVs requires a per-SUV VPCE (Lambda-managed lifecycle), but AWS limits ~150–200 VPCE per account and the solution doesn't scale. Building a shared proxy would require ~3 months of engineering. The public internet path is security-approved for Dev Tier (Tier 3) — SUVs expose internal APIs on public endpoints (unlike production Scylla clusters).

See [references/suv-ingress-public-internet.md](references/suv-ingress-public-internet.md) for full details.

> **Production stays private** — this asymmetry (Venice egress, public ingress) is Dev Tier only. Production uses fully private Venice linkages in both directions.

### Flow 2 (Alternative) — HiredScore → WD SUV Ingress — via Venice (Limited)

```
HS Service → Venice Linkage (HS ingress → suv-galahad) → SUV Galahad → WD API
```

Venice-based ingress to SUVs exists but is limited to specific pools with Lambda-managed service registration. This path:

1. HS service calls the Galahad SNI (resolves via Venice linkage)
2. Venice routes through HS ingress → SUV Galahad
3. Galahad forwards to the requested WD API endpoint on the SUV
4. Requires Venice linkage from HS ingress to `suv-galahad` service (see [references/venice-connectivity.md](references/venice-connectivity.md))

> This is **not the recommended approach** for Dev Tier due to scaling constraints. Use the public internet flow (Flow 2) instead.

---

## Step 1: Create / Get an SUV

### Option A — Get a Pooled SUV (Faster)

1. Go to **SUV Launcher**: https://launcher.ark.gowday.com/app/#/pooled
2. Click **Get SUV**
3. Select **Trunk Prod** (confidence level)
4. Check **"Terminate instead of stop"**
5. Set stop time (max 10 hours)
6. Under **Add Services**, select **CPS-Core** (critical for HiredScore flows)
7. Note your SUV instance ID (e.g. `i-0ba8d9e52c11dcd48`)

### Option B — Launch a New SUV

1. Go to: https://launcher.ark.gowday.com/app/#/
2. Settings:
   - **Account Name:** see below — choose between `Cloudflare-aws (AWS)` (default, new) and `appqa (AWS)` (classic)
   - **Confidence Level:** Trunk Prod
   - **Tenant:** super
   - **Add Services:** CPS-Core
   - **Enable FQDN:** see below — leave unchecked unless you need multi-tenant FQDN routing
3. Click **Launch**

#### Account Name: Cloudflare-aws vs appqa

| Account | DNS format | SSH hostname | Notes |
|---------|-----------|------------|-------|
| **`Cloudflare-aws (AWS)`** (default) | `i-<id>.prd.workdaysuv.com` | `ssh-i-<id>.prd.workdaysuv.com` + `cloudflared` | No public IP — all traffic via Cloudflare Tunnel |
| **`appqa (AWS)`** | `i-<id>.workdaysuv.com` | `i-<id>.workdaysuv.com` direct | Classic — direct public IP |

For HiredScore integration testing, **either works**. Use `appqa` to avoid installing `cloudflared`.

#### Enable FQDN checkbox

Activates tenant-level FQDN routing (`WD_FQDN_TENANT_URL_ENABLED=true`). Creates tenant-prefixed DNS records like `super2.i-<id>.prd.workdaysuv.com` for Workday TRP testing. **Leave unchecked for standard HiredScore SUV testing.**

#### Cloudflare SUV: SSH setup (first-time, end-to-end)

SSH into Cloudflare SUVs requires `cloudflared` (Cloudflare WAF blocks raw TCP/22) **and** an SSH public key registered with Workday. Follow these four steps in order — replace `<id_rsa>` with whichever private key file you want to use (e.g. `id_rsa`, `id_rsa_workday`).

##### Step 1 — Register your SSH public key with Workday

Open a ticket via the Workday SUV guide and upload the **public** key (`~/.ssh/<id_rsa>.pub`):

- [Getting SSH access to an SUV](https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv)

This is what allows `root@<suv>` to accept your key during `publickey` auth. Without it, `cloudflared` will tunnel successfully but the SUV's `sshd` will reject the key (`Permission denied (publickey)`).

##### Step 2 — Install `cloudflared`

```bash
brew install cloudflared   # macOS
# Other OS: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
```

##### Step 3 — Load your private key into the SSH agent (Keychain-backed)

```bash
ssh-add --apple-use-keychain ~/.ssh/<id_rsa>
# Enter the passphrase once — cached in macOS Keychain across reboots.

ssh-add -l   # verify the key is loaded
```

> If you skip this and your key has a passphrase, `ssh` will prompt mid-handshake and pressing Enter sends an empty passphrase → `Permission denied`.

##### Step 4 — Add a Cloudflare-SUV block to `~/.ssh/config`

```
Host ssh-*.prd.workdaysuv.com
  ProxyCommand /opt/homebrew/bin/cloudflared access ssh --hostname %h
  User root
  IdentityFile ~/.ssh/<id_rsa>
  IdentitiesOnly yes
  ForwardAgent yes
```

Notes:
- `IdentityFile` + `IdentitiesOnly yes` pin the exact key the SUV expects and stop SSH from offering other keys first (which can trip MaxAuthTries lockouts).
- Place this block **before** any broader `*.workdaysuv.com` block in `~/.ssh/config` — first match wins for `ProxyCommand`.
- On Intel macOS, `cloudflared` is at `/usr/local/bin/cloudflared` instead of `/opt/homebrew/bin/cloudflared`. Check with `which cloudflared`.

##### Verify

```bash
ssh -vv ssh-<instance-id>.prd.workdaysuv.com
# Expect: "Executing proxy command: exec /opt/homebrew/bin/cloudflared access ssh ..."
# Then:   "Authenticated to ... using publickey"
```

Then SSH as normal (with optional CPS tunnel):

```bash
ssh -L 17060:localhost:17060 ssh-<instance-id>.prd.workdaysuv.com
```

See [references/cloudflare-suv.md](references/cloudflare-suv.md) for full details: DNS zones, FQDN payload properties, Enable FQDN, and account comparison.

### Access Credentials

| Field | Value |
|-------|-------|
| Default username | `superuser` |
| Password | Get from SUV Launcher → "My SUVs" → Password Key action |
| SSH user | `root` |
| SSH hostname (classic / appqa) | `<instance-id>.workdaysuv.com` |
| SSH hostname (Cloudflare-aws) | `ssh-<instance-id>.prd.workdaysuv.com` (requires `cloudflared` — see above) |

### Prerequisites

- Join AD group **`SUV.AppQA.Users`** via [ServiceNow](https://workday.service-now.com/servicehub/?id=sc_cat_item&sys_id=f4bf6e0ddb24c010b89d7e88f496192f)
- Register your SSH public key with Workday — see [Getting SSH access to an SUV](https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv) (preferred). Legacy path: [ServiceNow LDAP key upload](https://workday.service-now.com/servicehub/?id=sc_cat_item&sys_id=8dc810ea133d4b40eedf56022244b0e4)
- Full first-time SSH setup (key registration → `cloudflared` → `ssh-add` → `~/.ssh/config`) is in **Step 1 → "Cloudflare SUV: SSH setup (first-time, end-to-end)"** above

See [references/launcher-access.md](references/launcher-access.md) for long-running SUV approval process, Proteus pools, and SUV lifecycle management.

---

## Step 2: CPS Configuration on SUV

Galahad caches CPS responses (TTL ~24h). **After any CPS change, restart Galahad.**

### SSH Tunnel to CPS Core

```bash
# Port 17060 = CPS Core on the SUV

# Classic SUV (appqa account — direct SSH)
ssh -A -L 17060:localhost:17060 root@<instance-id>.workdaysuv.com

# Cloudflare SUV (cloudflare-aws account — requires cloudflared in ~/.ssh/config)
ssh -L 17060:localhost:17060 ssh-<instance-id>.prd.workdaysuv.com

# Swagger UI (great for exploration)
open http://localhost:17060/swagger-ui.html
```

> See "Cloudflare SUV: DNS Format and SSH Access" in Step 1 for `cloudflared` setup.

### Auth on SUV

On SUV, use `authentication: ID 123` — no Alpaca token required for local calls.

### Create HIREDSCORE-INGRESS Config (SUV tier)

#### Quick path — bundled script

For the common case (namespace + `suv` config + Galahad restart), copy the bundled script onto the SUV and run it. The canonical script lives in the **`cps-configuration`** skill: [`../cps-configuration/scripts/init-cps-suv.sh`](../cps-configuration/scripts/init-cps-suv.sh).

```bash
# From the hs-ai-knowledge repo root — copy the script to the SUV
SCRIPT=skills/platform-cloud/cps-configuration/scripts/init-cps-suv.sh
scp "$SCRIPT" ssh-<instance-id>.prd.workdaysuv.com:/tmp/

# SSH in and run it
ssh ssh-<instance-id>.prd.workdaysuv.com
chmod +x /tmp/init-cps-suv.sh
/tmp/init-cps-suv.sh
```

The script is idempotent and:
1. Verifies CPS Core is reachable at `localhost:17060`
2. Verifies the `HiredscoreProxyTenantMappingConfiguration` schema is deployed
3. Creates the `HIREDSCORE-INGRESS` namespace if missing
4. Creates (or prompts to overwrite) the `suv` config with `ServiceSNI=https://envoy-ingress-proxy-shared-network.dev.us-west-2.awswd`
5. Verifies the write
6. Restarts the Galahad container so cached CPS responses are dropped

> **Note on ServiceSNI scheme:** the script uses `https://` prefix because on SUV (no full Venice mesh), Galahad does not auto-prepend the scheme. In prod/preprod (Venice mesh) the hostname-only form is correct.

#### Manual path — raw `curl`

If you prefer to run the steps by hand or need to customize the payload:

```bash
# 1. Ensure namespace exists
curl -s 'http://localhost:17060/v1/namespaces' -H 'authentication: ID 123' | jq '.[] | select(.name=="HIREDSCORE-INGRESS")'

# If missing, create it:
curl -s -X POST 'http://localhost:17060/v1/namespaces' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '{"name":"HIREDSCORE-INGRESS"}'

# 2. Create the SUV config (name MUST be "suv" — that's what Galahad looks up)
curl -s -X POST 'http://localhost:17060/v1/configs?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "references": {},
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS",
    "properties": {
      "ApplicationDisplayName": "HiredScore",
      "WdEnvironmentName": "suv",
      "ServiceSNI": "envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"
    }
  }]'
```

> `ServiceSNI` must be the hostname only (no `https://`). Use the HS Dev Proxy SNI for dev testing.

### Read / Verify Config

```bash
# Get the suv config
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123' | jq

# Verify schema is deployed
curl -s 'http://localhost:17060/v1/types' -H 'authentication: ID 123' | grep HiredscoreProxyTenantMappingConfiguration
```

### Delete Config

```bash
curl -s -X DELETE \
  'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'
```

---

## Step 3: Galahad Docker Operations

Galahad runs as a Docker container on the SUV. SSH in as `root` first.

### View Logs

```bash
# Tail last 200 lines + follow
docker logs galahad --tail 200 -f

# CPS Core logs
docker logs cps-core --tail 200 -f

# Find container name if different
docker ps | grep -E 'galahad|cps'
```

### Restart Galahad (after CPS changes)

```bash
docker restart galahad
```

> **Always restart Galahad after CPS changes** — it caches responses for ~24h.

### Verify Galahad is Healthy

```bash
# Check container status
docker ps | grep galahad

# Watch startup log
docker logs galahad --tail 50 -f
# Look for "Galahad Ready" in the output
```

See [references/docker-operations.md](references/docker-operations.md) for deploying custom Galahad images, updating service.properties, and advanced debugging.

---

## Step 4: Alpaca Setup on SUV

Alpaca is **not required for local CPS calls** (use `authentication: ID 123`).

Alpaca IS required when:
- Your service on the SUV makes outbound calls to production/preprod Workday services using Workday auth
- Cross-environment calls requiring mTLS

For HiredScore → SUV flows using the HS Dev Proxy SNI, Alpaca is handled by the Dovah Sidecar on the HS side (not on the SUV itself).

For CPS calls from the HS service (via Venice to CPS SVT), the Dovah Sidecar provides Alpaca JWT. See the `cps-configuration` skill for details.

---

## Step 5: Venice Connectivity for SUV

SUV Galahad is registered on the **Dev Venice mesh** by a Lambda when the SUV starts (Venice-enabled pools only). Key facts:

| | |
|---|---|
| SUV Venice service name | `suv-galahad-<service-id>` |
| SUV SNI registered in Venice | `<instance-id>.workdaysuv.com` |
| Dev mesh API | `https://dev.api.venice.inday.io/v1` |
| Scaling constraint | ~150–200 VPCE per AWS account — only specific pools have Venice ingress |

- **WD SUV → HS Proxy:** Already wired — SUV AWS accounts have existing Venice linkage to `envoy-ingress-proxy-shared-network.dev.us-west-2.awswd`. Set `ServiceSNI` in the CPS `suv` config.
- **HS → WD SUV:** Dev Tier uses the public internet with NAT IP allowlisting (not Venice). See [references/suv-ingress-public-internet.md](references/suv-ingress-public-internet.md).

See [references/venice-connectivity.md](references/venice-connectivity.md) for: Venice API token setup, full query examples, Venice service object fields, OPA policy process, and connecting your service to SUV.

---

## Step 6: Non-Local IP Issue

Galahad on the SUV uses the internal SUV IP (e.g. `10.201.70.29`) for service discovery — not `localhost`. When you SSH tunnel using only `localhost`, some connections may fail.

**Quick fix:**

```bash
# On the SUV, find its internal IP
hostname -I
# e.g. 10.201.70.29
```

Then set up the SSH tunnel with both `localhost` forwarding AND reverse tunnel:

```bash
ssh -A \
  -L 17060:localhost:17060 \    # CPS Core
  -R 11710:127.0.0.1:11710 \   # Galahad reverse (HS → SUV)
  root@<instance-id>.workdaysuv.com
```

For advanced packet filtering workaround (macOS `pfctl`), see [references/non-local-ip.md](references/non-local-ip.md).

---

## Step 7: Testing Requests via Galahad

Once CPS is configured and Galahad is restarted, test the full round-trip:

```bash
# From inside the SUV (Galahad port 11710)
curl -D - \
  -H "Authorization: ID <token>" \
  -H "x-tenant: super" \
  -H "hs-servicename: service0" \
  http://localhost:11710/hiredscore/helloxxx

# From outside SUV (if SSH tunnel is set up)
curl -D - \
  -H "x-tenant: super" \
  -H "hs-servicename: service0" \
  http://localhost:11710/hiredscore/helloxxx
```

> Port `11710` is standard Galahad. On Scylla/On-Prem it may be `11730`.

---

## Tenant Definition on SUV

| Field | Value |
|-------|-------|
| Default tenant | `super` |
| Default user | `superuser` |
| CPS lookup key | `suv` (fixed — no env/tenant hierarchy on SUV tier) |
| WdEnvironmentName in CPS | `suv` |

**Galahad SUV CPS lookup:** Always `name=suv` — never `<env>-<tenant>`.

If you need to test with a specific tenant over SUV, the CPS `suv` config applies to all tenants on that SUV. You can override by creating a separate CPS config with the tenant name, but typically one `suv` config is used for all testing.

### Tenant Collision and Alias Mapping

All SUVs share the default tenant name `super`. When multiple SUVs send traffic to HiredScore, HS cannot distinguish which SUV a request originated from — this creates a **tenant collision** for return routing.

**Solution:** Create a unique lookup alias by appending the SUV gateway URL (instance ID) to the tenant name:

```
super-<instance-id>
# Example: super-i-0ba8d9e52c11dcd48
```

Both the tenant name and the SUV gateway URL/instance ID must be propagated to HS for reliable lookups. See [references/suv-ingress-public-internet.md](references/suv-ingress-public-internet.md) for details.

---

## SUV Environment Constraints

| Constraint | Summary |
|---|---|
| **Infrastructure tier** | Always Tier 3 (dev/test) — never customer data, regardless of confidence level |
| **Venice mesh** | Dev mesh only — cannot link to Prod/IMPL Scylla clusters (cross-mesh impossible) |
| **Confidence escalation** | Cannot escalate (e.g. Internal → Prod on same SUV is rejected); downgrade is allowed |

**What to use for each scenario:**
- Dev/integration testing with HS → SUV (Tier 3, Dev mesh)
- Feature testing at Prod confidence → Trunk Prod SUV (still Tier 3)
- IMPL-like testing → Scylla IMPL clusters (Tier 0)

See [references/suv-tiers-and-connectivity.md](references/suv-tiers-and-connectivity.md) for full tier breakdown, Venice mesh isolation details, TenantConfidenceLevel validator errors, and SUV AWS account IDs.

---

## Connecting Your Service to SUV via Venice

If your service is already registered in Venice and you want SUVs to reach it, see [references/venice-connectivity.md](references/venice-connectivity.md) for the full process.

**Summary — SUV → Your Service (your service is on Venice):**

1. File a Jira at the [SUV JSM portal](https://jira2.workday.com/servicedesk/customer/portal/25?q=venice) with your service's Venice SNI and service name/ID
2. Add an OPA policy in [venice-api-opa-policies](https://ghe.megaleo.com/INFServices/venice-api-opa-policies) allowing the SUV accounts to link to your service
3. SUV team creates Venice ingress + linkage and Terraform changes (VPCE, Route53) in their repos
4. Verify from an SUV: `nc -z <your-service-sni> 443`

**You change:** OPA policies. **SUV team changes:** `pipeline-cloud-snippets` (Venice linkage), `suv-aws-private-deployment` (Terraform/DNS).

---

## Jira Tickets at Each Step

| Step | Ticket Type | Where |
|------|-------------|-------|
| Request Venice connection from HS to SUV | ENGENV ticket via JSM portal | https://jira2.workday.com/servicedesk/customer/portal/25?q=venice |
| Long-running SUV approval (>10 hours) | PIPELINE TASK, component: "Architecture - SUV" | #suvchat Slack + JIRA |
| Add HiredScore to CPS allowlist (if 401 with Alpaca) | PR to cps-core repo or clone EC-14497 | Bitbucket / Jira |

**Example Venice ticket:** [ENGENV-4157](https://jira2.workday.com/browse/ENGENV-4157) — SUV linkage to HS Ingress Proxy dev.

---

## Troubleshooting

| Issue | Likely Cause | Fix |
|-------|--------------|-----|
| `Connection reset by peer` on SSH (100.64.x.x) | Cloudflare SUV — direct SSH blocked | Install `cloudflared`, add `ProxyCommand` to `~/.ssh/config`, use `ssh-<id>.prd.workdaysuv.com` |
| `Permission denied (publickey,gssapi-keyex,gssapi-with-mic)` on Cloudflare SUV (cloudflared tunnel works, key offered but rejected, or passphrase prompt skipped) | Public key not registered with Workday, OR private key not loaded into the agent (passphrase prompt → empty passphrase → giveup), OR wrong key offered first | Register pubkey via [Getting SSH access to an SUV](https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv); `ssh-add --apple-use-keychain ~/.ssh/<id_rsa>`; pin the right key with `IdentityFile` + `IdentitiesOnly yes` (see Step 1 SSH setup) |
| Galahad returns old routing / wrong SNI | CPS cache not cleared | `docker restart galahad` after CPS update |
| `404` on CPS query | Config missing or wrong namespace/name | Confirm namespace `HIREDSCORE-INGRESS`, name `suv` |
| `Unknown configuration type` | Schema not deployed | Check `/v1/types` for `HiredscoreProxyTenantMappingConfiguration` |
| `401 Unauthorized` from CPS on SUV | Wrong auth header | Use `authentication: ID 123` (not a JWT) on SUV |
| SSH tunnel disconnects / flaky | Long-lived SSH sessions | Use `ServerAliveInterval 60` in `~/.ssh/config` |
| Venice linkage refused | Missing OPA policy | File ENGENV ticket; OPA policy must allow HS→SUV accounts |
| `Connection refused` to port 11710 | Galahad not running | `docker ps | grep galahad`; `docker start galahad` |
| Galahad routes to wrong HS region | Wrong `ServiceSNI` in CPS | Update CPS `suv` config with correct HS SNI |
| Non-localhost IP traffic fails | SUV uses internal IP | See [references/non-local-ip.md](references/non-local-ip.md) |
| `ForbiddenError` creating Venice linkage | OPA policy missing for SUV account | Contact #network-security-change-approvals or ENGENV ticket |
| `CERTIFICATE_VERIFY_FAILED: verify SAN list` from egress-proxy on HS → SUV | Cloudflare PoP serving a stale/other-tenant cert for `*.prd.workdaysuv.com` (propagation lag) | See "HS → SUV TLS errors via egress-proxy" below |
| SUV-originated request never produces a callback on the SUV (no error anywhere) | Either Job MetaData doesn't have `x-suv-gateway-url` for the JobID (first HS service didn't persist), or the last-hop service didn't re-inject the header on its egress call, or a Celery / SQS / Kafka producer didn't put the SUV URL in the task payload → egress falls back to SVT routing (`wd5-svt`) silently | Check the egress access log first: `proxy-cluster-id` should be `suv-dynamic-forward-proxy`. If it's `wd5-svt`, walk the chain: Job MetaData → last-hop service → producer payload. See "SUV context is persisted in Job MetaData" below. |

---

## SUV context is persisted in Job MetaData (services read by JobID)

> **The SUV gateway URL is stored in Job MetaData**, keyed by JobID. Every HS service already has the JobID in its process context, so any service that needs to call back to Workday can read `x-suv-gateway-url` from Job MetaData on demand — no chain-wide HTTP header forwarding is required between intermediate services. The service that ultimately makes the egress call to Workday is responsible for injecting the header on **its own outbound** request to the egress proxy.

### How the value lands in Job MetaData

1. The ingress proxy stamps `x-suv-gateway-url` on the request when `x-forwarded-server` contains `workdaysuv.com` (dev only).
2. The first HS service that processes the inbound request reads the header and **persists it into Job MetaData** alongside the rest of the job context. JobID is the key.
3. From then on, **any** service that touches this job — synchronous HTTP callee, Celery worker, SQS / Kafka consumer — can fetch the SUV URL by looking up Job MetaData with the JobID it already carries.

This eliminates the need for every intermediate service to forward `x-suv-gateway-url` on its outbound HTTP calls. The header only needs to be re-injected at the **last hop**: the service that actually calls the egress proxy with `wd-tenant`.

### Service responsibilities (HTTP services)

| # | Responsibility | Detail |
|---|---|---|
| 1 | First service to receive an SUV-stamped request | Persist `x-suv-gateway-url` into Job MetaData under the request's JobID. |
| 2 | Any service making a callback to Workday | Read `x-suv-gateway-url` from Job MetaData (using the JobID already in process context) and add it to the outbound HTTP request to the egress proxy alongside `wd-tenant`. |
| 3 | All other services | No action required — they don't need to forward the header on every outbound call. |
| 4 | If Job MetaData has no `x-suv-gateway-url` | Do nothing. Normal SVT routing applies (no-op in preprod/prod). |

### Service responsibilities (Celery / SQS / Kafka producers)

Async transports don't carry the JobID in the same way as HTTP request context, so the producer must explicitly hand over the SUV context to the consumer:

| Transport | What the producer does | What the consumer does |
|---|---|---|
| **Celery** (Redis / RabbitMQ) | Include SUV URL as a field in the task arguments / metadata. | Extract from task payload; persist into the consumer-side Job MetaData (or use directly when making the outbound HTTP call to WD). |
| **SQS / Kafka** | Include SUV URL in the message body or attributes. | Extract on receive; same pattern as Celery. |

This is **not** a generic HTTP-header propagation requirement — it's a producer-side responsibility specifically for broker-based message handoffs, because brokers don't carry HTTP context.

### Recommended pattern: middleware / interceptor

For the HTTP egress side, the simplest implementation is a small HTTP-client interceptor that, when the request target is the egress proxy (or carries `wd-tenant`), reads the SUV URL from Job MetaData (via the current JobID) and stamps the `x-suv-gateway-url` header automatically. Services don't need to handle it per endpoint.

### Dev-vs-non-dev safety

Implementation can be **unconditional** — no env checks needed:

- The ingress proxy only sets `x-suv-gateway-url` when `config.environment == "dev"`, so Job MetaData simply won't contain it outside dev.
- The egress proxy's `suv-dynamic-forward-proxy` cluster only renders when `envoy.suvRouting.enabled: true` (dev only). Even if a stray header arrived in prod, there's no DFP cluster for it to route to.

### SUV vs. SVT — dev only has two origins

Both arrive at the dev ingress proxy and both have `wd-tenant`. The difference is whether the SUV URL is recorded in Job MetaData.

| Origin | What it is | Egress routing | How identified |
|---|---|---|---|
| **SVT** (System Verification Test) | Shared, stable Workday dev environment | Static cluster (default `wd5-svt`) — Galahad `galahad.svt-int.eng.pdx.wd` | No `x-suv-gateway-url` in Job MetaData; default egress routing |
| **SUV** (Single User Validation) | Ephemeral, per-engineer Workday instance | `suv-dynamic-forward-proxy` cluster via DFP — dynamically-resolved SUV hostname | `x-suv-gateway-url` recorded in Job MetaData; last-hop service re-injects it on the egress call |

### "Lost SUV callback" debugging

If an SUV-originated request never produces a callback on the SUV (no error anywhere), check in order:

1. **Was `x-suv-gateway-url` persisted into Job MetaData** for the originating JobID? (If no — the first HS service in the chain didn't write it.)
2. **Did the last-hop service re-inject the header** on the outbound egress call? (Verify by checking the egress access log — `proxy-cluster-id` should be `suv-dynamic-forward-proxy`, not `wd5-svt`.)
3. **For Celery / SQS / Kafka chains** — did the producer include the SUV URL in the task / message payload? Without it, the consumer-side Job MetaData won't have it.

---

## HS → SUV TLS errors via egress-proxy (Cloudflare cert propagation)

**Applies to:** HS → WD SUV Ingress flow (Flow 2) routed through `wd-gateway-proxy` egress-proxy in dev. SUV hostnames `i-<id>.prd.workdaysuv.com` are anycast-fronted by Cloudflare with per-SUV Let's Encrypt certs.

### Symptom

End-user (curl through egress-proxy NLB) gets a 503 with this body:

```
upstream connect error or disconnect/reset before headers. reset reason: remote connection failure,
transport failure reason: TLS_error:|268435581:SSL routines:OPENSSL_internal:CERTIFICATE_VERIFY_FAILED:
verify cert failed: verify SAN list,
  expected SANs:    [i-xxxxxxx.prd.workdaysuv.com]
  certificate SANs: [i-yyyyy.prd.workdaysuv.com]:TLS_error_end
```

Note: **two different SUV instance IDs** in `expected SANs` (the one you asked for) vs. `certificate SANs` (the cert Cloudflare returned). Egress-proxy access log shows `response_flags: UF`, `upstream_host: 104.18.x.x:443` (Cloudflare anycast), `bytes_received: 0`.

The failure is **intermittent** — the same `curl --resolve` against a specific Cloudflare IP from inside the pod works fine and returns the correct cert; only some IPs are bad.

### Root cause

Cloudflare's per-SUV cert (Advanced Certificate Manager / SSL for SaaS) propagates to global PoPs over **minutes**, not instantly. During that window:

- DNS for `i-<id>.prd.workdaysuv.com` returns ~3–5 Cloudflare anycast IPs.
- Some PoPs already have the new cert → handshake succeeds.
- Other PoPs still serve their **default tenant cert** (a different SUV) → cert SAN does not match `:authority` → Envoy's `auto_san_validation` correctly rejects the connection.

The egress-proxy's `suv-dynamic-forward-proxy` cluster requires `auto_sni: true` + `auto_san_validation: true` for the multi-tenant Cloudflare endpoint (see `k8s_resources/infra-references/egress-proxy/AGENTS.md` "SUV TLS"). Those settings are working **correctly** by refusing traffic over a mismatched cert — the bug is upstream at Cloudflare.

### How to confirm it's this, not something else

From a laptop on VPN with `kubectl` access:

```bash
# 1. Port-forward the Envoy admin port of one egress-proxy pod
NS=<egress-proxy-namespace>
POD=$(kubectl -n $NS get pod -l app=egress-proxy -o jsonpath='{.items[0].metadata.name}')
kubectl -n $NS port-forward $POD 9901:9901

# 2. In another terminal — distinctive smoking gun is fail_verify_san >> handshake
curl -s localhost:9901/stats | grep -E \
  'cluster\.suv-dynamic-forward-proxy\.(ssl\.handshake|ssl\.fail_verify_san|upstream_cx_connect_fail)'
# Healthy:  fail_verify_san = 0 (or stable), handshake increases with traffic
# Cert lag: fail_verify_san increments at ~3–4× the handshake rate

# 3. Confirm auto_sni / auto_san_validation are in the running config (rule out a deploy regression)
curl -s localhost:9901/config_dump \
  | grep -B1 -A40 '"name": "suv-dynamic-forward-proxy"' \
  | grep -iE 'auto_sni|auto_san|upstream_http_protocol'
# Expect both `auto_sni: true` and `auto_san_validation: true`

# 4. From the same laptop — confirm Cloudflare is serving wrong certs from some PoPs
SUV=i-<your-suv-id>.prd.workdaysuv.com
for ip in $(dig +short $SUV); do
  echo "=== $ip ==="
  echo | openssl s_client -connect ${ip}:443 -servername $SUV 2>/dev/null \
    | openssl x509 -noout -subject -ext subjectAltName 2>/dev/null
done
# If different IPs return different SANs / a SAN that isn't your SUV → confirmed
```

### Resolution

| Owner | Action |
|---|---|
| **You / requester** | Wait 5–15 minutes. Cloudflare propagation typically completes within that window; Envoy's DNS cache (`hostTtl: 300s`, `dnsRefreshRate: 30s`) re-resolves and drops the bad PoPs. |
| **Egress-proxy on-call** | Confirm `auto_sni: true` is in the running config (rule out a missed rollout). If it is, this is not our bug. |
| **Workday SUV team** | If recurring or impacting customer-facing testing, file a Jira at the [SUV JSM portal](https://jira2.workday.com/servicedesk/customer/portal/25?q=venice) with: the SUV instance ID, screenshots of `ssl.fail_verify_san` growing, and timestamps. Ask them to pre-warm Cloudflare cert propagation before announcing the SUV as ready. |

### Why we keep `auto_san_validation: true` even though it produces 503s

Disabling it would let Envoy forward HS service traffic over a TLS connection terminated to **someone else's SUV cert**. That's a confidentiality bug. The 503 is the correct, safe behavior. The fix belongs at Cloudflare / SUV provisioning, not in our Envoy config.

### Related context

- Egress-proxy SUV TLS config (`auto_sni` / `auto_san_validation`): `k8s_resources/infra-references/egress-proxy/AGENTS.md` ("SUV TLS — `auto_sni` / `auto_san_validation`")
- WASM analyzer SUV detection that sets `:authority`: `wd-gateway-proxy/.claude/skills/uc-03-suv-dev-traffic-routing/SKILL.md`
- This is **distinct** from the SUV TLS bug that prompted the `auto_sni` fix — that bug was a missing config (every request failed). This one is a Cloudflare-side lag (some requests fail, some succeed, recovers on its own).

---

## References

| Resource | URL |
|----------|-----|
| SUV Launcher (pooled) | https://launcher.ark.gowday.com/app/#/pooled |
| SUV Launcher (custom) | https://launcher.ark.gowday.com/app/#/ |
| Guidelines in Accessing Cloudflare SUV | https://confluence.workday.com/pages/viewpage.action?pageId=4167012294 |
| SUV Cloudflare Tunnel and DNS Management | https://confluence.workday.com/pages/viewpage.action?pageId=3947627011 |
| FQDN SUVs User Guidelines | https://confluence.workday.com/pages/viewpage.action?pageId=4328377356 |
| Why Cloudflare WAF for SUV? | https://confluence.workday.com/pages/viewpage.action?pageId=4216915584 |
| How to connect to Cloudflare SUVs via SSH | https://confluence.workday.com/pages/viewpage.action?pageId=4388016531 |
| Getting SSH access to an SUV (register your public key) | https://confluence.workday.com/portal/epxen/suv/suv-guides/getting-ssh-access-to-an-suv |
| cloudflared downloads (non-macOS) | https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/ |
| SUV Venice connection JSM portal | https://jira2.workday.com/servicedesk/customer/portal/25?q=venice |
| SUV Support Charter | https://confluence.workday.com/pages/viewpage.action?pageId=3963344506 |
| Setting up an SUV | https://confluence.workday.com/pages/viewpage.action?pageId=1332544771 |
| Venice connections to SUV | https://confluence.workday.com/pages/viewpage.action?pageId=3640328964 |
| WD Egress to HiredScore | https://confluence.workday.com/pages/viewpage.action?pageId=4216752871 |
| Deploying Galahad to SUV | https://confluence.workday.com/pages/viewpage.action?pageId=1357299704 |
| Proxy Galahad with Local IPs | https://confluence.workday.com/pages/viewpage.action?pageId=4292260446 |
| Venice Service Mesh (meshes, linkages) | https://confluence.workday.com/pages/viewpage.action?pageId=4316598477 |
| Confidence Level Persistence | https://confluence.workday.com/pages/viewpage.action?pageId=4188709977 |
| QA Feature Release Testing Guidelines | https://confluence.workday.com/pages/viewpage.action?pageId=1039525585 |
| WCPMLC PROD/IMPL/SBOX SUVs | https://confluence.workday.com/pages/viewpage.action?pageId=1510026641 |
| SUV and Venice (architecture, scaling) | https://confluence.workday.com/display/DEVQA/SUV+and+Venice |
| SUV to Venice Service Connection Architecture | https://confluence.workday.com/display/DEVQA/SUV+to+Venice+Service+Connection+Architecture |
| How to establish Venice connections to SUV accounts | https://confluence.workday.com/display/DEVQA/How+to+establish+Venice+connections+to+SUV+accounts |
| Linkages to SUV Ark Prod Venice services | https://confluence.workday.com/display/TLE/Linkages+to+SUV+Ark+Prod+venice+services |
| SUV Venice JSM request form | https://jira2.workday.com/servicedesk/customer/portal/25/create/1745?q=venice |
| venice-api-opa-policies repo | https://ghe.megaleo.com/INFServices/venice-api-opa-policies |
| suv-aws-private-deployment repo | https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment |
| pipeline-cloud-snippets repo (venice.sh) | https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets |
| CPS Configuration skill | see `cps-configuration` skill |
| Venice Linkage skill | see `venice-linkage` skill |
| Dovah Sidecar skill | see `dovah-sidecar` skill |

**Detailed references:**
- [references/cloudflare-suv.md](references/cloudflare-suv.md) — Cloudflare SUV DNS zones, SSH setup, FQDN payload properties
- [references/suv-ingress-public-internet.md](references/suv-ingress-public-internet.md) — SUV ingress via public internet (Dev Tier), tenant alias mapping, security rationale
- [references/launcher-access.md](references/launcher-access.md) — SUV creation, Proteus pools, long-running SUVs
- [references/docker-operations.md](references/docker-operations.md) — Galahad Docker ops, custom images, service.properties
- [references/venice-connectivity.md](references/venice-connectivity.md) — Full Venice connectivity flow, OPA policies, Jira process, connecting your service to SUV
- [references/non-local-ip.md](references/non-local-ip.md) — Non-local IP issue and SSH tunnel / pfctl workaround
- [references/suv-tiers-and-connectivity.md](references/suv-tiers-and-connectivity.md) — Tiers, confidence levels, Venice mesh isolation, environment constraints
- [references/venice-linkage-architecture.md](references/venice-linkage-architecture.md) — Venice linkage architecture, PrivateLink mechanics, DNS resolution, sequence diagrams, failure modes
