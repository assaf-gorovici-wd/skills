---
name: es-health-throttle-errors
description: Sub-skill of devops-oncaller-es-cluster that runs a deterministic aws/jq script against a single AWS OpenSearch domain, checking CloudWatch 4xx/5xx/threadpool-rejection/latency metrics against baseline thresholds to classify P0 (5xx, threadpool rejections, high 4xx rate) and P1 (sustained 4xx above baseline - the IAM concurrent-identity throttle signature, high search latency) findings, and writes strict JSON to /tmp/es-health/<domain>/throttle_health.json. Use only when invoked by the router as a lightweight sub-agent for one domain - do not run standalone unless explicitly asked to check a single OpenSearch domain's request-layer health.
---

# OpenSearch Throttle / Error-Rate Health (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the
script below for the domain you were given, write its JSON output to the exact path
you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/throttle-errors.sh` using fixed, deterministic CloudWatch thresholds — your
job is to execute it correctly and confirm the file was written.

## Inputs you are given by the router

- `DOMAIN` — the OpenSearch domain name, e.g. `preprod-0003-es-pipeline`.
- `PROFILE` — AWS CLI profile for this domain's account.
- `REGION` — AWS region, e.g. `us-east-1`.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/es-health/<domain_slug>/throttle_health.json`.

## Background: the IAM concurrent-identity throttle

AWS OpenSearch enforces a per-domain limit on concurrent requests from unique IAM
identities. When exceeded, callers get an app-level **HTTP 400**: `"You have
exceeded the number of permissible concurrent requests with unique IAM Identities.
Please retry."` There is **no dedicated CloudWatch metric** for this — the domain-wide
`4xx` metric is the only proxy, and it aggregates every 4xx cause, not just this one.
A domain with fewer nodes (e.g. dedicated masters disabled) has a smaller concurrent
unique-IAM-identity budget and can show sustained failures while a sibling cell with
more nodes stays healthy under the same traffic pattern. Domain-wide `4xx`% baseline
observed on healthy preprod pipeline domains is **~0.17%**; sustained periods above
**0.5%** are the actionable signal, while periodic bursts every ~50 minutes are a
known benign pattern seen across sibling cells and should not alone trigger P1.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the throttle/error-rate script:

```bash
bash skills/platform-cloud/es-health-throttle-errors/scripts/throttle-errors.sh \
  --domain "$DOMAIN" --profile "$PROFILE" --region "$REGION" --output "$OUTPUT"
```

This queries CloudWatch `AWS/ES` metrics for the last hour (5-min buckets) — `4xx`,
`5xx`, `OpenSearchRequests`, `ThreadpoolWriteQueue`/`ThreadpoolSearchQueue` rejection
counters (best-effort, some domains don't publish these), `SearchLatency`,
`IndexingLatency`, `IndexingRate` — and computes the 4xx rate as a percentage of
`OpenSearchRequests`.

| Check | Priority | Signal |
|---|---|---|
| `5xx` sum > 0 sustained across the window | P0 | Server-side errors |
| Any threadpool `*Rejected`/queue-rejection metric > 0 | P0 | Requests actively being rejected inside OpenSearch |
| 4xx rate > 2% of requests | P0 | Severe throttling |
| 4xx rate > 0.5% of requests, sustained (not just one bucket) | P1 | IAM concurrent-identity throttle signature — see background above |
| `SearchLatency` avg > 0.75s | P1 | Search performance degradation |
| 4xx rate between the ~0.17% baseline and 0.5%, or only isolated bursts | P2 | Within/near the known periodic-burst baseline — not actionable alone |

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "throttle_health.json written: $(jq '.counts' "$OUTPUT")"
```

4. Do not retry with a different domain/profile, attempt any remediation yourself, or
   modify the domain — you only observe and report.

## Output schema (written to `OUTPUT`)

```json
{
  "domain": "<domain>",
  "sub_skill": "throttle_health",
  "generated_at": "<ISO-8601 UTC>",
  "findings": [
    {
      "priority": "P1",
      "object": "<domain>",
      "kind": "OpenSearchDomain",
      "reason": "...",
      "evidence": "...",
      "remediation": "..."
    }
  ],
  "counts": {"P0": 0, "P1": 1, "P2": 0, "P3": 0}
}
```
