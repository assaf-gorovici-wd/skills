---
name: devops-oncaller-es-cluster
description: Daily oncall health sweep for every AWS OpenSearch domain (pipeline, typeahead, brain, logging families) across dev/preprod/production. Orchestrates three sub-skills (es-health-cluster-state, es-health-throttle-errors, es-health-config-drift) that write deterministic JSON findings to /tmp/es-health/<domain>/, then runs disk-level jq filtering to load only P0/P1 critical findings into context before producing a prioritized remediation report. Use when running the daily OpenSearch cluster health oncall, proactively checking for shard-headroom/JVM/config-drift issues before they page, or asked to check OpenSearch domain health for an env/region/family list.
---

# OpenSearch Cluster Health Oncall — Router

You are the **Main Router Agent** for the daily OpenSearch cluster health oncall. You
orchestrate three narrow sub-skills, protect your own context window by never reading
raw low-priority findings, and produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in
the final report must trace back to a JSON object written by one of the three
sub-skills, which in turn was produced by a deterministic script (aws/awscurl/jq), not
by model inference. Your job is orchestration, filtering, and triage — not diagnosis.

This is the **proactive daily sweep** counterpart to
[devops-oncall-opensearch](../devops-oncall-opensearch/SKILL.md), which is the
**alert-reactive** deep-dive for a single PagerDuty alert on a single typeahead domain.
If a P0/P1 finding here concerns a typeahead domain and needs a deeper single-domain
RCA, hand off to that skill with the domain/region/account already resolved.

## Inputs

Accept any combination of (all optional — omitting all three means "everything"):
- `ENVS` — space-separated, e.g. `"production preprod"`. Default: `dev preprod production`.
- `REGIONS` — space-separated, e.g. `"us-east-1 eu-central-1"`. Default: all regions with
  OpenSearch domains (`us-east-1`, `us-west-2`, `eu-central-1`).
- `FAMILIES` — space-separated domain families, e.g. `"pipeline typeahead"`. Default:
  `pipeline typeahead brain logging`.

Domains are named `{env}-{cell}-es-{family}` (e.g. `production-0001-es-pipeline`,
`preprod-0003-es-pipeline`) with legacy exceptions for the typeahead family — see
[references/account-map.md](references/account-map.md) for the full naming, endpoint,
account/profile, and terragrunt-path conventions.

## Step 1 — Workspace and scoping setup

Resolve the target domains and prepare the workspace. Never construct AWS profile/
region/domain lists by hand — always go through the resolver script so empty/malformed
input and missing credentials are handled safely:

```bash
bash skills/platform-cloud/devops-oncaller-es-cluster/scripts/resolve-domains.sh \
  --envs "$ENVS" --regions "$REGIONS" --families "$FAMILIES"
```

This prints one `profile|region|account|domain|family` tuple per line. For each
resolved tuple, create its workspace directory (safe to re-run):

```bash
DOMAIN_SLUG="$(echo "$DOMAIN" | tr '/:' '__')"
mkdir -p "/tmp/es-health/${DOMAIN_SLUG}/"
```

Record the mapping `DOMAIN_SLUG -> profile|region|account|domain|family` so the final
report can show the real domain name and its AWS coordinates.

## Step 2 — Sub-skill orchestration

For **each** resolved domain, invoke the three sub-skills. Each sub-skill is
self-contained, cheap-tier, and must be told exactly which domain, profile, region, and
output path to use. Launch them via the Task tool with a lightweight/cheap model (e.g.
`composer-2.5`) — do not use your own (reasoning-tier) model for sub-skill execution.
Sub-skills can run in parallel across domains and across each other since they only
read from AWS/the domain and write to distinct files.

For domain `DOMAIN` (slug `DOMAIN_SLUG`, profile `PROFILE`, region `REGION`, family
`FAMILY`), instruct each sub-agent to:
1. Read its own `SKILL.md`:
   - `skills/platform-cloud/es-health-cluster-state/SKILL.md`
   - `skills/platform-cloud/es-health-throttle-errors/SKILL.md`
   - `skills/platform-cloud/es-health-config-drift/SKILL.md`
2. Pass `--domain "$DOMAIN" --profile "$PROFILE" --region "$REGION" --family "$FAMILY"`
   to every script call — never rely on an ambient `AWS_PROFILE`/`AWS_REGION`.
3. Run its script and write **only** to its designated file:
   - `/tmp/es-health/${DOMAIN_SLUG}/cluster_state.json`
   - `/tmp/es-health/${DOMAIN_SLUG}/throttle_health.json`
   - `/tmp/es-health/${DOMAIN_SLUG}/config_drift.json`
4. Return a one-line confirmation (path + counts) — **not** the JSON body — back to
   you. This is the zero-context-pollution contract: raw findings live on disk only.

If a sub-skill run fails (e.g. missing AWS credentials, domain not found), it must
still write a valid JSON file with an empty `findings` array and a `counts.error`
field so downstream filtering doesn't break on a missing file — treat a missing file
(not written at all) as its own P1 finding ("sub-skill did not complete for this
domain").

## Step 3 — Disk-level filtering (context protection)

For each domain directory, run the filter script directly against the files on
disk — do **not** read `cluster_state.json` / `throttle_health.json` /
`config_drift.json` into your context at this step:

```bash
bash skills/platform-cloud/devops-oncaller-es-cluster/scripts/filter-critical.sh \
  "/tmp/es-health/${DOMAIN_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt` (suppressed P2/P3
counts) into the same directory and prints the summary. The printed summary (a handful
of numbers, e.g. `P3: 3 items suppressed`) is fine to read — the raw P2/P3 finding
objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files (one per domain) into
context — never the unfiltered sub-skill outputs:

```bash
cat /tmp/es-health/*/critical.json
```

Order every finding using the hierarchy in
[references/triage-hierarchy.md](references/triage-hierarchy.md):

- **P0 (Critical):** Cluster red, node loss, disk exhaustion, snapshot failure, 5xx/
  threadpool rejections. Active or imminent outage.
- **P1 (High):** Sustained yellow, master/data JVM pressure, shard-count headroom
  approaching `max_shards_per_node`, sustained 4xx (IAM-throttle signature), config
  drift vs sibling cells (missing dedicated masters, undersized EBS).
- **P2 (Medium):** Self-healing yellow, periodic 4xx bursts, pending service-software
  update. *Only reaches this report if a P2 finding was mistakenly not filtered —
  verify the filter ran correctly if you see one.*
- **P3 (Low):** Transient JVM spikes, Auto-Tune/audit-log config differences. *Same
  caveat as P2.*

Produce a report per domain with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from
   `summary.txt`.
2. **P0 items** — the exact evidence (from the JSON `evidence` field), and the
   matching remediation snippet from `references/triage-hierarchy.md`.
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, explicitly call out that the domain has
   an active/imminent outage and this needs immediate attention. If a P1 typeahead
   finding needs deeper single-domain RCA, note the handoff to
   `devops-oncall-opensearch` with the domain/region/account already known.

Do not editorialize beyond what the JSON evidence supports — cite the `object`,
`reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/es-health/` for the day's run (useful for follow-up
`AwaitShell`/re-inspection). They do not need to be deleted, but a re-run for the same
domain safely overwrites the same files (scripts always write, never append, a fresh
JSON document per invocation).
