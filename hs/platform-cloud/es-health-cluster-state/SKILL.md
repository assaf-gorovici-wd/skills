---
name: es-health-cluster-state
description: Sub-skill of devops-oncaller-es-cluster that runs a deterministic aws/awscurl/jq script against a single AWS OpenSearch domain, checking CloudWatch cluster-status/node/disk/JVM/snapshot metrics plus live SigV4 shard-headroom (active primaries vs max_shards_per_node) to classify P0 (red, node loss, disk exhaustion, snapshot failure) and P1 (sustained yellow, JVM pressure, shard headroom, CPU) findings, and writes strict JSON to /tmp/es-health/<domain>/cluster_state.json. Use only when invoked by the router as a lightweight sub-agent for one domain - do not run standalone unless explicitly asked to check a single OpenSearch domain's cluster-state health.
---

# OpenSearch Cluster State Health (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the
script below for the domain you were given, write its JSON output to the exact path
you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/cluster-state.sh` using fixed, deterministic CloudWatch/API thresholds — your
job is to execute it correctly and confirm the file was written.

## Inputs you are given by the router

- `DOMAIN` — the OpenSearch domain name, e.g. `production-0001-es-pipeline`.
- `PROFILE` — AWS CLI profile for this domain's account.
- `REGION` — AWS region, e.g. `us-east-1`.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/es-health/<domain_slug>/cluster_state.json`.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the cluster-state script:

```bash
bash skills/platform-cloud/es-health-cluster-state/scripts/cluster-state.sh \
  --domain "$DOMAIN" --profile "$PROFILE" --region "$REGION" --output "$OUTPUT"
```

This queries CloudWatch `AWS/ES` metrics for the last hour (5-min buckets) —
`ClusterStatus.red|yellow|green`, `Nodes`, `FreeStorageSpace`, `CPUUtilization`,
`JVMMemoryPressure`, `MasterJVMMemoryPressure`, `MasterCPUUtilization`,
`AutomatedSnapshotFailure` — and, best-effort via SigV4 (`awscurl` if available,
otherwise skipped, never treated as fatal), live `_cluster/health` and
`_cluster/settings?include_defaults=true&filter_path=**.max_shards_per_node` to
compute shard headroom.

| Check | Priority | Signal |
|---|---|---|
| `ClusterStatus.red` max > 0 | P0 | Cluster red — shard allocation failure |
| Node count below `describe-domain`'s configured `instance_count + dedicated_master_count` | P0 | Node loss (unless a blue/green update is `Processing: true`) |
| `FreeStorageSpace` min < 5000 MB | P0 | Disk exhaustion imminent |
| `AutomatedSnapshotFailure` max > 0 | P0 | Backup failure |
| `ClusterStatus.yellow` max > 0 sustained across the full lookback window | P1 | Sustained yellow (not self-healing within the check window) |
| `MasterJVMMemoryPressure` or `JVMMemoryPressure` max > 80% | P1 | GC/heap pressure |
| `FreeStorageSpace` min < 20000 MB (and not already P0) | P1 | Disk filling up |
| `CPUUtilization` avg > 75% | P1 | Compute bottleneck |
| Active primary shards > 90% of `max_shards_per_node` (only if the SigV4 call succeeded) | P1 | Approaching the 1000-shard-per-node ceiling — the production-0001-es-pipeline precursor pattern |
| `ClusterStatus.yellow` max > 0 but returned to green within the window | P2 | Self-healing, informational only |
| Transient JVM spike below the 80% threshold | P2 | Not currently actionable |

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "cluster_state.json written: $(jq '.counts' "$OUTPUT")"
```

4. Do not retry with a different domain/profile, attempt any remediation yourself, or
   modify the domain — you only observe and report. If `awscurl` is not installed,
   skip the shard-headroom check and note it in the finding's `evidence` field rather
   than failing the whole script.

## Output schema (written to `OUTPUT`)

```json
{
  "domain": "<domain>",
  "sub_skill": "cluster_state",
  "generated_at": "<ISO-8601 UTC>",
  "findings": [
    {
      "priority": "P0",
      "object": "<domain>",
      "kind": "OpenSearchDomain",
      "reason": "...",
      "evidence": "...",
      "remediation": "..."
    }
  ],
  "counts": {"P0": 1, "P1": 0, "P2": 0, "P3": 0}
}
```
