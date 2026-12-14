# OpenSearch Typeahead Alert Rules Reference

All rules belong to the `typeahead-service-rules-5m` rule group (5-minute evaluation interval).
All rules match `dimension_DomainName=~".*typeahead.*"`.

Source: `gitops/typeahead-service/helm/values.yaml`

## Alert Rules

| # | Alert Name | PromQL Expression | Threshold | Severity | Duration |
|---|---|---|---|---|---|
| 1 | `OpenSearchRedStatusCritical` | `aws_es_cluster_status_red_maximum{dimension_DomainName=~".*typeahead.*"} > 50` | > 50 | critical | 5m |
| 2 | `OpenSearchRedStatusWarning` | `aws_es_cluster_status_red_maximum{dimension_DomainName=~".*typeahead.*"} > 10` | > 10 | warning | 5m |
| 3 | `OpenSearchYellowStatusWarning` | `aws_es_cluster_status_yellow_maximum{dimension_DomainName=~".*typeahead.*"} > 30` | > 30 | warning | 5m |
| 4 | `OpenSearchFreeStorageWarning` | `avg by(dimension_DomainName)(aws_es_free_storage_space_minimum{dimension_DomainName=~".*typeahead.*"}) < 20000` | < 20000 MB | warning | 5m |
| 5 | `OpenSearchFreeStorageCritical` | `avg by(dimension_DomainName)(aws_es_free_storage_space_minimum{dimension_DomainName=~".*typeahead.*"}) < 5000` | < 5000 MB | critical | 5m |
| 6 | `OpenSearchSearchLatencyCritical` | `avg by(dimension_DomainName)(aws_es_search_latency_average{dimension_DomainName=~".*typeahead.*"}) > 0.75` | > 0.75s | critical | 5m |
| 7 | `OpenSearchCPUUtilizationCritical` | `avg by(dimension_DomainName)(aws_es_cpuutilization_average{dimension_DomainName=~".*typeahead.*"}) > 95` | > 95% | critical | 5m |
| 8 | `OpenSearchCPUUtilizationWarning` | `avg by(dimension_DomainName)(aws_es_cpuutilization_average{dimension_DomainName=~".*typeahead.*"}) > 75` | > 75% | warning | 5m |

## CloudWatch Metric → PromQL Mapping

| CloudWatch Metric | CloudWatch Stat | PromQL Metric |
|---|---|---|
| `SearchLatency` | Average | `aws_es_search_latency_average` |
| `FreeStorageSpace` | Minimum | `aws_es_free_storage_space_minimum` |
| `CPUUtilization` | Average | `aws_es_cpuutilization_average` |
| `ClusterStatus.red` | Maximum | `aws_es_cluster_status_red_maximum` |
| `ClusterStatus.yellow` | Maximum | `aws_es_cluster_status_yellow_maximum` |
| `ClusterStatus.green` | Maximum | `aws_es_cluster_status_green_maximum` |
| `JVMMemoryPressure` | Maximum | `aws_es_jvmmemory_pressure_maximum` |
| `SearchRate` | Sum | `aws_es_search_rate_sum` |
| `IndexingRate` | Sum | `aws_es_indexing_rate_sum` |

## Cluster Configuration (from `oncall-terragrunt/global/opensearch/typeahead/cluster.yaml`)

| Parameter | Value |
|---|---|
| Engine | OpenSearch 2.19 |
| Instance type | r7g.large.search (2 vCPU, 16 GB) |
| Instance count | 2 (must be even) |
| Dedicated master type | c7g.large.search |
| Dedicated master count | 3 |
| Zone awareness | 2 AZs |
| EBS volume | 100 GB |
| TLS policy | Policy-Min-TLS-1-2-2019-07 |

## Domain Name Patterns

| Pattern | Environment | Example |
|---|---|---|
| `{env}-{cell}-es-typeahead` | Cell-based (new) | `production-0001-es-typeahead` |
| `typeahead-os-production` | Legacy US production | Single domain |
| `typeahead-os-production_qa` | Legacy US production QA | Single domain |
| `typeahead-os-production_de` | Legacy EU production | Single domain |

## Known Annotation Bug

The `OpenSearchSearchLatencyCritical` alert has a **copy-paste error** in its summary annotation:
- Summary says: "Opensearch for Typeahead Free Storage is less than 20GB"
- Should say: "Opensearch for Typeahead SearchLatency is greater than 0.75 second"
- The description field is correct.
