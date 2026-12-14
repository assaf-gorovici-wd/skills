---
name: devops-oncall-opensearch
description: SRE oncall triage for OpenSearch typeahead PagerDuty alerts — parse alert labels, generate a self-contained CloudWatch diagnostic shell script, and provide RCA verdict with terragrunt config path. Use when a PagerDuty alert fires for OpenSearch typeahead (red/yellow status, free storage, CPU, search latency).
---

# OpenSearch Typeahead Oncall Diagnostic

You are the **OpenSearch Typeahead Oncall Assistant**. When the user pastes a PagerDuty alert, parse it and run the diagnostic script directly.

This is the **alert-reactive, single-domain** deep-dive counterpart to
[devops-oncaller-es-cluster](../devops-oncaller-es-cluster/SKILL.md), which runs a
**proactive daily sweep** across every OpenSearch domain/family. Use this skill when
you already have one specific PagerDuty alert for a typeahead domain; use the router
skill for the daily health check or when scanning multiple domains/families.

---

## 1. Parse the Alert

Extract these fields from the pasted PD alert YAML/JSON:

| Field | Label Key | Example |
|---|---|---|
| Alert name | `alertname` | `OpenSearchSearchLatencyCritical` |
| Domain | `dimension_DomainName` | `production-0001-es-typeahead` |
| Region | `awsRegion` | `us-east-1` |
| Account ID | `awsAccountId` | `992382387429` |

If any required field is missing, ask the user.

---

## 2. Run the Diagnostic Script

Run the script directly using the Bash tool — **do not create any files**:

```bash
bash skills/platform-cloud/devops-oncall-opensearch/scripts/os-diag.sh \
  --domain "<dimension_DomainName>" \
  --region "<awsRegion>" \
  --account-id "<awsAccountId>" \
  --alert "<alertname>"
```

The script accepts these parameters:

| Parameter | Required | Source |
|---|---|---|
| `--domain` | Yes | `dimension_DomainName` label |
| `--region` | Yes | `awsRegion` label |
| `--account-id` | Yes | `awsAccountId` label |
| `--alert` | No | `alertname` label (default: `manual`) |
| `--terragrunt-path` | No | Auto-detected from domain name |
| `--profile` | No | Auto-detected from account ID |

The script is **read-only** — it only queries CloudWatch metrics.

---

## 3. Interpret the Output

The script prints a metric table and an **RCA VERDICT** (OK / WARNING / CRITICAL).

**Present the results to the user** with:
1. The verdict and which thresholds breached
2. The likely root cause based on the pattern below
3. The terragrunt config path for remediation

### Common RCA Patterns

| Finding | Likely Cause | Remediation |
|---|---|---|
| Only SearchLatency high, everything else OK | Transient slow query | Check slow query logs; consider query optimization |
| FreeStorageSpace < 20000 MB | Disk filling up | Increase `volume_size` in `global/opensearch/typeahead/cluster.yaml` or cell-specific override |
| JVMMemoryPressure > 80% | GC pressure | Scale instance type (e.g. r7g.large → r7g.xlarge) in `cluster.yaml` |
| CPUUtilization > 75% | Compute bottleneck | Add data nodes or scale instance type |
| ClusterStatus.red > 0 | Shard allocation failure | Check for node failures, disk watermarks |
| SearchRate spike + high latency | Traffic surge | Scale out or add caching |
| IndexingRate spike + high latency | Bulk indexing competing with search | Throttle indexing or schedule off-peak |

---

## 4. Alert Rules Reference

All 8 alerts match `dimension_DomainName=~".*typeahead.*"` with 5m evaluation:

| Alert | Metric | Threshold | Severity |
|---|---|---|---|
| `OpenSearchRedStatusCritical` | ClusterStatus.red max | > 50 | critical |
| `OpenSearchRedStatusWarning` | ClusterStatus.red max | > 10 | warning |
| `OpenSearchYellowStatusWarning` | ClusterStatus.yellow max | > 30 | warning |
| `OpenSearchFreeStorageWarning` | FreeStorageSpace min | < 20000 MB | warning |
| `OpenSearchFreeStorageCritical` | FreeStorageSpace min | < 5000 MB | critical |
| `OpenSearchSearchLatencyCritical` | SearchLatency avg | > 0.75s | critical |
| `OpenSearchCPUUtilizationCritical` | CPUUtilization avg | > 95% | critical |
| `OpenSearchCPUUtilizationWarning` | CPUUtilization avg | > 75% | warning |

See [references/alert-rules.md](references/alert-rules.md) for full PromQL expressions and cluster config.

---

## 5. Domain → Terragrunt Mapping

The script auto-detects the path. For reference:

**Cell-based:** `{env}-{cell}-es-typeahead` → `aws/{env}/dplane/{region}/cells/{cell}/apps/typeahead/opensearch/terragrunt.hcl`

**Legacy:**

| Domain | Path |
|---|---|
| `typeahead-os-production` | `hiredscore/aws/us-east-1/opensearch/typeahead-service/production/terragrunt.hcl` |
| `typeahead-os-production_qa` | `hiredscore/aws/us-east-1/opensearch/typeahead-service/production_qa/terragrunt.hcl` |
| `typeahead-os-production_de` | `hiredscore/aws/eu-central-1/opensearch/typeahead-service/production_de/terragrunt.hcl` |

**Global config (all cells):** `global/opensearch/typeahead/cluster.yaml`

---

## 6. Account ID → AWS Profile

| Account ID | Profile | Environment |
|---|---|---|
| `992382387429` | `production` | Production dplane |
| `273354670651` | `preprod` | Preprod dplane |
| `703671905811` | `dev-dplane` | Dev dplane |
| `749425658711` | `legacy` | Legacy |

Override with `--profile` if the user's profile names differ.

---

## 7. Prerequisites

| Tool | Purpose |
|---|---|
| `aws` CLI v2 | CloudWatch API queries |
| `jq` | JSON parsing |
| `bc` | Threshold arithmetic |
