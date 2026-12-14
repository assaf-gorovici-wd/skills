# ExternalDNS Triage Hierarchy and Remediation Playbook

Authoritative priority ladder and background for `devops-oncall-external-dns`.
Every finding written by `scripts/check-external-dns.sh` carries a `priority`
field that MUST be one of `P0`, `P1`, `P2`, `P3`. Source: alert-groups mining
of `ExternalDNSCloudflareNoRecentSync` (37 alerts) and `ExternalDNSRegistryErrors`
(13 alerts), cross-referenced with the live PrometheusRule definitions in
`k8s_resources/infra-references/external-dns/helm/values.yaml` and
`k8s_resources/infra-references/external-dns-cf/helm/values.yaml`.

## What ExternalDNS does here

Two independent controllers per cluster, deployed as onechart/Helm releases via
ArgoCD ApplicationSets (`k8s_resources/applications/common/all/external-dns*-application.yaml`):

| Controller | Namespace | Provider | Writes to | `job` label | Domain filters (examples) |
|---|---|---|---|---|---|
| `external-dns` | `external-dns` | `aws` (Route53) | AWS Route53 hosted zones | `external-dns` | `hiredscore.com`, `omcomcom.com`, per-env `*.cplane.omcomcom.com` |
| `external-dns-cf` | `external-dns-cf` | `cloudflare` | Cloudflare zones | `external-dns-cf` | per-env, e.g. `production.hiredscore.com`, `preprod.hiredscore.com` |

Both use the **TXT registry** (`registry: txt`) to record ownership of DNS
records they manage, so multiple clusters/controllers don't fight over the
same hostname. `external-dns-cf` sets a per-cluster `txtOwnerId: "cf-{cluster}"`;
`external-dns` sets `txtOwnerId: "{cluster}"`.

`external-dns-cf` runs as a **single replica per cluster** (confirmed via
HSDEV-47048 investigation notes embedded as a comment in the Helm values) and
is exposed to Karpenter node consolidation (`WhenEmptyOrUnderutilized`,
`consolidateAfter: 1m`), which evicts it routinely. This is the single most
important operational fact for triaging `ExternalDNSCloudflareNoRecentSync`:
**a pod eviction alone is not an incident** — only a sync gap that survives
past the 15-minute smoothing window is.

## Alert definitions (source of truth, verbatim from Helm values)

### `ExternalDNSCloudflareNoRecentSync` (37 observed alerts, `severity: critical`, `owner: devops`)

```promql
(
  (time() - max by (cluster) (last_over_time(external_dns_controller_last_sync_timestamp_seconds{job="external-dns-cf"}[15m]))) > 900
)
or (
  absent_over_time(external_dns_controller_last_sync_timestamp_seconds{job="external-dns-cf"}[15m]) == 1
)
```
`for: 5m`. Fires when the Cloudflare controller has not completed a
successful sync in **15+ minutes**, smoothed over a 15m window so that brief
(< 15m) Karpenter eviction gaps do not trip it (per the HSDEV-47048 tuning
comment — raw per-pod age can peak ~640s during a normal reschedule; smoothed
age observed peaking ~492s over 48h of healthy operation, so >900s is a real
signal).

**Operational meaning:** stale DNS records in Cloudflare — new/changed
Ingress or Service hostnames stop propagating. Not (usually) an outage of
already-published records, but new deploys / cell cutovers / ALB
replacements will not get their DNS updated until the controller recovers.

**Common causes (per alert description + HSDEV-47048 context):**
- Cloudflare API token expired, revoked, or rate-limited (shared token budget
  is ~1200 req/5min across all cluster instances — see `--provider-cache-time`
  and `--cloudflare-dns-records-per-page` tuning in values.yaml).
- Network egress issue from the cluster to Cloudflare's API.
- Orphaned TXT ownership records from a decommissioned cluster blocking
  updates for a hostname that a new/renamed cluster now needs to own.
- Pod crash-loop / repeated OOM (memory limit is 2Gi, request 64Mi — a genuine
  leak or a burst of API calls could still OOM under `policy: sync`).
- A genuine, longer-than-usual Karpenter consolidation gap (single replica,
  no PodDisruptionBudget shown in the reference values) stacking with a slow
  controller restart.

### `ExternalDNSRegistryErrors` (13 observed alerts, Route53 side; `ExternalDNSCloudflareRegistryErrors` is the CF-side sibling)

```promql
sum(rate(external_dns_registry_errors_total[1m])) by (cluster) > 0            # route53, for: 5m
sum(rate(external_dns_registry_errors_total{job="external-dns-cf"}[2m])) by (cluster) > 0   # cloudflare, for: 6m
```

**Operational meaning:** the controller reconciled a diff but **failed to
write it** to the registry (TXT records) or the provider. Every firing alert
in the mined dataset was `preprod` — no production hits were observed in the
sample window, but the rule applies identically in all environments.

**Common causes:**
- Route53: `route53:ChangeResourceRecordSets` throttling (account-wide 5 req/s
  quota — hence `--provider-cache-time=15m` and `--aws-zones-cache-duration=3h`
  tuning), IAM policy drift (see inline policy `AllowExternalDNSUpdates` in
  `k8s_resources/infra-references/external-dns/helm/values.yaml`), or a
  malformed/oversized record set.
- Cloudflare: invalid/expired `CF_API_TOKEN` secret (`cloudflare-api-token`,
  synced from AWS Secrets Manager key `cloudflare-api-zone-token`), zone-level
  rate limiting, or a record conflicting with an existing non-TXT record.

### `ExternalDNS(Cloudflare)SourceErrors` (related, not in the mined alert group, but same family)

```promql
sum(rate(external_dns_source_errors_total[1m])) by (cluster) > 0           # route53, for: 5m
sum(rate(external_dns_source_errors_total{job="external-dns-cf"}[2m])) by (cluster) > 0  # cloudflare, for: 6m
```

**Operational meaning:** errors reading *sources* (Ingress/Service objects
from the Kubernetes API) rather than writing to the DNS provider — usually
RBAC/connectivity to the K8s API, or a malformed annotation
(`external-dns.alpha.kubernetes.io/*`) / `fqdnTemplate`. Lower severity than a
registry write failure because existing DNS is not at risk, only new source
objects fail to reconcile.

## Priority ladder

| Priority | Category | Blocks | Example evidence |
|---|---|---|---|
| **P0 — Critical** | Controller pod down / crash-looping / OOMKilled / 0 pods matching | All DNS reconciliation for that provider on that cluster | `status.phase != Running`, restart count climbing, `lastState.terminated.reason == OOMKilled`, or the pod label selector returns 0 pods |
| **P1 — High** | Matches a firing production alert threshold | New/changed hostnames not propagating (sync stale) or writes failing | sync age > 900s, metric absent, `registry_errors_total` counter > 0, or logs show throttling/auth errors in the last 15m |
| **P2 — Medium** | Elevated but sub-threshold, or non-DNS-write error class | Nothing yet — early warning | sync age 300–900s, `source_errors_total` counter > 0, metrics endpoint unreachable (tooling gap, not necessarily the controller), TXT ownership conflict log line |
| **P3 — Low** | Expected transient, self-healing | Nothing | pod restarted within last 15m but currently `Running` and no accompanying P1 sync-age/error finding — almost certainly a Karpenter consolidation eviction |

## Remediation snippets

### P0 — Controller pod down
1. `kubectl --context <ctx> -n external-dns get pods -o wide` (or `-n external-dns-cf`).
2. `CrashLoopBackOff` / high restarts: `kubectl --context <ctx> -n <ns> logs <pod> --previous --tail=200` for the panic/fatal line.
3. `OOMKilled`: check actual usage vs the 2Gi limit (`kubectl --context <ctx> -n <ns> top pod`); a Cloudflare zone with a very large record set combined with `--cloudflare-dns-records-per-page=500` paging could spike memory — consider a temporary limit bump while root-causing.
4. 0 pods matching: check the Deployment/HPA directly (`kubectl --context <ctx> -n <ns> get deploy`) and the ArgoCD Application for that release (sync status, recent apply errors).
5. Escalate to devops on-call if the pod does not recover after `kubectl --context <ctx> -n <ns> rollout restart deployment/<ns>` — restart is a mitigation, not a fix.

### P1 — Sync stale / registry errors / auth-throttle in logs
1. Confirm it's not just a fresh eviction: re-run the check in 2-3 minutes — if the pod age is < 5m and sync age drops back under 900s, it self-healed (Karpenter).
2. If sustained: `kubectl --context <ctx> -n <ns> logs -l app.kubernetes.io/name=<ns> --since=15m --tail=200` and grep for the provider name (`Cloudflare`/`Route53`) plus `error`.
3. Cloudflare 429 / invalid token: verify secret freshness — `kubectl --context <ctx> -n external-dns-cf get secret cloudflare-api-token -o jsonpath='{.metadata.creationTimestamp}'`; rotate via the AWS Secrets Manager source (`cloudflare-api-zone-token`) if expired/revoked, not by hand-editing the K8s secret (ExternalSecret will overwrite it).
4. Route53 throttling: check for a recent burst of Ingress/Service churn cluster-wide (mass rollout, cell migration) that could exceed the 5 req/s account quota; if isolated to one cluster, check whether `--provider-cache-time`/`--aws-zones-cache-duration` flags are still present in the rendered Deployment (a values.yaml regression could have dropped them).
5. TXT ownership conflict: identify the record and its current TXT owner (`dig TXT <hostname>` or the provider console); if it's owned by a decommissioned cluster, coordinate manual cleanup — do not force-delete without confirming no live cluster depends on that hostname.
6. IAM `AccessDenied` (Route53 side only): confirm the ExternalDNS IRSA role still has `route53:ChangeResourceRecordSets` / `ListHostedZones` / `ListResourceRecordSets` per the inline policy in `k8s_resources/infra-references/external-dns/helm/values.yaml` — check for a recent IAM/OPA policy change in `terragrunt`.

### P2 — Elevated but sub-threshold
1. Sync age 300-900s: note it in the report but do not page; re-check next run.
2. `source_errors_total` > 0: `kubectl --context <ctx> -n <ns> logs -l app.kubernetes.io/name=<ns> --since=15m | grep -i 'source error'` — usually a malformed `external-dns.alpha.kubernetes.io/hostname` annotation on a specific Ingress/Service; identify and fix that object, not the controller.
3. Metrics endpoint unreachable: this is a tooling/network-policy gap in the check itself, not necessarily a controller problem — fall back to the pod-status and log-based findings for this cluster and note the gap.

### P3 — Expected transient (no action)
1. Confirm the restart timestamp lines up with a Karpenter consolidation event if you want full closure: `kubectl --context <ctx> get events -A --field-selector reason=Evicted --sort-by=.lastTimestamp | tail -5`.
2. Do not restart, escalate, or silence anything for a P3-only cluster — it is expected steady-state behavior of a single-replica controller.
