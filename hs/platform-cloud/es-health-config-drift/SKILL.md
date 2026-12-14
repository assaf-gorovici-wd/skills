---
name: es-health-config-drift
description: Sub-skill of devops-oncaller-es-cluster that runs a deterministic aws/jq script comparing a single AWS OpenSearch domain's live describe-domain config (dedicated masters, node count, EBS size/throughput, engine version) against its sibling cells in the same env/region/family, classifying capacity-reducing drift (missing dedicated masters, fewer nodes, smaller EBS than siblings) as P1 and pending maintenance/config-change state as P2, and writes strict JSON to /tmp/es-health/<domain>/config_drift.json. Use only when invoked by the router as a lightweight sub-agent for one domain - do not run standalone unless explicitly asked to check a single OpenSearch domain's config drift against its siblings.
---

# OpenSearch Config Drift vs Sibling Cells (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the
script below for the domain you were given, write its JSON output to the exact path
you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/config-drift.sh` using fixed, deterministic sibling-comparison logic — your
job is to execute it correctly and confirm the file was written.

## Background: why sibling comparison, not just the global default file

`global/opensearch/<family>/cluster.yaml` in the `terragrunt` repo defines the
intended defaults per family, but per-cell terragrunt overrides can silently diverge
from it (as happened on `preprod-0003-es-pipeline`, where a 2025-10-27 change
disabled dedicated masters and shrank EBS via a cell-specific override that was never
reconciled with the global default). This script compares **live AWS config** against
**sibling cells in the same env/region/family** — this is deterministic, always
available (no repo checkout required), and is exactly the comparison that found the
preprod-0003 root cause. If you have local access to the `terragrunt` repo, you may
additionally cross-check the terragrunt path in
[../devops-oncaller-es-cluster/references/account-map.md](../devops-oncaller-es-cluster/references/account-map.md),
but this is optional context, not required for the script to run.

## Inputs you are given by the router

- `DOMAIN` — the OpenSearch domain name, e.g. `preprod-0003-es-pipeline`.
- `PROFILE` — AWS CLI profile for this domain's account.
- `REGION` — AWS region, e.g. `us-east-1`.
- `FAMILY` — domain family, e.g. `pipeline`.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/es-health/<domain_slug>/config_drift.json`.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the config-drift script:

```bash
bash skills/platform-cloud/es-health-config-drift/scripts/config-drift.sh \
  --domain "$DOMAIN" --profile "$PROFILE" --region "$REGION" --family "$FAMILY" \
  --output "$OUTPUT"
```

This runs `aws opensearch describe-domain` for the target domain, auto-discovers
sibling domains via `list-domain-names` (same profile/region, name ending in
`-es-<family>`, excluding itself), runs `describe-domain` for each sibling, and
compares:

| Check | Priority | Signal |
|---|---|---|
| Target has `DedicatedMasterEnabled=false` while the majority of siblings have it `true` | P1 | Missing dedicated masters — reduces concurrent-IAM-identity budget and resilience |
| Target's `InstanceCount + DedicatedMasterCount` is lower than the sibling median | P1 | Fewer total nodes than peers |
| Target's `EBSOptions.VolumeSize` or `Throughput` is lower than the sibling median | P1 | Undersized storage/throughput vs peers |
| Target's `EngineVersion` differs from the sibling majority | P2 | Version drift — check if intentional (staged upgrade) |
| `describe-domain-change-progress` shows `Status=FAILED` for the latest change | P2 | A previous config change didn't fully complete |
| `DomainStatus.Processing=true` | P2 | A blue/green update is currently in progress — informational, not a defect |
| No siblings found (single-node family in this env/region) | — | No finding; comparison is skipped, noted in the JSON as `siblings_checked: 0` |

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "config_drift.json written: $(jq '.counts' "$OUTPUT")"
```

4. Do not retry with a different domain/profile, attempt any remediation yourself
   (never call `update-domain-config`), or modify terragrunt files — you only observe
   and report.

## Output schema (written to `OUTPUT`)

```json
{
  "domain": "<domain>",
  "sub_skill": "config_drift",
  "generated_at": "<ISO-8601 UTC>",
  "siblings_checked": 2,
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
