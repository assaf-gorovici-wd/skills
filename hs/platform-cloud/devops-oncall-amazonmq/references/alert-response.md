# Amazon MQ / RabbitMQ Exporter Availability — Alert Response

Authoritative reference for `devops-oncall-amazonmq`. Mined from 8 sample
`ExporterAvailability` Slack alert payloads (`raw_attachment.actions` — the
exact Query/Silence/Runbook/Dashboard/Logs button URLs sent to on-call) plus
the VMRule source (`k8s_resources/infra-references/rabbitmq-aws-scraping/helm/values.yaml`)
and the Terraform broker module (`terragrunt/modules/aws/rabbitmq/`).

## Alert definitions (source of truth: `VMRule.yaml`, group `infrastructure`)

```yaml
RabbitAvailability:
  expr: min by (rabbitmq_cluster) (avg_over_time(up{job="rabbitmq-aws-cluster"}[10m])) < 0.2
  for: 5m
  labels: {owner: cj, severity: critical, rabbitmq_maintenance_suppression: "true"}

ExporterAvailability:
  expr: min by (rabbitmq_cluster) (avg_over_time(up{job=~"rabbitmq-aws-.*"}[10m])) < 0.2
  for: 5m
  labels: {owner: devops, severity: critical, rabbitmq_maintenance_suppression: "true"}
```

- **`RabbitAvailability`** only watches the primary `rabbitmq-aws-cluster` job
  (`/metrics` — the aggregated cluster-health family). If this fires, the
  broker's main endpoint itself is unreachable — treat as a real broker
  outage.
- **`ExporterAvailability`** watches **all** `rabbitmq-aws-.*` jobs: `-cluster`,
  `-exchange`, `-exchange-metrics`, `-queue`, `-queue-coarse`,
  `-queue-delivery` — six scrape jobs against the *same* TLS targets
  (`:16001`-`:16003`) but different paths/params
  (`/metrics` vs `/metrics/detailed?family=...`). `ExporterAvailability` can
  fire while `RabbitAvailability` stays green if only one non-primary family
  query is failing (e.g. a transient AWS-side `/metrics/detailed` timeout or
  a broken `metricRelabelConfigs`), which is a config/query issue, not a
  broker-down issue.
- Both alerts require **>8 minutes** of scrape failure inside the 10m window
  (`avg_over_time(...) < 0.2` ≈ down > 8 of 10 minutes) before firing at
  `for: 5m` — a normal few-minute rolling maintenance reboot should not page.
  The `rabbitmq_maintenance_suppression: "true"` label is a secondary safety
  net, not an active Alertmanager inhibit rule (the fixed Sunday
  09:00–11:00 UTC inhibit window was removed because broker maintenance
  windows drift).

## Summary/description templates seen in the mined sample

| Field | Pattern |
|---|---|
| `summary` | `{rabbitmq_cluster} metrics scrape is down` |
| `description` (most clusters) | `One or more Amazon MQ Prometheus scrape jobs for {rabbitmq_cluster} are failing.` |
| `description` (DE production only, in the sample) | `One or more Amazon MQ Prometheus scrape jobs for {rabbitmq_cluster} have been failing for >8m (longer than a rolling maintenance reboot).` |

`{rabbitmq_cluster}` is either a short broker/service name (e.g.
`rabbitmq_production_1`, `rabbitmq_production_bg`,
`rabbitmq_production_integration-2`, `rabbitmq_production_pubsub`,
`rabbitmq_production_de_bg`, `rabbitmq_production_de_tmp`) or, for brokers
provisioned with a custom Route53 endpoint
(`create_custom_endpoint=true` in the Terraform module), a bare hostname like
`mq-brain-0004.preprod.omcomcom.com` / `mq-brain-0002.production.omcomcom.com`.

## Labels seen on every sample (common label set)

`alertname=ExporterAvailability`, `alertgroup=infrastructure.rules`,
`awsAccountId`, `awsRegion` (`us-east-1` or `eu-central-1` in the sample),
`cell`, `cluster` (the **k8s** cluster, e.g. `services-production-big`,
`services-production-de`, `production-0002`, `preprod-0004` — not to be
confused with `rabbitmq_cluster`), `environment` (`production`/`preprod`),
`groundcover_ds`, `owner=devops`, `rabbitmq_cluster`,
`rabbitmq_maintenance_suppression=true`, `severity=critical`.

## Action-button URL patterns (from `raw_attachment.actions`)

- **Query** / **Runbook** / **Dashboard** (all three point at the same
  Explore query in the sample): `min by (rabbitmq_cluster) (avg_over_time(up{job=~"rabbitmq-aws-.*"}[10m])) < 0.2` or the equivalent `sum by (rabbitmq_cluster) (up{job=~"rabbitmq-aws-.*"} != 1)`.
- **Silence**: `https://vmalertmanager-<cluster>.../#/silences/new?filter={awsRegion="<region>", cluster="<k8s-cluster>", alertname="ExporterAvailability"}`.
- **Logs**: `https://app.groundcover.com/logs?backendId=<backend>&src_cluster=<k8s-cluster>&search=ExporterAvailability`.

Use the Query URL's datasource (`groundcover-us-production-vm` /
`groundcover-eu-production-vm` / `groundcover-eu-preprod-vm`) to infer which
Groundcover backend/region a given `rabbitmq_cluster` lives on if you need to
query live metrics (this skill's scripts do not require Groundcover access —
the cached PromQL above is authoritative).

## Deployment architecture (where the pieces actually live)

- **Broker**: `aws_mq_broker` (Terraform module `terragrunt/modules/aws/rabbitmq/`)
  — engine `RabbitMQ` >= 4.x exposes native per-node Prometheus endpoints on
  ports `16001`/`16002`/`16003` (one per cluster node; single-instance
  brokers only expose `:16001`). No exporter sidecar exists — the plugin is
  built into the broker.
- **Scrape config**: `VMScrapeConfig` (one per `rabbitmq-aws-*` job) rendered
  by the ArgoCD Application `rabbitmq-aws-scraping-<name>`
  (`k8s_resources/infra-references/rabbitmq-aws-scraping/helm/`), deployed
  per-cluster under `k8s_resources/clusters/<k8s-cluster>/rabbitmq-aws-scraping/`.
  Targets are either the broker's native AWS endpoint
  (`b-<uuid>.mq.<region>.amazonaws.com:1600{1,2,3}`) or, for brokers with
  `create_custom_endpoint=true`, an internal NLB behind a Route53 record
  (`mq-<service>-<cell>.<env>.omcomcom.com`).
- **Auth**: scrape uses HTTP basic auth (`scrape_config.basicAuth`) backed by
  an `ExternalSecret` named `rabbitmq-exporter-password` (static username
  `exporter`, password from AWS Secrets Manager
  `<environment>/<cell>/mq-<service>`, same secret the Terraform module
  writes via `rabbitmq_secrets_manager`).
- **Alert rule**: `VMRule` (same Helm chart) — auto-discovered by vmalert.

## Root-cause playbook (ordered by likelihood in the mined sample)

1. **Rolling maintenance reboot / broker restart** — `BrokerState` is
   `REBOOT_IN_PROGRESS` or similar. Self-heals; only escalate if it exceeds
   the ~10m alert window by a wide margin (matches
   `rabbitmq_maintenance_suppression`). Check
   `aws mq describe-broker` state and the configured
   `maintenanceWindowStartTime` (default `SUNDAY 07:00 UTC`).
2. **Network reachability from the scraper** — security group, NLB target
   health (for custom-endpoint brokers), or DNS resolution issue between
   vmagent's cluster and the broker/NLB. Confirmed via the direct TLS probe
   in `scripts/check-scrape-config.sh`.
3. **Exporter/scrape-config misconfiguration** — `ExternalSecret` out of
   sync (stale password → 401 → counted as `up==0`), a broken
   `VMScrapeConfig` (bad `params.family` value causing every scrape to
   error), or the `rabbitmq-aws-scraping-<name>` ArgoCD app failing to sync
   after a values.yaml change.
4. **Genuine broker outage** — `BrokerState` not `RUNNING`/`REBOOT_IN_PROGRESS`
   (e.g. `CRITICAL_ACTION_REQUIRED`), or zero `BrokerInstances`. Also
   corroborated if `RabbitAvailability` (not just `ExporterAvailability`) is
   also firing for the same `rabbitmq_cluster` — check for that companion
   alert before declaring only a config issue.
5. **Credential rotation gap** — if AWS Secrets Manager rotated the broker's
   admin/exporter credentials but the `ExternalSecret` sync interval hasn't
   caught up yet, or the Terraform `mq_admin_user`/password `ignore_changes`
   lifecycle block left the broker and Secrets Manager out of sync.

## Related, not-portable alerts (do not confuse with ExporterAvailability)

`HighMemoryUsage`, `DataHighMemoryUsage`, `integrationHighMemoryUsage`,
`DiskLow`, `RabbitMQDiskNearLowWatermark`, `DataHighConnections` — these are
separate rules in the same `infrastructure`/`applicative-integration` VMRule
groups that fire on broker *load* metrics once the scrape itself is healthy;
they have their own runbook links in
`k8s_resources/infra-references/rabbitmq-aws-scraping/helm/values.yaml` and
are out of scope for this skill.
