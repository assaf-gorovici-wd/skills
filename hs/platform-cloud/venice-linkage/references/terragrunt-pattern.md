# Venice Consume Service — Terragrunt Pattern (HiredScore)

Detailed breakdown of the Terragrunt configuration that creates a Venice linkage + Route 53 DNS record for HiredScore workloads consuming Workday services.

**Reference file:** `terragrunt/aws/dev/dplane/us-west-2/cells/shared-network/venice/consume_services/cps/wd12/terragrunt.hcl`

---

## Overview

This Terragrunt pattern provisions **two resources** atomically:

1. A **Venice linkage** (HS Ingress → WD Service)
2. A **private Route 53 A record** so the service SNI (e.g. `cps-core.svt.virtual.awswd`) resolves to the Venice ingress VPC endpoint

**Data flow:**
```
Workload → Route 53 (awswd zone) → Venice Ingress (VPC endpoint) → Venice Mesh → WD Service
```

---

## Folder Structure

```
terragrunt/aws/{env}/dplane/{region}/cells/{cell}/venice/consume_services/{service}/{wd-env}/
```

| Path segment | Meaning |
|-------------|---------|
| `aws/{env}` | HiredScore environment (dev, prod) |
| `dplane/{region}` | AWS data plane region (us-west-2, etc.) |
| `cells/{cell}` | Cell name (shared-network, etc.) |
| `venice/consume_services/{service}` | Service being consumed (cps, galahad, etc.) |
| `{wd-env}` | Workday datacenter folder (wd12, wd10, etc.) |

---

## Locals Reference

| Local | Source | Example Value | Purpose |
|-------|--------|---------------|---------|
| `dns` | Hardcoded | `awswd` | DNS zone key; determines which private Route 53 zone |
| `environment` | root | `dev` | HS environment |
| `region` | root | `us-west-2` | AWS region |
| `account_id` | root | `535002875351` | AWS account ID |
| `organization` | root | `hiredscore` | Organization name |
| `common_tags` | root | map | Default resource tags |
| `project_name` | venice | (project) | Venice project identifier |
| `wd_env` | `venice/datacenter/ipc-0/terragrunt.hcl` → `wd_datacenter` | `ipc-0` | Workday datacenter |
| `wd_datacenter` | same file → `datacenter` | `usw2-ipc-0` | Full datacenter string |
| `shrt_nms` | `venice/short_names.hcl` → `shortened_names` | `{org="hs", env="dev", region="usw2", cell="shr-net"}` | Short codes for naming |
| `full_name` | Computed | `hs-dev-usw2-ipc-0-cps` | Venice linkage name |
| `service_name` | `basename(get_terragrunt_dir())` | `wd12` | Folder name / WD env identifier |

### `full_name` Anatomy

```
hs  -  dev  -  usw2  -  ipc-0  -  cps
│      │        │         │         └── Service being consumed
│      │        │         └── Workday datacenter (from ipc-0/terragrunt.hcl)
│      │        └── Region short code (us-west-2 → usw2)
│      └── Environment (dev)
└── Organization (hiredscore → hs)
```

Short name conversions (from `venice/short_names.hcl`):
- `us-west-2` → `usw2`
- `shared-network` → `shr-net`
- `hiredscore` → `hs`

---

## Inputs Reference

| Input | Value / Source | Role |
|-------|---------------|------|
| `url` | Venice API endpoint | Provider URL for Venice Terraform provider |
| `service_id` | Venice service UUID (e.g. `cbf78ffe3788480d8e465167e9756fa2`) | Identifies the WD service to link to |
| `linkage_name` | `local.full_name` | Name of the Venice linkage resource |
| `venice_ingress_name` | `dependency.venice_ingress_ipc_0.outputs.ingress_name` | HS Venice ingress (source) |
| `venice_zone_id` | `dependency.dns.outputs.route53_zone_zone_id["awswd"]` | Private Route 53 zone ID |
| `venice_ingress_vpce` | `dependency.venice_ingress_ipc_0.outputs.vpc_endpoint_dns_entry[0].dns_name` | VPC endpoint DNS (Route 53 alias target) |
| `venice_ingress_vpce_hosted_zone_id` | `dependency.venice_ingress_ipc_0.outputs.vpc_endpoint_dns_entry[0].hosted_zone_id` | Hosted zone for the VPC endpoint alias |
| `tags` | `merge(common_tags, {organization})` | Resource tags including HS org tag |

### Finding `service_id`

The `service_id` is the Venice service UUID (not the SNI). Find it with:

```bash
curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=cps-core.svt.virtual.awswd" | jq '.id'
# "cbf78ffe3788480d8e465167e9756fa2"
```

---

## `consume_service` Module Resources

The Terraform module at `modules/aws/venice/consume_service/` creates:

| Step | Resource | Description |
|------|----------|-------------|
| 1 | `data "venice_service" "this"` | Look up service by `service_id` → get `name` and `sni` |
| 2 | `resource "venice_linkage" "this"` | Create linkage: HS ingress → WD service |
| 3 | `data "aws_route53_zone" "this"` | Fetch private zone by `venice_zone_id` |
| 4 | `resource "aws_route53_record" "this"` | A record alias: `{sni}` → Venice ingress VPCE |

The Route 53 record:
- **Name:** service SNI (e.g. `cps-core.svt.virtual.awswd`)
- **Type:** A (alias)
- **Target:** `venice_ingress_vpce` DNS name with `evaluate_target_health = true`

---

## Dependencies

```
venice/ingress/ipc-0/   ← Venice ingress for this cell; created before consume_services
dns/zones/private/awswd/ ← Private Route 53 zone for *.awswd hostnames
```

Both dependencies must exist (and `terragrunt apply` completed) before this module can run.

---

## OPA Policy (Prerequisite)

Linkage creation is gated by OPA. For the Terragrunt pattern, use the **tags-based policy** because the Venice ingress carries `environment`, `organization`, and `cell` tags set during ingress creation.

```rego
# policies-dev/linkages.rego
# Hiredscore dev (shared-network cell) → cps-core.svt.virtual.awswd
allow_operation if {
    input.roles[_] == data.auth.common.allowed_groups[_]
    input.operation in ["create_linkage", "delete_linkage"]
    input.resource.meta.source.data.tags.environment == "dev"
    input.resource.meta.source.data.tags.organization == "hiredscore"
    input.resource.meta.source.data.tags.cell == "shared-network"
    input.destination_obj_id in ["cbf78ffe3788480d8e465167e9756fa2"]
}
```

**OPA PR must merge before Terragrunt apply.** Wait ~5 minutes for propagation after SecEng approval.

---

## Apply & Verify

```bash
# Apply
cd terragrunt/aws/dev/dplane/us-west-2/cells/shared-network/venice/consume_services/cps/wd12
terragrunt run-all apply

# Verify linkage
export BEARER_TOKEN=$(aws secretsmanager get-secret-value \
  --profile production --region us-east-1 \
  --secret-id common/venice/api-token \
  --query SecretString --output text | jq -r '.token')

curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/linkages?name=hs-dev-usw2-ipc-0-cps" | jq
# Expect: status "ready", msg "Provisioned"

# Verify Route 53 record (from inside VPC)
dig cps-core.svt.virtual.awswd
# Should resolve to Venice ingress VPC endpoint
```

---

## Common Service IDs

| SNI | Service ID | Mesh |
|-----|-----------|------|
| `cps-core.svt.virtual.awswd` | `cbf78ffe3788480d8e465167e9756fa2` | Dev |

> Add more entries here as new services are consumed. Get IDs with: `curl ... /v1/services?sni=<sni> | jq '.id'`

---

## Related Files

| File | Purpose |
|------|---------|
| `venice/short_names.hcl` | Short codes for org, env, region, cell |
| `venice/datacenter/ipc-0/terragrunt.hcl` | Workday datacenter mapping (`wd_datacenter`, `datacenter`) |
| `venice/ingress/ipc-0/` | HS Venice ingress definition and VPCE outputs |
| `dns/zones/private/awswd/` | Private Route 53 zone for `*.awswd` |
| `modules/aws/venice/consume_service/` | Terraform module (linkage + Route 53 record) |
