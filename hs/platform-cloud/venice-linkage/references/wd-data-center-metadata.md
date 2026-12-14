# WD Data Center Metadata — Gap Analysis & Terragrunt

Venice linkages get traffic **to** Galahad. The ingress/egress proxy also needs **DynamoDB metadata** (`wd-data-center-metadata`) so the WASM filter can map `workday_data_center_name` → `privateUrl` (Galahad Virtual SNI) and route correctly.

This doc covers how to find missing DCs, validate Galahad SNIs, and update Terragrunt.

---

## Architecture

```text
region.hcl (wd_data_center_metadata.items)
    ↓
.../wd-data-center-metadata/items/terragrunt.hcl
    ↓
DynamoDB: wd-data-center-metadata (per env / shared-network)
    ↓
Ingress/egress proxy WASM cache
```

Venice `consume_services/galahad/*` creates the **linkage**; `region.hcl` creates the **routing metadata** the proxy reads.

---

## Proxy region routing rule (HS shared-network)

| DC geography | Terragrunt `region.hcl` | AWS proxy region |
|--------------|-------------------------|------------------|
| United States, Canada, GCP-US | `{env}/dplane/us-east-1/region.hcl` | us-east-1 |
| Europe, Asia Pacific, GCP-EU, other ROW | `{env}/dplane/eu-central-1/region.hcl` | eu-central-1 |

**Tier** from DC suffix: `*-prod` → production metadata; `*-impl` → preprod metadata.

---

## Network misalignment (US HS account + ROW Workday DC)

**Misaligned** = HS account home is US (`production/*`, `preprod/*`, `region: us-east-1`) but Workday tenant lives on a ROW DC (`wd3-prod`, `wd103-prod`, `wd105-prod`, `wd502-prod`, …).

### Three layers

| Layer | Terragrunt / k8s | Egress | Ingress |
|-------|------------------|--------|---------|
| `wd-data-center-metadata` | `region.hcl` → DynamoDB | WASM cache → `proxy-cluster-id` | Same cache |
| `wd-network-missaligned-tenants` | `wd-network-missaligned-tenants-items.yaml` | **Not used** | CPS per-tenant US `hs_proxy_sni` |
| Envoy static clusters | `k8s_resources/.../egress-proxy/helm/values.yaml` | Lua → Galahad SNI | N/A (ingress uses cell clusters) |

### Canonical vs egress routing copy

| Concept | Where | Why |
|---------|-------|-----|
| **Canonical ROW metadata** | `eu-central-1/region.hcl` | Geography + Venice linkage source of truth |
| **Egress routing copy** | `us-east-1/region.hcl` (same `privateUrl`, `statelessCellId = "1001"`) | Regional `get_all_wd_tenant_info` joins DC metadata **locally only** — without copy, misaligned tenants are omitted from us-east-1 egress cache |

Misaligned YAML path (us-east-1 only):

```text
aws/<env>/dplane/us-east-1/cells/shared-network/tenant-mapping/dynamodb/tables/wd-network-missaligned-tenants/wd-network-missaligned-tenants-items.yaml
```

List `wd_tenant_id` from HSAccountSettings `wd_tenants:` for US accounts on ROW DCs. Apply: `.../wd-network-missaligned-tenants/items`. Then `POST /update-cps` on us-east-1 tenant-mapping-reader.

### Example: `production/dublin` → `diageo` / `wd3-prod`

```text
Egress (HS → WD): US cell → us-east-1 egress → cache data_center_name=wd3-prod
  → cluster wd3-prod → sirg-virtual.prod.wd3.wd (no misaligned lookup in WASM)

Ingress (WD → HS): misaligned row → CPS → US ingress hs_proxy_sni
```

### Gap script note

`compare_wd_data_centers.py` **US HS accounts on ROW DCs** section flags misaligned tenants needing the table above. **WRONG REGION** for us-east-1 egress copies is **expected** — do not remove copies if US egress to ROW DCs is required.

Agent rules (cross-repo): `terragrunt/.cursor/rules/wd-dc-network-alignment.mdc`, `proxy-tenant-mapping-rw/.cursor/rules/wd-dc-network-alignment.mdc`, `wd-gateway-proxy/.cursor/rules/wd-dc-network-alignment.mdc`

---

## Galahad Virtual SNI — validate before editing

Always confirm `privateUrl` host against authoritative sources **before** merging `region.hcl` changes.

| Source | URL / path |
|--------|------------|
| **Galahad \| Venice Resources** (primary) | https://confluence.workday.com/display/INT/Galahad+%7C+Venice+Resources |
| **Workday Environments SNI table** | https://confluence.workday.com/pages/viewpage.action?pageId=4259456655 |
| **Local SNI mirror** | `k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md` |
| **Skill SNI table** | [galahad-sni.md](galahad-sni.md) |
| **Venice consume_service (cross-check)** | `terragrunt/aws/{env}/dplane/{region}/cells/shared-network/venice/consume_services/galahad/*/terragrunt.hcl` → `service_sni` |

`privateUrl` format in `region.hcl`:

```hcl
privateUrl = "https://sirg-virtual.prod.wd105.awswd"   # Virtual SNI → https:// + SNI
```

Cross-check with Venice API:

```bash
export VENICE_PARTITION=cust
export BEARER_TOKEN=$(venice-cli login)

curl -s -H "Authorization: Bearer $BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/services?sni=sirg-virtual.prod.wd105.awswd" | jq '.[].name'
```

---

## Gap analysis script

**Canonical path (Terragrunt repo):**

```text
terragrunt/scripts/compare_wd_data_centers.py
```

**Skill copy (same logic):**

```text
skills/platform-cloud/venice-linkage/scripts/compare_wd_data_centers.py
```

### Prerequisites

Clone siblings (or set env vars):

- `terragrunt`
- `HSAccountSettings`
- `k8s_resources` (for `wd_data_centers-details.md`)

### Run

```bash
# From terragrunt repo (default paths: ../HSAccountSettings, ../k8s_resources)
python3 scripts/compare_wd_data_centers.py

# Filter one env/region
python3 scripts/compare_wd_data_centers.py --env production --region us-east-1

# Custom clone layout
export TERRAGRUNT_ROOT=/path/to/terragrunt
export HS_ACCOUNT_SETTINGS_ROOT=/path/to/HSAccountSettings
export K8S_RESOURCES_ROOT=/path/to/k8s_resources
python3 scripts/compare_wd_data_centers.py
```

**Exit codes:** `0` = all geography-expected HS-used DCs configured; `1` = gaps; `2` = bad paths.

### Output categories

| Section | Meaning |
|---------|---------|
| **SHOULD ADD** | HS uses this DC; geography maps to this proxy region; missing from `region.hcl` |
| **WRONG REGION** | DC in wrong proxy region — **or** intentional us-east-1 egress copy (keep if misaligned egress needed) |
| **US HS accounts on ROW DCs** | Add `wd-network-missaligned-tenants` + us-east-1 egress routing copies + Envoy clusters |
| **UNKNOWN DC** | Not in catalog (e.g. `wd99` sales) — verify manually |

---

## Add a missing DC to Terragrunt

### 1. Edit `region.hcl`

Files:

```text
aws/{production|preprod}/dplane/{us-east-1|eu-central-1}/region.hcl
```

Add under `locals.wd_data_center_metadata.items`:

```hcl
{
  # Virtual SNI: sirg-virtual.prod.wd115.awswd — validate: Galahad | Venice Resources
  wdDataCenterId  = "wd115-prod"
  privateUrl      = "https://sirg-virtual.prod.wd115.awswd"
  region          = "us-east-2"          # WD physical region (not HS proxy region)
  statelessCellId = "1001"               # us-east-1 → 1001; eu-central-1 → 1002
}
```

Footer comment (already in files):

```hcl
# Galahad Virtual SNI source: https://confluence.workday.com/display/INT/Galahad+%7C+Venice+Resources
# Local mirror: k8s_resources/infra-references/egress-proxy/wd_data_centers-details.md
```

### 2. Ensure Venice linkage exists

If no `consume_services/galahad/wd115-prod` (or equivalent) exists for the shared-network ingress, create linkage **first** — metadata alone does not establish connectivity.

See [terragrunt-pattern.md](terragrunt-pattern.md).

### 3. Apply DynamoDB items

Atlantis project:

```text
.../tenant-mapping/dynamodb/tables/wd-data-center-metadata/items
```

Apply per touched env/region (4 stacks max).

### 4. Refresh proxy cache

After DynamoDB apply: roll ingress/egress proxy or run tenant-mapping sync runbook so WASM cache picks up new rows.

---

## `statelessCellId` by HS proxy region

| Environment | AWS region | `statelessCellId` |
|-------------|------------|-------------------|
| dev | us-west-2 | `1001` |
| preprod | us-east-1 | `1001` |
| preprod | eu-central-1 | `1002` |
| production | us-east-1 | `1001` |
| production | eu-central-1 | `1002` |

---

## Related Terragrunt skill

Terragrunt repo: `.cursor/skills/wd-data-center-metadata/SKILL.md` — DynamoDB schema, items stack, stateless ingress (HSDEV-45632).

---

## Example: recent gap fixes (2026)

| Env | Proxy region | DC added | Virtual SNI |
|-----|--------------|----------|-------------|
| production | us-east-1 | wd115-prod | `sirg-virtual.prod.wd115.awswd` |
| production | eu-central-1 | wd105-prod | `sirg-virtual.prod.wd105.awswd` |
| production | eu-central-1 | wd502-prod | `sirg-virtual.prod.wd502.gcpwd` |
| preprod | us-east-1 | wd10-impl, wd115-impl | `sirg-virtual.impl.wd10.awswd`, `sirg-virtual.impl.wd115.awswd` |
| preprod | eu-central-1 | wd105-impl | `sirg-virtual.impl.wd105.awswd` |
| production | us-east-1 | wd3-prod, wd103-prod, wd105-prod, wd502-prod | ROW **egress routing copies** for misaligned US tenants |
| preprod | us-east-1 | wd3-impl, wd103-impl, wd105-impl, wd502-impl | ROW egress routing copies (preprod) |
