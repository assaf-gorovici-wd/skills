# Account, Region, and Naming Conventions

Reference data for `devops-oncaller-es-cluster` and its three sub-skills
(`es-health-cluster-state`, `es-health-throttle-errors`, `es-health-config-drift`).

## Account ID → AWS CLI profile

| Account ID | Profile | Environment |
|---|---|---|
| `992382387429` | `production` | Production dplane |
| `273354670651` | `preprod` | Preprod dplane |
| `703671905811` | `dev-dplane` | Dev dplane |
| `749425658711` | `legacy` | Legacy (pre-cell, e.g. `elk-production-logs2`) |

Override with `--profile` if your local AWS CLI profile names differ.

## Regions with OpenSearch domains

- `us-east-1`
- `us-west-2`
- `eu-central-1`

## Domain naming

**Cell-based (current):** `{env}-{cell}-es-{family}`

- `production-0001-es-pipeline`
- `preprod-0003-es-pipeline`
- `dev-0002-es-typeahead` (or `apps/typeahead/opensearch` — some typeahead domains
  are provisioned per-app rather than per-cell; check
  `aws/{env}/dplane/{region}/cells/{cell}/apps/typeahead/opensearch/terragrunt.hcl`
  first, fall back to `aws/{env}/dplane/{region}/cells/{cell}/opensearch/typeahead/`)

**Families:** `pipeline`, `typeahead`, `brain`, `logging`.

**Legacy typeahead domains (pre-cell, not in this naming scheme):**

| Domain | Environment |
|---|---|
| `typeahead-os-production` | Production |
| `typeahead-os-production_qa` | Production QA |
| `typeahead-os-production_de` | Production DE (`eu-central-1`) |

## Endpoint construction

```
custom_endpoint = "es-{family}-{cell}.{env}.omcomcom.com"
```

Example: `production-0001-es-pipeline` → `es-pipeline-0001.production.omcomcom.com`.

OpenSearch API calls against this endpoint require **SigV4 signing** — plain `curl`
returns an auth error. Use `awscurl --service es --region <region> --profile
<profile>` or a boto3 + `requests-aws4auth` script (see `es-health-cluster-state`).

## Terragrunt path convention

```
aws/{env}/dplane/{region}/cells/{cell}/opensearch/{family}/opensearch/terragrunt.hcl
```

Example: `aws/preprod/dplane/us-east-1/cells/0003/opensearch/pipeline/opensearch/terragrunt.hcl`

Global per-family defaults (instance types, node counts, dedicated masters, EBS
sizing) live in:

```
global/opensearch/{family}/cluster.yaml
global/opensearch/global.yaml   # base defaults inherited by all families
```

`es-health-config-drift` diffs each domain's live `describe-domain` config against
these files and against sibling cells in the same env/family to catch skew like the
preprod-0003 incident (dedicated masters disabled + EBS downsized via a cell-specific
override that was never reconciled with the global default).

## Related namespaces / workflows

- Elastic-sync CronWorkflows run in the `elastic-sync` namespace on the cell's EKS
  cluster (e.g. `cronwf-elastic-sync-full-req`, schedule `15 5 * * *`). A daily
  indexing burst from this workflow is the leading cause of transient yellow health
  on `*-es-pipeline` domains — see `references/triage-hierarchy.md`.
- Prometheus exporter for ES metrics runs in namespace `es-exporter-{family}` on the
  cell's EKS cluster.
