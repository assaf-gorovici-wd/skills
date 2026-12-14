---
name: venice-linkage
scope: platform-cloud
description: Guide through creating Venice Linkages between HiredScore and Workday services, querying Venice API (services/linkages/ingresses by SNI or tags), obtaining API tokens via venice-cli (Okta) or WD Vault, creating OPA policies, writing Terragrunt/Terraform IaC, and auditing wd_data_center_metadata gaps (HSAccountSettings vs region.hcl) with compare_wd_data_centers.py. Use when the user mentions Venice, linkage, service mesh, SNI, consuming WD services, OPA policies for Venice, connecting HiredScore to Workday, Galahad SNI, Venice token, venice-cli, venice-api-opa-policies, wd_data_center_metadata, or proxy DC metadata gaps.
---

# Venice Linkage

Venice is Workday's internal service mesh (built on HashiCorp Consul). HiredScore uses it to establish secure, mTLS-encrypted channels to Workday services.

## Architecture

```
HS Ingress → Venice Ingress (gateway hop) → WD Service
```

| Component | Role |
|-----------|------|
| **Service** | Concrete endpoint registered in Venice; has `id`, `name`, `sni` |
| **Ingress** | Entry point for an environment (HS side); identified by full `name` including ID suffix |
| **Linkage** | Permission connecting an ingress (source) to a service (destination) |
| **Virtual Service** | Abstraction for DR/CP1→CP2 migration; `provider_active_service` is managed via API, not Terraform |

**Meshes** — linkages can only be created within the same mesh:

| Mesh | Environments | API Base URL |
|------|-------------|--------------|
| **Dev** | ENG, SVT, dev | `https://dev.api.venice.inday.io/v1` |
| **Cust/Prod** | WD1-WD117 prod/impl | `https://cust.api.venice.inday.io/v1` |

---

## 1. Get Venice API Token

> **April 30, 2026:** Okta via `venice-cli` becomes the **exclusive** auth method for **Dev** and **Cust**. Vault, bastion, and SSH tunnel access is removed for these environments. FedRAMP, IL4, and AGR still require Vault.

### Option A — Okta via venice-cli (Dev, Cust)

**Prerequisites:**
- Install [`venice-cli`](https://ghe.megaleo.com/venice/venice-cli/releases) (see [setup instructions](https://ghe.megaleo.com/venice/venice-cli?tab=readme-ov-file#installation) for macOS security workaround)
- Workday Okta account (`workdaytech.okta.com`)
- Onboarded in the Venice API

```bash
export VENICE_PARTITION=dev  # or: cust
export BEARER_TOKEN=$(venice-cli login)
export VENICE_TOKEN=$BEARER_TOKEN   # Terraform reads VENICE_TOKEN
```

Opens your browser for Okta authentication. Token is cached at `~/.venice-oidc-token-<partition>` and reused until it expires.

### Option B — Vault via bastion (FedRAMP, IL4, AGR only)

> **Deprecated for Dev/Cust** — removed after April 30, 2026. Use Option A instead. Still required for FedRAMP, IL4, and AGR environments.

**Prerequisites:** Connect to ZScaler. Check LDAP group membership at https://inf-idm.inday.io/dashboard/identities. HS groups: `hiredscore-devops`, `ia-devops`. Request via [ServiceNow](https://workday.service-now.com/esc?id=sc_cat_item&table=sc_cat_item&sys_id=3a20c2571bc95a100a2786a7624bcbf4) if missing.

```bash
# Dev bastion
ssh -p321 your.name@bastion-usw2-ipc-0.ipc.inday.io
# Prod/Cust bastion
ssh -p321 your.name@bastion-use2-1.ipc.inday.io
# Passcode = your PIN + 8-digit RSA token

export VAULT_ADDR=https://vault.services.wd
vault login -address=$VAULT_ADDR -method=ldap
# Enter LDAP password when prompted

# Read token — use your LDAP group name
vault read -format=json identity/oidc/token/hiredscore-devops | jq -r '.data.token'
# Exit bastion; on your local terminal:
export BEARER_TOKEN=<token-from-above>
export VENICE_TOKEN=$BEARER_TOKEN   # Terraform reads VENICE_TOKEN
```

RSA token issues → reach out to `#ask-bt`. Reset pin at https://atl4001.workday.com:7004/console-selfservice/SelfService.do (select **passcode** method).

### Option C — IAM Role (machine-to-machine / ArgoWF)

```bash
export VAULT_ADDR=https://vault.services.wd
vault login -method=aws role=hiredscore-role
export BEARER_TOKEN=$(vault read -format=json identity/oidc/token/hiredscore-role | jq -r '.data.token')
```

| Environment | AWS Account | IAM Role ARN |
|-------------|-------------|--------------|
| Production | `749425658711` | `arn:aws:iam::749425658711:role/cplane-production-venice-retrieve-wd-vault-token` |
| Dev | `535002875351` | `arn:aws:iam::535002875351:role/cplane-dev-venice-retrieve-wd-vault-token` |

Token is cached in AWS Secrets Manager at `common/venice/api-token`. See [Retrieve Venice API Token from WD Vault](https://confluence.workday.com/pages/viewpage.action?pageId=3806578097).

### Option D — From Secrets Manager (Terragrunt / CI)

When the token is already stored in Secrets Manager by the ArgoWF cron (production pattern):

```bash
export BEARER_TOKEN=$(aws secretsmanager get-secret-value \
  --profile production --region us-east-1 \
  --secret-id common/venice/api-token \
  --query SecretString --output text | jq -r '.token')
export VENICE_TOKEN=$BEARER_TOKEN
```

---

## 2. Query Venice API

### Services — find service name from SNI

```bash
# Dump all services to file (search within it)
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/services | jq > dev_services.out

# Look up by SNI → get service name and ID
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=jira2-next.privatelinks.awswd" | jq

# Look up by service ID
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/services/46ba0a4110cc4ccbb22a684cd08cf9f5 | jq
```

**Example service response:**

```json
{
  "id": "46ba0a4110cc4ccbb22a684cd08cf9f5",
  "status": "ready",
  "name": "jira2-next",
  "sni": "jira2-next.privatelinks.awswd",
  "provider": "IPC",
  "datacenter": "usw2-ipc-0",
  "self": "https://dev.api.venice.inday.io/v1/services/46ba0a4110cc4ccbb22a684cd08cf9f5"
}
```

> **Key rule:** Use `name` (not `sni`) as `destination` when creating linkages.

### Filter by Tag (e.g., GCP services)

Services expose provider tags like `venice:service_provider`. Use `awk` to filter the dumped output:

```bash
# Count GCP services
grep '"venice:service_provider": "GCP"' dev_services.out | wc -l

# Extract SNIs of GCP services
awk '
  /"sni":/ {sni=$2}
  /"venice:service_provider": "GCP"/ {print sni}
' FS=': ' RS='\n' dev_services.out | tr -d '",'

# Extract IDs (needed for OPA policies)
awk '
  /"id":/ {id=$2}
  /"venice:service_provider": "GCP"/ {print id}
' FS=': ' RS='\n' dev_services.out | tr -d '",'

# Extract names (needed as linkage destinations)
awk '
  /"name":/ {name=$2}
  /"venice:service_provider": "GCP"/ {print name}
' FS=': ' RS='\n' dev_services.out | tr -d '",'
```

Common tag values: `GCP`, `AWS`, `IPC`.

### Ingresses

```bash
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/ingresses | jq > dev_ingresses.out

# By VPCE endpoint (useful to find ingress name from Jetstream YAML)
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/ingresses?vpce=com.amazonaws.vpce.us-west-2.vpce-svc-052d1f18aca5e7179" | jq
```

### Linkages

```bash
# By source ingress — always query by source (full dump times out in dev)
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?source=iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b" | jq

# By name
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/linkages?name=ptspa-prod-to-prod-suv-api" | jq
```

---

## 3. Create a Linkage

### Via curl (for manual / Jetstream-cust style)

```bash
export VENICE_HOST=https://dev.api.venice.inday.io  # or cust

curl -X POST -s \
  -H "Authorization: Bearer $BEARER_TOKEN" \
  -H "Content-Type: application/json" \
  $VENICE_HOST/v1/linkages \
  -d '{
    "name": "iahub-dev-jira2-next-linkage",
    "source": "iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b",
    "destination": "jira2-next"
  }' | jq
```

**Success:**
```json
{
  "self": "https://dev.api.venice.inday.io/v1/linkages/904a0f8daf64475f86a16dd13e6f3ebf",
  "id": "904a0f8daf64475f86a16dd13e6f3ebf",
  "operation": "https://dev.api.venice.inday.io/v1/operations/904a0f8daf64475f86a16dd13e6f3ebf"
}
```

**OPA denied:**
```json
{ "Code": "ForbiddenError", "Message": "Rejected by policy: auth/linkages/allow. ..." }
```

→ See [OPA Policy](#4-opa-policy) section.

### Via Terraform (standard for IAHub, IAM, CloudDir)

```hcl
# resources/linkages/dev/linkages-dev.tf
locals {
  dev_linkages = {
    "jira2-next-linkage" = {
      destination = "jira2-next"
      sni         = "jira2-next.privatelinks.awswd"
    }
    "vault-linkage" = {
      destination = "inf-usw2-ipcesvc-1-vault"
      sni         = "inf-usw2-ipcesvc-1-vault.privatelinks.awswd"
    }
  }
}

resource "venice_linkage" "dev" {
  for_each    = local.dev_linkages
  prefix      = each.key
  source      = "iahub-dev-ingress-4a376fa1bafa42948fa5504aefef857b"
  destination = each.value.destination
}
```

**Terraform workflow:**

```bash
export BEARER_TOKEN=<token>
export VENICE_TOKEN=$BEARER_TOKEN
export VENICE_ADDR=https://dev.api.venice.inday.io/v1   # or cust

# Login to Artifactory first (required — workaround for auth bug)
# 1. Open https://artifactory.workday.com in browser
terraform login artifactory.workday.com   # approve in browser

terraform init
terraform workspace list
terraform workspace select <workspace>
terraform plan -target=module.venice
terraform apply -target=module.venice

# CRITICAL: commit state file after every apply
git add terraform.tfstate
git commit -m "Add venice linkage for jira2-next"
git push
```

> **Warning:** Never merge without committing `terraform.tfstate`. State drift causes all future applies to fail. If init fails, see [references/api-examples.md](references/api-examples.md) for `~/.terraformrc` and reset steps.

### Via Terragrunt (HiredScore standard pattern)

HiredScore uses a **`consume_service` Terragrunt module** that creates both the Venice linkage and the private Route 53 DNS record in a single apply.

**Folder path convention:**
```
terragrunt/aws/{env}/dplane/{region}/cells/{cell}/venice/consume_services/{service}/{wd-env}/
# Example:
terragrunt/aws/dev/dplane/us-west-2/cells/shared-network/venice/consume_services/cps/wd12/
```

**Linkage name convention** (built from `short_names.hcl`):
```
{org-short}-{env}-{region-short}-{wd-datacenter}-{service}
# Example: hs-dev-usw2-ipc-0-cps
```

**Apply:**
```bash
cd terragrunt/aws/dev/dplane/us-west-2/cells/shared-network/venice/consume_services/cps/wd12
terragrunt run-all apply
```

**Verify:**
```bash
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?name=hs-dev-usw2-ipc-0-cps" | jq
dig cps-core.svt.virtual.awswd   # from inside VPC
```

> **Warning:** Never merge without committing `terraform.tfstate`. State drift causes all future applies to fail.

For the full `terragrunt.hcl` pattern with all input fields, see [references/terragrunt-pattern.md](references/terragrunt-pattern.md).

```bash
curl -X DELETE -s \
  -H "Authorization: Bearer $BEARER_TOKEN" \
  https://dev.api.venice.inday.io/v1/linkages/<linkage-id> | jq
```

---

## 4. OPA Policy

When linkage creation returns `ForbiddenError`, add an OPA allow rule.

**Repo:** https://ghe.megaleo.com/INFServices/venice-api-opa-policies

Policy files: `policies-dev/linkages.rego`, `policies-cust/linkages.rego`, `policies-fedramp/linkages.rego`

### Add a Policy Rule

Choose the most appropriate pattern based on how the ingress was created:

**Pattern 1 — By resource tags (Terragrunt / HS standard):**

Used when the Venice ingress was created with tags (`environment`, `organization`, `cell`). This is the pattern for linkages created via the `consume_service` Terragrunt module.

```rego
# Hiredscore dev (shared-network cell) → cps-core.svt.virtual.awswd
allow_operation if {
    input.roles[_] == data.auth.common.allowed_groups[_]
    input.operation in ["create_linkage", "delete_linkage"]
    input.resource.meta.source.data.tags.environment == "dev"
    input.resource.meta.source.data.tags.organization == "hiredscore"
    input.resource.meta.source.data.tags.cell == "shared-network"
    input.destination_obj_id in ["cbf78ffe3788480d8e465167e9756fa2"]  # cps-core.svt.virtual.awswd
}
```

**Pattern 2 — By source AWS account (HS cust/prod):**

```rego
allow_operation if {
    input.roles[_] in data.auth.common.allowed_groups
    input.operation in ["create_linkage", "delete_linkage"]
    input.source_account_id in ["749425658711"]  # HS production AWS account
    input.destination_obj_id in [
        "f50b0ac67eb447c6af713b899e3cc944",  # ap-northeast-1: vault.awswd
        "9af8755ff02837aef4b27aa7c0b4df0b",  # ap-southeast-1: vault.awswd
        "8ca331ce88de444a90dbe814c6f4b3e0",  # us-east-2: vault.awswd
        "dbf6e9f88a4a49c4b6ee94dd293c4b61",  # us-west-2: vault.awswd
    ]
}
```

**Pattern 3 — By source ingress ID + destination service ID (fine-grained):**

```rego
allow_operation if {
    input.roles[_] in data.auth.common.allowed_groups
    input.operation in ["create_linkage", "delete_linkage"]
    input.source_obj_id == "f0d69b0fa92041d180e1cb18e252635f"       # HS ingress ID
    input.destination_obj_id == "07a4842e3c6d4b1cbbeefc581759086c"  # service ID
}
```

Get `destination_obj_id` by querying Venice API by SNI and reading the `id` field.

### Submit the PR

```bash
# Requires OPA v0.68 exactly
opa version   # check; uninstall newer versions first (brew uninstall opa)
# Download v0.68 from https://github.com/open-policy-agent/opa/releases/tag/v0.68.0

make format
make test
make check_format  # all lines must show --fail (no output = no failures)

git add .
git commit -m "Allow HS cust to vault regional endpoint linkages"
git push
# Open PR → request peer review from SRE → post in #network-security-change-approvals:
# "Hi Security review. Please see https://ghe.megaleo.com/INFServices/venice-api-opa-policies/pull/XXXX"
# SecEng approval → auto-merged within 5 minutes
```

---

## 5. Galahad SNI Reference

When creating linkages to WD environments, the destination is a **Galahad virtual service**. Look up the SNI for the target environment, then resolve to the Venice service name via the API.

```bash
# Resolve Galahad SNI → Venice service name
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/services?sni=sirg-virtual.prod.wd5.wd" | jq '.name'
```

**Common production environments:**

| WD Environment | Region | Galahad SNI |
|----------------|--------|-------------|
| WD1-PROD | Ashburn/Atlanta USA | `sirg-virtual.prod.wd1.wd` |
| WD3-PROD | Dublin/Amsterdam | `sirg-virtual.prod.wd3.wd` |
| WD5-PROD | Portland/Ashburn USA | `sirg-virtual.prod.wd5.wd` |
| WD10-PROD | AWS ca-central-1 | `sirg-virtual.prod.wd10.awswd` |
| WD12-PROD | AWS us-west-2 | `sirg-virtual.prod.wd12.awswd` |
| WD102-PROD | AWS ap-southeast-1 | `sirg-virtual.prod.wd102.awswd` |
| WD103-PROD | AWS eu-central-1 | `sirg-virtual.prod.wd103.awswd` |
| WD105-PROD | AWS ap-southeast-2 (Sydney) | `sirg-virtual.prod.wd105.awswd` |
| WD107-PROD | AWS eu-west-2 | `sirg-virtual.prod.wd107.awswd` |
| WD115-PROD | AWS us-east-2 (Ohio) | `sirg-virtual.prod.wd115.awswd` |
| WD501-PROD | GCP us-east1 | `sirg-virtual.prod.wd501.gcpwd` |
| WD502-PROD | GCP europe-west1 | `sirg-virtual.prod.wd502.gcpwd` |
| WD5-SVT (Dev) | PDX-ENG | `galahad.svt.eng.pdx.wd` |

**Validate SNIs:** [Galahad \| Venice Resources](https://confluence.workday.com/display/INT/Galahad+%7C+Venice+Resources) · [Confluence SNI table (pageId 4259456655)](https://confluence.workday.com/pages/viewpage.action?pageId=4259456655) · local mirror `k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md`

For full table (IMPL, PERF, WCPDEV, GCP, FedRAMP, Sales, Staging), see [references/galahad-sni.md](references/galahad-sni.md).

---

## 6. WD Data Center Metadata (proxy routing)

Venice linkages connect HS to Galahad. The ingress/egress proxy **also** needs DynamoDB rows in `wd-data-center-metadata` (sourced from Terragrunt `region.hcl`) so the WASM filter maps each tenant's `workday_data_center_name` → Galahad Virtual SNI (`privateUrl`).

### Routing rule (shared-network proxy)

| DC geography | Terragrunt file | HS AWS proxy region |
|--------------|-----------------|---------------------|
| United States, Canada, GCP-US | `{env}/dplane/us-east-1/region.hcl` | us-east-1 |
| Europe, Asia Pacific, GCP-EU, ROW | `{env}/dplane/eu-central-1/region.hcl` | eu-central-1 |

Tier: `*-prod` → production metadata; `*-impl` → preprod.

### Network misalignment (US HS account + ROW Workday DC)

**Misaligned** = HS account in US (`production/*`, `preprod/*`, `region: us-east-1`) but Workday tenant on a ROW DC (`wd3-prod`, `wd103-prod`, `wd105-prod`, `wd502-prod`, …).

Three layers — all required:

| Layer | Purpose | Direction |
|-------|---------|-----------|
| `wd-data-center-metadata` | Galahad SNI + `proxy-cluster-id` | Egress cache (+ ingress) |
| `wd-network-missaligned-tenants` | Per-tenant US ingress SNI via CPS | **Ingress only** (WD→HS) |
| Envoy static clusters (`k8s_resources`) | Lua routes `proxy-cluster-id` → upstream | Egress |

**Canonical ROW DC metadata** stays in **eu-central-1** `region.hcl`. For US cells to reach ROW DCs via **us-east-1 egress**, also add **egress routing copies** of those DCs in **us-east-1** `region.hcl` (same `privateUrl`, `statelessCellId = "1001"`) so regional `get_all_wd_tenant_info` includes misaligned tenants. Add matching Envoy clusters in `clusters/*-shared-network-us-east-1/egress-proxy/helm/values.yaml`.

`compare_wd_data_centers.py` may report **WRONG REGION** for us-east-1 egress copies — expected.

Cross-repo rules: `terragrunt/.cursor/rules/wd-dc-network-alignment.mdc`, `wd-gateway-proxy/.cursor/rules/wd-dc-network-alignment.mdc`, `k8s_resources/infra-references/egress-proxy/.cursor/rules/egress-proxy.mdc`

### Gap analysis script

The **canonical** script lives in this skill; `terragrunt/scripts/compare_wd_data_centers.py` is a thin redirect wrapper that runs it with the terragrunt repo pinned as `TERRAGRUNT_ROOT`. Edit only the skill copy.

```bash
# Canonical — from hs-ai-knowledge (terragrunt checked out as a sibling repo)
python3 skills/platform-cloud/venice-linkage/scripts/compare_wd_data_centers.py
python3 skills/platform-cloud/venice-linkage/scripts/compare_wd_data_centers.py --env production --region us-east-1

# From the terragrunt repo (redirect wrapper — identical behavior)
python3 scripts/compare_wd_data_centers.py
```

Compares **HSAccountSettings** `workday_data_center_name` vs **Terragrunt** `wd_data_center_metadata.items`, using DC geography from `k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md`. It also derives each account's HS home region from `region:` in `config.yml` and the DC's canonical region from the catalog `hsProxySni`, then diffs the `wd-network-missaligned-tenants` YAMLs (stale/missing) in both directions.

Exit `0` = no gaps; `1` = SHOULD ADD / WRONG REGION / UNKNOWN DC.

Reads three sibling repos (terragrunt, HSAccountSettings, k8s_resources), resolved under `$HSCODE` (default `~/hiredscore/git`) by default. Env overrides: `TERRAGRUNT_ROOT`, `HS_ACCOUNT_SETTINGS_ROOT`, `K8S_RESOURCES_ROOT` (or `DC_CATALOG_PATH`); the terragrunt wrapper also accepts `HS_AI_KNOWLEDGE_ROOT`.

Full workflow (add DC, validate SNI, apply DynamoDB, refresh proxy cache): **[references/wd-data-center-metadata.md](references/wd-data-center-metadata.md)**

Related Terragrunt skill: `terragrunt/.cursor/skills/wd-data-center-metadata/SKILL.md`

---

## 7. Validate a Linkage

```bash
# From a pod in your cluster
kubectl exec -it <pod-name> -- bash
curl -vk https://jira2-next.privatelinks.awswd
# Success: * Connected to jira2-next.privatelinks.awswd (10.x.x.x) port 443

# Test multiple SNIs at once
while read url; do
  echo "Testing $url"
  curl -vk "$url" 2>&1 | grep -E 'Connected to|Could not resolve'
done < sni_urls.txt
```

**Monitor:** [Venice Pharos Dashboard](https://grafana.dev.wdpharos.io/d/KHW2y-sVk/venice-is-service-healthy) — search by Service Name.

---

## Troubleshooting

| Error | Root Cause | Fix |
|-------|-----------|-----|
| `SSLHandshakeException: no subject alternative name` | Missing Venice linkage | Create linkage for source→dest pair |
| `UnknownHostException` | Missing linkage or wrong mesh | Check linkage; verify prod vs dev mesh |
| `ForbiddenError: Rejected by policy: auth/linkages/allow` | Missing OPA policy | Add allow rule in `venice-api-opa-policies` repo |
| `401 Unauthorized` | Token expired | Re-run vault read to get new token |
| `403 Forbidden: Token not valid for this mesh` | Dev token used for prod (or vice versa) | Get token for the correct mesh |
| `Error: Service not found` in Terraform | Using SNI as destination instead of name | Query by SNI, use `name` field as destination |
| Terraform plan fails with auth error | `VENICE_TOKEN` not set | `export VENICE_TOKEN=$BEARER_TOKEN` |
| State drift / apply failures | `terraform.tfstate` not committed after apply | Commit and push state; restore from git history if corrupted |
| OPA `make check_format` shows file names (not `--fail`) | Syntax error introduced | Fix rego syntax; re-run `make format` |
| `DATA_CENTER_NOT_FOUND` / proxy 404 routing | DC missing from `region.hcl` metadata | Run `compare_wd_data_centers.py`; add item; apply DynamoDB items stack |
| `TENANT_NOT_FOUND` (US cell, ROW DC tenant) | ROW DC missing from **us-east-1** DC metadata or Envoy cluster | Add us-east-1 egress routing copy + misaligned row + egress cluster |
| Workday hits wrong ingress region (US tenant on ROW DC) | Missing CPS misaligned config | Add `wd-network-missaligned-tenants` row; `POST /update-cps` |

---

## References

- [Retrieve Venice API Token from WD Vault](https://confluence.workday.com/pages/viewpage.action?pageId=3806578097) — HS-specific token setup (HSINFRA space)
- [Venice linkage creation steps](https://confluence.workday.com/pages/viewpage.action?pageId=3620943351) — Detailed Terraform + curl workflow
- [OPA Cheatsheet for Venice Linkages](https://confluence.workday.com/pages/viewpage.action?pageId=3671230496)
- [Venice API OPA Policies](https://confluence.workday.com/display/VENICE/Venice+API+OPA+Policies)
- [Venice Service Mesh KT — Terraform, Linkages & Virtual Services](https://confluence.workday.com/pages/viewpage.action?pageId=4316598477)
- [Venice Networking, CPS & Egress Transport (HS Use Case)](https://confluence.workday.com/pages/viewpage.action?pageId=4291361770)
- [How to query the Venice API](https://confluence.workday.com/display/VENICE/How+to+query+the+Venice+API) — venice-cli setup, Okta auth, and sample queries
- [Galahad \| Venice Resources](https://confluence.workday.com/display/INT/Galahad+%7C+Venice+Resources) — **authoritative Virtual SNI table** (validate `privateUrl` before metadata changes)
- [Workday Environments — Galahad/AgentGW SNI table](https://confluence.workday.com/pages/viewpage.action?pageId=4259456655)
- [Full SNI table](references/galahad-sni.md) | [WD DC metadata gap analysis](references/wd-data-center-metadata.md) | [Terragrunt consume_service pattern](references/terragrunt-pattern.md) | [API examples](references/api-examples.md)
