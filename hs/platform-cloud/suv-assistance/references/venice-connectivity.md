# Venice Connectivity for SUV

SUV Venice connectivity involves two separate flows. Both may be needed depending on the testing scenario.

---

## Overview of Flows

```
Flow 1 (HS → WD SUV):   HS Service → HS Venice Ingress → suv-galahad → WD API
Flow 2 (WD SUV → HS):   WD Client → Galahad → CPS(suv config) → Venice → HS Proxy → HS Service
```

---

## Flow 1: HS → WD SUV (Egress from HiredScore into Workday)

HiredScore services call Workday APIs via the SUV Galahad. This requires a Venice linkage from the HS ingress to the `suv-galahad` virtual service.

### SUV Galahad Venice Registration (Lambda Lifecycle)

SUV pools that support Venice ingress use a **Lambda function** to automatically manage the Venice service lifecycle:

1. **SUV starts** → Lambda calls `POST /v1/services` to register Galahad with SNI = `<instance-id>.workdaysuv.com`
2. **Venice provisions** a VPC Endpoint Service (backed by NLB → SUV instance), status transitions: `requested` → `provisioning` → `ready`
3. **SUV terminates** → Lambda calls `DELETE /v1/services/<id>`, status transitions to `deleting`

Each SUV gets its own service registration, name, and VPCE:

```json
{
  "id": "51e73e0ba32f413a80400523d28cca27",
  "status": "ready",
  "name": "suv-galahad-51e73e0ba32f413a80400523d28cca27",
  "sni": "i-0a2b34691b2044e55.workdaysuv.com",
  "vpce": "com.amazonaws.vpce.us-west-2.vpce-svc-03dc1cddefa1f0779:443",
  "addresses": ["vpce-0e1ffead0d3383757-qykl4gb6.vpce-svc-03dc1cddefa1f0779.us-west-2.vpce.amazonaws.com:443"],
  "provider": "AWS",
  "datacenter": "usw2-ipc-0"
}
```

| Field | Meaning |
|-------|---------|
| `name` | Venice appends the service ID to the base name `suv-galahad` for uniqueness |
| `sni` | The SUV's hostname (`<instance-id>.workdaysuv.com`) — Venice uses this during TLS handshake |
| `vpce` | AWS VPC Endpoint Service ID — one per SUV (the scaling bottleneck) |
| `status` | `ready` = active SUV; `deleting` = SUV terminated, Lambda cleaning up |

**Only specific Proteus pools have this Lambda integration** — primarily the `wcpdev` pool. Not all SUVs expose Galahad on Venice. This is because each service consumes a VPC Endpoint (~150–200 limit per AWS account).

Additional Venice service names for Ark pools:
- `prod-ark-suv-api-vs-5ae85d674a5c469699922e19efaca656` (Ark/prod, on Cust mesh)
- On SUV, Galahad listens on port `11710`

### Step-by-Step: Create Venice Linkage (HS → SUV)

**1. File a Jira ticket via the SUV team's JSM portal:**

URL: https://jira2.workday.com/servicedesk/customer/portal/25?q=venice

The request must include:
- Service SNI (what HS wants to connect to on the SUV)
- Your AWS account ID (HS dev/prod account)
- Purpose / Jira ticket reference

Example ticket: [ENGENV-4157](https://jira2.workday.com/browse/ENGENV-4157)

**2. SUV team creates the Venice ingress + linkage** in the SUV AWS/GCP accounts for your service.

**3. SUV team runs** (conceptually, from their `venice.sh` helper):
```bash
# From SUV pipeline-cloud-snippets/VeniceHelpers
./venice.sh create fullLink <your-service-name> -p AWS -s <your-service-id> -a 844498511985  # appqa
./venice.sh create fullLink <your-service-name> -p AWS -s <your-service-id> -a 167183066539  # km
# ... for each SUV AWS account
```

**4. SUV team provides VPCE** — update your DNS/Route53 accordingly.

**5. Verify connectivity from SUV:**
```bash
# SSH to SUV
ssh root@<instance-id>.workdaysuv.com

# Test connectivity to HS service
telnet <your-service-sni> 443
# Or
nc -z <your-service-sni> 443
```

### SUV AWS Account IDs (for OPA Policies)

When the SUV team creates linkages to HS services, the OPA policies on the HS side must allow these accounts:

| Pool | AWS Account |
|------|------------|
| appqa | `844498511985` |
| km | `167183066539` |
| salesdemo | `875256635915` |
| workday pipeline test | `588169308524` |
| wcpmlc | `302317853626` |
| cloud services integration test | `909970334954` |

GCP Projects:
- `wd-engenv-suvongcp-prod`
- `wd-engenv-suvongcp-staging`
- `wd-epx-suvgcpmr-prod`
- `wd-epx-suvgcpmr-staging`

---

## Flow 2: WD SUV → HiredScore Proxy (Egress from Workday)

Galahad on the SUV needs to reach the HS Ingress Proxy via Venice. This is the "WD calls HS" flow.

### Pre-Existing Linkages

The HS Ingress Proxy dev Venice service already has linkages established for **all SUV AWS and GCP accounts**:

| SUV Pool | Status |
|----------|--------|
| suv prod (AWS) | ✅ linked |
| suv dev (AWS) | ✅ linked |
| suv staging (AWS) | ✅ linked |
| suv integration (AWS) | ✅ linked |
| km (AWS) | ✅ linked |
| salesdemo (AWS) | ✅ linked |
| wcpmlc (AWS) | ✅ linked |
| wd-engenv-suvongcp-prod (GCP) | ✅ linked |
| wd-engenv-suvongcp-staging (GCP) | ✅ linked |
| wd-epx-suvgcpmr-prod (GCP) | ✅ linked |
| wd-epx-suvgcpmr-staging (GCP) | ✅ linked |

This means: **you do NOT need to create a new Venice linkage for the WD→HS direction** — the HS Ingress Proxy service is already reachable from all SUV pools.

### HS Ingress Proxy Venice Service (Dev)

```json
{
  "id": "2f5b225049764e7da90c2a2d255068f2",
  "name": "hs-ingr-prx-dev-shared-network-2f5b225049764e7da90c2a2d255068f2",
  "sni": "envoy-ingress-proxy-shared-network.dev.us-west-2.awswd",
  "vpce": "com.amazonaws.vpce.us-west-2.vpce-svc-0aee06051efa2556e:443",
  "tags": {
    "environment": "dev",
    "cell": "shared-network",
    "organization": "hiredscore"
  }
}
```

### CPS Configuration Required

For Galahad (on SUV) to route to HS, the CPS `suv` config must be set with the correct `ServiceSNI`:

```bash
# The ServiceSNI should point to the HS Proxy SNI
# Dev: envoy-ingress-proxy-shared-network.dev.us-west-2.awswd
# Preprod US: envoy-ingress-proxy-shared-network.preprod.virtual.us-east-1.awswd
# Prod US: envoy-ingress-proxy-shared-network.production.virtual.us-east-1.awswd
# Preprod EU: envoy-ingress-proxy-shared-network.preprod.virtual.eu-central-1.awswd
# Prod EU: envoy-ingress-proxy-shared-network.production.virtual.eu-central-1.awswd
```

---

## OPA Policy for HS → SUV Direction

If HS needs to create Venice linkages to a new SUV service (not already covered), add an OPA policy in:
**Repo:** https://ghe.megaleo.com/INFServices/venice-api-opa-policies

```rego
# Allow HS dev to connect to SUV service
allow_operation if {
    input.roles[_] == data.auth.common.allowed_groups[_]
    input.operation in ["create_linkage", "delete_linkage"]
    input.resource.meta.source.data.tags.environment == "dev"
    input.resource.meta.source.data.tags.organization == "hiredscore"
    input.resource.meta.source.data.tags.cell == "shared-network"
    input.destination_obj_id in ["<suv-service-id>"]
}
```

Alternatively, by source AWS account:
```rego
allow_operation if {
    input.roles[_] in data.auth.common.allowed_groups
    input.operation in ["create_linkage", "delete_linkage"]
    input.source_account_id in ["535002875351"]  # HS dev AWS account
    input.destination_obj_id in ["<suv-service-id>"]
}
```

**PR process:**
1. Install OPA v0.68 exactly (`opa version`)
2. `make format && make test && make check_format`
3. Open PR → request review from SRE → post in `#network-security-change-approvals`
4. After SecEng approval, auto-merged within 5 minutes

---

## Venice Meshes for SUV

SUV environments run on the **Dev mesh** (same as ENG/SVT):

| Mesh | API Base URL | SUV Environments |
|------|-------------|-----------------|
| Dev | `https://dev.api.venice.inday.io/v1` | All SUV pools, SVT, ENG |
| Cust/Prod | `https://cust.api.venice.inday.io/v1` | WD prod/impl |

> SUV → HS Proxy linkages use the **dev mesh** (HS dev ingress + SUV accounts).

---

## Get Venice API Token (Dev Mesh)

SUVs are on the Dev Venice mesh. Get a token from AWS Secrets Manager:

```bash
# Option A — HS dev-dplane profile (recommended for HS engineers)
export BEARER_TOKEN=$(aws secretsmanager get-secret-value \
  --profile dev-dplane --region us-west-2 \
  --secret-id common/venice/api-token \
  --query SecretString --output text | jq -r '.token')

# Option B — SUV team's secret path (also works for Dev mesh)
export BEARER_TOKEN=$(aws secretsmanager get-secret-value \
  --profile dev --region us-west-2 \
  --secret-id veniceToken | jq -r .SecretString | jq -r .veniceToken)

export VENICE_TOKEN=$BEARER_TOKEN
```

> The token is stored by an ArgoWF cron that authenticates to WD Vault. Set both `BEARER_TOKEN` (for curl) and `VENICE_TOKEN` (for Terraform/Terragrunt).

---

## Query Venice API for SUV Services

### Find SUV Galahad Services

Each active SUV with Venice ingress has its own service. Query by name prefix:

```bash
# Find all suv-galahad services
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?name=suv-galahad" | jq

# Filter only active (ready) SUV services
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?name=suv-galahad" \
  | jq '[.[] | select(.status == "ready")]'

# Look up a specific SUV by its instance ID (appears in the SNI field)
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?name=suv-galahad" \
  | jq '.[] | select(.sni | contains("i-0a2b34691b2044e55"))'
```

### Dump All Dev Services and Search

```bash
# Dump all dev services to a local file
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/services | jq > dev_services.out

# Find all SUV-related services
grep -i "suv" dev_services.out

# Filter by SUV AWS account IDs
grep -B5 -A5 "844498511985\|608515572852\|588169308524\|909970334954" dev_services.out
```

### Find the HS Ingress Proxy Service

```bash
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=envoy-ingress-proxy-shared-network.dev.us-west-2.awswd" | jq
```

### Check Existing Linkages

```bash
# Linkages from the HS Dev ingress (filter for SUV-related)
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?source=iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b" \
  | jq '[.[] | select(.name | test("suv"; "i"))]'

# Linkage by name
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?name=ptspa-prod-to-prod-suv-api" | jq

# Check linkages from a specific SUV ingress
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/ingresses" | jq > dev_ingresses.out
grep -i "suv" dev_ingresses.out
```

---

## Full Jira Process for Venice Connectivity

### When HS Needs to Connect to an SUV Service

| Step | Action | Owner | Notes |
|------|--------|-------|-------|
| 1 | File ENGENV Jira via JSM portal | HS Engineer | Include service SNI, HS AWS account, purpose |
| 2 | SUV team creates Venice service (if new) | SUV DevOps | Provides service ID |
| 3 | SUV team creates Venice ingress + linkage | SUV DevOps | Per all SUV AWS/GCP accounts |
| 4 | HS adds OPA policy (if needed) | HS Engineer | PR to venice-api-opa-policies |
| 5 | OPA PR approved | SecEng | Post in #network-security-change-approvals |
| 6 | SUV team updates Route53/DNS | SUV DevOps | VPCE endpoint → SNI |
| 7 | Verify: `nc -z <sni> 443` from SUV | HS Engineer | Confirm and comment on ticket |

### When SUV Needs to Connect to HS (CPS config only)

For the WD→HS direction, no Venice ticket is needed — linkages already exist. Just:

| Step | Action |
|------|--------|
| 1 | SSH tunnel to CPS on SUV |
| 2 | Create/update CPS `suv` config with correct `ServiceSNI` |
| 3 | Restart Galahad |
| 4 | Test via `curl http://localhost:11710/hiredscore/...` |

---

## SNI Reference for HS Proxy

| Environment | SNI |
|------------|-----|
| Dev (us-west-2) | `envoy-ingress-proxy-shared-network.dev.us-west-2.awswd` |
| Preprod US | `envoy-ingress-proxy-shared-network.preprod.virtual.us-east-1.awswd` |
| Prod US | `envoy-ingress-proxy-shared-network.production.virtual.us-east-1.awswd` |
| Preprod EU | `envoy-ingress-proxy-shared-network.preprod.virtual.eu-central-1.awswd` |
| Prod EU | `envoy-ingress-proxy-shared-network.production.virtual.eu-central-1.awswd` |

> These are the values to put in the CPS `ServiceSNI` property.

---

## Flow 3: SUV → Your Service (Your service is already on Venice)

If your service is registered in Venice and you want SUVs to be able to call it, the SUV team creates the Venice connectivity in their infrastructure. Your responsibility is the OPA policy.

### Overview

```
SUV Instance → Venice Ingress (in SUV AWS/GCP account) → Venice Dev Mesh → Your Service
```

There is no direct network path from SUV instances to external services — all connectivity goes through Venice.

### Step-by-Step

**1. File a Jira via the SUV JSM portal:**

URL: https://jira2.workday.com/servicedesk/customer/portal/25?q=venice

Include:
- Your service's **Venice SNI** (e.g. `my-service.dev.us-west-2.awswd`)
- Your service's **Venice service name/ID**
- Which SUV accounts need the connection (typically all)
- Purpose / use case

**2. Add OPA policy (your change):**

Your service's OPA policies must allow the SUV accounts as linkage sources.

**Repo:** [venice-api-opa-policies](https://ghe.megaleo.com/INFServices/venice-api-opa-policies)

**File:** `policies/dev/linkages.rego` (SUVs are on the Dev mesh)

```rego
allow_operation if {
    input.roles[_] in data.auth.common.allowed_groups
    input.operation == "create_linkage"
    input.source_account_id in [
        "844498511985",   # suv appqa (main pool)
        "608515572852",   # suv dev
        "588169308524",   # suv staging
        "909970334954",   # suv integration
        "167183066539",   # km
        "875256635915",   # salesdemo
        "302317853626",   # wcpmlc
    ]
    input.destination_obj_id in ["<your-venice-service-id>"]
}
```

**PR process for OPA changes:**
1. Install OPA v0.68 exactly (`opa version`)
2. `make format && make test && make check_format`
3. Open PR → request review from SRE → post in `#network-security-change-approvals`
4. After SecEng approval, auto-merged within ~5 minutes

**3. SUV team creates Venice ingress + linkage (their change):**

The SUV team runs their `venice.sh` helper to create ingress and linkage per SUV account:

```bash
# From pipeline-cloud-snippets/VeniceHelpers
./venice.sh create fullLink my-service-dev \
  -p AWS -s my-service-dev-<venice-service-id> \
  -a 844498511985  # appqa

# Repeat for other accounts...
./venice.sh create fullLink my-service-dev -p AWS -s <id> -a 608515572852  # dev
./venice.sh create fullLink my-service-dev -p AWS -s <id> -a 588169308524  # staging
./venice.sh create fullLink my-service-dev -p AWS -s <id> -a 909970334954  # integration
# ... etc for all accounts

# For GCP:
./venice.sh create fullLink my-service-dev -p GCP -s <id> -g wd-engenv-suvongcp-prod
./venice.sh create fullLink my-service-dev -p GCP -s <id> -g wd-engenv-suvongcp-staging
```

**4. SUV team updates Terraform (their change):**

The SUV team adds VPCE + Route53 records in their Terraform repo.

**Repo:** [suv-aws-private-deployment](https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment)

They add entries to the `virtual_services` map in each environment's `locals.tf` (e.g. `dev/us-west-2/locals.tf`):

```hcl
"myservice" = {
  vpce       = "com.amazonaws.vpce.us-west-2.vpce-svc-0xxxxxxxxx"
  sni        = "my-service.dev.us-west-2.awswd"
  domain     = "us-west-2.awswd"
  subnet_ids = tolist(values(aws_subnet.private_suv)[*].id)
  tags       = "ENGENV-XXXX"
}
```

Their CI (Atlantis) applies the changes: `atlantis plan -p dev`, then apply after code review.

**5. Verify from an SUV:**

```bash
ssh root@<instance-id>.workdaysuv.com
nc -z my-service.dev.us-west-2.awswd 443
# Expected: succeeded
```

Paste the output as a comment on the ENGENV ticket.

### SNI Requirements for Your Service

The SNI for your Venice service should:
- **NOT** be a subdomain of `megaleo.com` (company-wide managed domain)
- **NOT** use region-specific subdomains like `us-west-1.awswd` (SUVs run in many regions)
- Preferably use `privatelinks.awswd`

### Who Changes What

| Who | Repo | What |
|-----|------|------|
| **You** | [venice-api-opa-policies](https://ghe.megaleo.com/INFServices/venice-api-opa-policies) | OPA policy allowing SUV accounts → your service |
| **SUV team** | [pipeline-cloud-snippets](https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets) | `venice.sh create fullLink` (Venice ingress + linkage) |
| **SUV team** | [suv-aws-private-deployment](https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment) | Terraform: VPCE + Route53 for your SNI |

### Existing OPA Policy Example (SUV → HS Ingress Proxy)

The HiredScore Ingress Proxy already has this OPA policy allowing SUV accounts:

```rego
allow_operation if {
    input.roles[_] in data.auth.common.allowed_groups
    input.operation == "create_linkage"
    input.source_account_id in [
        "844498511985",   # suv prod (appqa)
        "608515572852",   # suv dev
        "588169308524",   # suv staging
        "909970334954",   # suv integration
        "167183066539",   # km
        "875256635915",   # salesdemo
        "302317853626",   # wcpmlc
    ]
    input.destination_obj_id in ["2f5b225049764e7da90c2a2d255068f2"]  # HS dev ingress proxy
}
```

This is what authorizes Flow 2 (WD SUV → HS) linkages. Use it as a template for your own service.

---

## SUV Team's venice.sh Helper

The SUV team uses a `venice.sh` script from the [pipeline-cloud-snippets](https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets) repo to manage Venice operations. Key commands:

```bash
# Create ingress + linkage in one command (fullLink)
./venice.sh create fullLink <linkage-name> -p AWS -s <service-name-with-id> -a <aws-account-id>

# Describe an ingress (get VPCE from the response)
./venice.sh describe ingress <ingress-id>

# Describe a service
./venice.sh describe service <service-id>
```

The SUV team's Venice token is obtained from Secrets Manager in the SUV AWS accounts:

```bash
export BEARER_TOKEN=$(aws secretsmanager get-secret-value \
  --region us-west-2 --secret-id veniceToken \
  | jq -r .SecretString | jq -r .veniceToken)
```

After creating linkages, the SUV team updates Terraform in [suv-aws-private-deployment](https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment) to add VPCE + Route53 records. Their CI uses Atlantis (`atlantis plan -p dev`, `atlantis plan -p prod`, etc.).

---

## References

- [SUV and Venice (architecture, scaling)](https://confluence.workday.com/display/DEVQA/SUV+and+Venice)
- [SUV to Venice Service Connection Architecture](https://confluence.workday.com/display/DEVQA/SUV+to+Venice+Service+Connection+Architecture)
- [How to establish Venice connections to SUV accounts](https://confluence.workday.com/display/DEVQA/How+to+establish+Venice+connections+to+SUV+accounts)
- [Linkages to SUV Ark Prod Venice services](https://confluence.workday.com/display/TLE/Linkages+to+SUV+Ark+Prod+venice+services)
- [One-Service Integration: WD Egress to HiredScore (Confluence)](https://confluence.workday.com/pages/viewpage.action?pageId=4216752871)
- [Venice Service Mesh: Terraform, Linkages & Virtual Services](https://confluence.workday.com/pages/viewpage.action?pageId=4316598477)
- [SUV Venice connection JSM portal](https://jira2.workday.com/servicedesk/customer/portal/25?q=venice)
- [SUV Venice JSM request form](https://jira2.workday.com/servicedesk/customer/portal/25/create/1745?q=venice)
- [venice-api-opa-policies repo](https://ghe.megaleo.com/INFServices/venice-api-opa-policies)
- [suv-aws-private-deployment repo](https://ghe.megaleo.com/SUV-CloudInf/suv-aws-private-deployment)
- [pipeline-cloud-snippets repo (venice.sh)](https://bitbucket.workday.com/projects/PIPELINE/repos/pipeline-cloud-snippets)
- [ENGENV-4157 — Example SUV linkage ticket](https://jira2.workday.com/browse/ENGENV-4157)
- `venice-linkage` skill — full Venice API token, linkage creation, and OPA details
