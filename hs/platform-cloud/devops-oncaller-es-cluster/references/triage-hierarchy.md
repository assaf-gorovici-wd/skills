# Triage Hierarchy and Remediation Playbook

This is the authoritative priority ladder for `devops-oncaller-es-cluster`. Every
finding written by the three sub-skills carries a `priority` field that MUST be one of
`P0`, `P1`, `P2`, `P3`. Use this table (highest to lowest) to order the final report.

| Priority | Category | Source sub-skill | Blocks | Example causes |
|---|---|---|---|---|
| **P0 — Critical** | Cluster outage / data-loss risk | `es-health-cluster-state` | Indexing/search availability | `ClusterStatus.red`, node count below expected, `FreeStorageSpace < 5000 MB`, `AutomatedSnapshotFailure` |
| **P0 — Critical** | Request-layer outage | `es-health-throttle-errors` | Client requests | Sustained `5xx`, non-zero threadpool `*Rejected`, 4xx rate > 2% |
| **P1 — High** | Cluster stress / imminent outage | `es-health-cluster-state` | Nothing yet — early warning | Sustained yellow > 30 min, `MasterJVMMemoryPressure`/`JVMMemoryPressure` > 80%, `FreeStorageSpace < 20000 MB`, `CPUUtilization > 75%`, active primaries > 90% of `max_shards_per_node` |
| **P1 — High** | Client-facing throttling | `es-health-throttle-errors` | A subset of client requests | Sustained 4xx rate > 0.5% (IAM concurrent-identity throttle signature), `SearchLatency > 0.75s` |
| **P1 — High** | Config drift from baseline | `es-health-config-drift` | Nothing yet — capacity/resilience risk | Dedicated masters disabled where the global default enables them, node count/EBS size/throughput below sibling cells, engine version drift |
| **P2 — Medium** | Self-healing | `es-health-cluster-state` | Nothing — resolved within the check window | Yellow that returned to green within 30 min, transient JVM spikes |
| **P2 — Medium** | Periodic noise | `es-health-throttle-errors` | Nothing — matches known baseline pattern | Periodic ~50-min 4xx bursts seen across sibling cells, not sustained |
| **P2 — Medium** | Pending maintenance | `es-health-config-drift` | Nothing yet | Pending service-software update, `Processing: true`, a failed (but non-blocking) change-progress stage |
| **P3 — Low** | Cosmetic config difference | `es-health-config-drift` | Nothing | Auto-Tune enabled/disabled, audit-log config differences that don't affect capacity |

## Remediation snippets

### P0 — Cluster red / node loss / disk / snapshot failure
1. Confirm current state: `aws opensearch describe-domain --domain-name <domain> --profile <profile> --region <region>`.
2. If red: check `_cluster/health?pretty` (SigV4 required — `awscurl --service es`) and `_cat/shards?h=index,shard,prirep,state,node,unassigned.reason` for the specific unassigned/failed shards.
3. If `FreeStorageSpace < 5000 MB`: escalate immediately — indexing will start failing. Increase `volume_size` in the domain's terragrunt override or the family's `global/opensearch/{family}/cluster.yaml`, then `terragrunt apply` (blue/green update).
4. If `AutomatedSnapshotFailure > 0`: check IAM role/permissions for the snapshot repository and any recent domain-access-policy changes.
5. If node count is below the configured `instance_count` + `dedicated_master_count`: check for an in-progress blue/green update (`aws opensearch describe-domain-change-progress`) before assuming a node failure.

### P0 — Sustained 5xx / threadpool rejections
1. `_cat/thread_pool?v&h=node_name,name,active,queue,rejected` (SigV4) to identify which pool (write/search) and which node.
2. If a single node has all the queue/rejections: likely a hotspot from sticky client connections — see the `firehose-opensearch-oncaller` skill's rollover/reconnect playbook if the writer is a Firehose delivery stream, or force an index rollover for the affected write alias otherwise.
3. If all nodes are saturated: cluster-wide I/O saturation — check for a concurrent ISM warm/cold migration or a bulk full-sync workflow (see P1 shard-headroom pattern below) and consider scaling instance type/count.

### P1 — Shard headroom / master JVM pressure (production-0001-es-pipeline pattern)
**Signature:** yellow health, 1-2 unassigned replica shards, `MasterJVMMemoryPressure`
spiking to 80%+, active primaries approaching `max_shards_per_node` (default 1000),
correlated with a daily bulk-indexing CronWorkflow.
1. Check `elastic-sync` namespace CronWorkflows on the cell's EKS cluster for a run
   starting around the same time (`kubectl -n elastic-sync get cronworkflows`,
   commonly `cronwf-elastic-sync-full-req` at `15 5 * * *`).
2. Confirm via CloudWatch `IndexingRate` (Sum, 1-min) for a spike well above the 24h
   baseline (~12x is typical for a full requisition sync).
3. Check `_cluster/settings?include_defaults=true&filter_path=**.max_shards_per_node`
   and active primary shard count (`elasticsearch_cluster_health_active_primary_shards`
   via Groundcover, or `_cluster/health` `active_primary_shards`) — if within 10% of
   the limit, this is a leading indicator even if health is currently green.
4. If self-healing within ~30 min on every run: acknowledge, monitor the next
   scheduled run — no action needed.
5. If recurring/worsening: escalate to `@HiredScore/hsplatformdata` to size up
   dedicated masters (e.g. `c7g.large.search` → `c7g.xlarge.search`) in
   `global/opensearch/{family}/cluster.yaml`, or raise `max_shards_per_node` /
   reduce shard count per index for the sync workflow.

### P1 — Sustained 4xx / IAM concurrent-identity throttle (preprod-0003 pattern)
**Signature:** app-level HTTP 400 `"You have exceeded the number of permissible
concurrent requests with unique IAM Identities. Please retry."`, domain-wide 4xx rate
above baseline (~0.17%), flat request volume/CPU (rules out a load spike), zero
threadpool rejections (throttle happens before OpenSearch internals, at the SigV4/IAM
identity layer — there is no dedicated CloudWatch metric for it, `4xx` is the only
proxy).
1. Rule out an AWS-side config change: `aws cloudtrail lookup-events
   --lookup-attributes AttributeKey=ResourceName,AttributeValue=<domain>` and
   `AttributeKey=EventSource,AttributeValue=es.amazonaws.com` / `opensearchservice
   .amazonaws.com` in the onset window.
2. Rule out a load spike: compare `OpenSearchRequests` and `CPUUtilization` at onset
   vs the prior 24h baseline — flat means it's not traffic-driven.
3. Compare against sibling cells in the same env/family for node count / dedicated
   master config — a domain with fewer nodes has a smaller concurrent unique-IAM-
   identity budget. This is `es-health-config-drift`'s job; cross-reference its
   findings for this domain.
4. If drift is confirmed (this domain has dedicated masters disabled or fewer nodes
   than its siblings): open a terragrunt PR removing the cell-specific override so it
   inherits `global/opensearch/{family}/cluster.yaml` defaults, run `terragrunt plan`,
   then schedule the apply (triggers a blue/green domain update).
5. Post-apply: confirm `Nodes` in CloudWatch matches the sibling baseline and the 4xx
   rate returns toward the pre-onset baseline.

### P1 — Config drift vs global defaults / sibling cells
1. `es-health-config-drift`'s findings already name the specific setting and the
   sibling comparison — do not re-derive it, cite it verbatim.
2. Locate the cell-specific terragrunt override:
   `aws/{env}/dplane/{region}/cells/{cell}/opensearch/{family}/opensearch/terragrunt.hcl`.
3. Decide: was the override intentional (documented in a linked Jira ticket / commit
   message) or accidental drift? If accidental, remove it so the domain inherits
   `global/opensearch/{family}/cluster.yaml`. If intentional, note it in the report as
   "known, accepted drift" rather than escalating.
4. Any change to `cluster_config` (instance type/count, dedicated masters) triggers a
   blue/green update — always `terragrunt plan` first and schedule the apply for a
   low-traffic window.

### P2/P3 — Suppressed by design
These should not normally appear in the report (the filter script removes them). If
one does appear, verify `filter-critical.sh` ran correctly before treating it as a
real finding — mention it once as a one-line count, not a blocking item.
