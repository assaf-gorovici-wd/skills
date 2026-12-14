# vmagent Persistent-Queue Alerts — Reference

Synthesized from mined production Slack alert JSON (`alert-groups-vmagent-observability-pipeline.md`
and per-alert-type samples for `PersistentQueueIsDroppingData` and
`PersistentQueueRunsOutOfSpaceIn4Hours`) plus a repo audit of
`k8s_resources`/`gitops` for how `vmagent-victoria-metrics` is deployed. Use this as the
authoritative priority ladder and operational context for
`devops-oncall-vmagent-queue` — do not re-derive it from first principles during a live
incident.

## What vmagent's persistent queue is

`vmagent-victoria-metrics` (namespace `victoria-metrics`) is deployed via the
victoria-metrics-operator `VMAgent` CRD (chart `victoria-metrics-k8s-stack`, wrapped by
`infra-references/victoria-metrics/helm`). It scrapes targets and forwards samples to
**3 remote-write destinations** in the base config:

| URL index | Destination | Notes |
|---|---|---|
| 0 | Internal `vmsingle` (long-term storage) | Implicit, chart-wired when `vmsingle.enabled: true` |
| 1 | `groundcover-sensor-custom-metrics.groundcover-sensor.svc:8429` | In-cluster Groundcover sensor |
| 2 | Workday Pharos ingestion (`metrics-ingestion.produs.us.wdpharos.io` prod/preprod, `api-ingestion.dev.wdpharos.io` dev) | Filtered to `wd_owner=hiredscore` series; alert data's `2:secret-url` label is this destination, redacted by vmagent/vmalert internally (not a repo-managed secret) |

When a remote-write destination is slow, unreachable, or rejecting writes, vmagent
cannot drain samples fast enough and buffers them on local disk in a **per-destination
persistent queue** — the mechanism these alerts monitor.

**Important operational gap (confirmed by repo audit, 2026-08):** vmagent has **no
dedicated PVC or sized `emptyDir`** for this queue anywhere in `k8s_resources`/`gitops`
(unlike `vmsingle`'s 200Gi PVC or `alertmanager`'s 20Gi PVC). The queue directory
(`/tmp/vmagent-remotewrite-data/persistent-queue/<url-index>_<hash>/`) lives on the
pod's **ephemeral root filesystem / node disk**. There is also no
`-remoteWrite.maxDiskUsagePerURL` flag set, so vmagent runs on the upstream default cap
(1GiB per remote-write URL as of the deployed chart version) rather than an
explicitly-tuned value. This means:
- "Running out of space" is really about **node/pod ephemeral-storage pressure**, not a
  resizable volume — you cannot just `kubectl patch pvc` your way out of it.
- The queue can also be starved by **other pods on the same node** consuming disk, not
  just vmagent's own backlog.

## Alert 1 — `PersistentQueueIsDroppingData` (P0, active data loss)

- **PromQL (exact, from the alert's own "Query" button):**
  ```
  sum(increase(vm_persistentqueue_bytes_dropped_total[5m])) without(path) > 0
  ```
- **Fires when:** vmagent's queue has already exceeded its disk cap and started
  discarding buffered bytes in the last 5m window (alert description reports the 10m
  total, e.g. "dropped 155.8Mi ... for the last 10m").
- **Labels (constant):** `alertgroup=vmagent`, `severity=critical`, `owner=ops`,
  `namespace=victoria-metrics`, `job=vmagent-victoria-metrics`, `container=vmagent`.
  Variable: `instance` (pod IP:8429), `cluster`, `environment`, `cell`, `awsRegion`.
- **Observed scope (mined sample, n=3):** one-off firings, no bursts — 2 dev
  (`cplane-dev-us-west-2`, `dev-1001`), 1 production (`production-cicd`). Distributed
  across clusters, not concentrated.
- **Meaning operationally:** this is the **worse** of the two stages — actual metric
  sample loss has already occurred for whichever remote-write destination is backed up.
  There is no way to recover the dropped samples; the goal is to stop further loss and
  confirm the destination's health.

## Alert 2 — `PersistentQueueRunsOutOfSpaceIn4Hours` (P1, early warning)

- **PromQL (exact, from the alert's own "Query"/"Dashboard" buttons, URL-decoded):**
  ```
  (
    (
      sum(vm_persistentqueue_free_disk_space_bytes) by (job, instance, path, cluster)
      /
      (sum(deriv(vm_persistentqueue_bytes_pending[1m])) by (job, instance, path, cluster) > 0)
    )
    * on(job, instance, path, cluster) group_left(url)
      ((vmagent_remotewrite_pending_data_bytes * 0) + 1)
  ) < 14400
  ) > 0
  ```
  In plain terms: `free_disk_space_bytes / growth_rate_bytes_per_sec < 14400s (4h)`,
  restricted to series where the queue is actually growing (`deriv(...) > 0`), joined to
  attach the `url` label for identifying the specific stuck destination.
- **Fires when:** projected time-to-exhaustion for the persistent-queue disk is under 4
  hours, i.e. the queue is actively growing because a remote-write destination is
  unavailable or too slow to keep up.
- **Labels (constant):** `alertgroup=vmagent`, `severity=critical`, `owner=ops`.
  Variable/notable: `path` (queue subdir on disk, e.g.
  `/tmp/vmagent-remotewrite-data/persistent-queue/2_A0AA0379D038250D`), `url` (redacted
  destination identifier, e.g. `2:secret-url`), `instance`, `job`, `cluster`.
- **Observed scope (mined sample, n=1):** single firing, `cplane-dev-us-west-2`, one
  vmagent instance, one destination slot (index 2 — the Pharos ingestion endpoint per
  the base values). Highly localized in the sample, but this is the escalation
  precursor to Alert 1 for the *same* destination/queue.
- **Meaning operationally:** early warning — no data lost yet, but will be within ~4h
  if the destination isn't fixed or the growth stops. This is the alert you want to act
  on *before* it becomes `PersistentQueueIsDroppingData`.

## Escalation relationship

Both alerts are two stages of **the same failure mode**: a remote-write destination
(most likely the Pharos ingestion endpoint, url index 2, given the one mined sample) is
slow/unreachable, so vmagent's per-destination persistent queue grows unboundedly on
local disk. `PersistentQueueRunsOutOfSpaceIn4Hours` fires first (queue growing, capacity
risk); if unresolved, `PersistentQueueIsDroppingData` fires next (capacity exceeded,
active loss).

## Remediation priorities

| Priority | Alert analog | What to check first |
|---|---|---|
| **P0** | `PersistentQueueIsDroppingData` | 1) Identify which remote-write URL/index is backed up (`path`/`url` label, or `per_remote_write_url_kb` from `check-disk-usage.sh`). 2) Check that destination's health directly (Pharos ingestion / Groundcover sensor / vmsingle) — is it down, rate-limiting, or rejecting auth? 3) If the destination is healthy but vmagent itself is under-resourced (CPU-throttled, OOM near limit), check `kubectl top pod -n victoria-metrics` and recent restarts. 4) This is **not** generally fixed by restarting vmagent — the destination or capacity issue must be addressed, or the alert will recur. |
| **P1** | `PersistentQueueRunsOutOfSpaceIn4Hours` | Same destination-health checks as P0, but you have a runway — prioritize confirming/escalating the remote-write destination owner before the queue actually fills. Also worth flagging: since there's no `-remoteWrite.maxDiskUsagePerURL` cap or PVC configured (see gap above), consider proposing one in `k8s_resources` if this alert recurs, so future incidents fail predictably (bounded queue) instead of consuming shared node disk. |
| **P2** | collection error (this skill's own scripts, not a real vmagent alert) | `kubectl exec`/metrics-scrape failed — re-run manually; don't conclude "healthy" from a collection failure. |

## Known limitation of this skill's local metrics collection

`check-queue-metrics.sh` takes a **point-in-time** snapshot of `/metrics` counters —
it cannot itself compute a 5m `increase()` or 1m `deriv()` rate like the real Prometheus
rules do. `triage-findings.sh` therefore uses conservative proxies (dropped-bytes
counter > 0 at all, or filesystem capacity >= 80% while pending bytes are non-zero) to
flag P0/P1 candidates deterministically from a single scrape. For the authoritative,
rate-based verdict, always cross-check against the live PromQL above in
Grafana/vmalert (see "Escalation" section of `SKILL.md`) before declaring an incident
resolved.
