---
name: jenkins-job-deprecation-msg
scope: platform-cloud
description: >-
  Deprecate Jenkins jobs during Jenkins-to-ops-workflows migration: set a red
  HTML banner on empty job descriptions and disable jobs across Jenkins servers.
  Dry-run by default; pass --apply to mutate. Use when deprecating Jenkins jobs,
  adding migration shutdown notices, or batch-disabling legacy Jenkins jobs.
---

# Jenkins Job Deprecation Message

Set a red HTML deprecation banner on Jenkins job descriptions (only when empty)
and disable jobs across one or more Jenkins servers. Defaults to **dry-run**;
pass `--apply` to write changes.

> **Complements, does not replace:** For full Jenkins-job → Argo Workflow
> scaffolding use `jenkins-to-ops-workflow-migration`. This skill only handles
> deprecation messaging and disabling on Jenkins.

---

## When to use

- Batch deprecation during Jenkins → ops-workflows migration
- Add a shutdown notice before removing legacy Jenkins jobs
- Disable jobs that are no longer needed after migration

---

## Prerequisites

| Requirement | Details |
|-------------|---------|
| `uv` | Run bundled scripts with `uv run --no-project --with requests` |
| Jenkins API tokens | Per-server env vars (see table below) |
| `HIREDSCORE_JENKINS_USERNAME` | Optional; defaults to robot user |

**Token env vars:**

| Server id | Token env |
|-----------|-----------|
| `jenkins-ng` | `HIREDSCORE_JENKINS_NG_TOKEN` |
| `eu-preprod` | `HIREDSCORE_JENKINS_EU_PREPROD_TOKEN` |
| `eu-production` | `HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN` |
| `us-preprod` | `HIREDSCORE_JENKINS_US_PREPROD_TOKEN` |
| `us-production` | `HIREDSCORE_JENKINS_US_PRODUCTION_TOKEN` |
| `us-west-production` | `HIREDSCORE_JENKINS_US_WEST_PRODUCTION_TOKEN` |

If `--server` is omitted, the script defaults to `eu-preprod` and `eu-production`.

---

## Workflow

1. **Dry-run** — run without `--apply`; review the tabular output (job not found / would set banner / would disable).
2. **Present results** — show the user the preview table.
3. **Apply** — on confirmation, re-run the same command with `--apply`.

---

## Default migration message

The script default `--message` is:

```text
We are working on migration from the Jenkins to ops-workflows, you can use the job but please disable it. We will check if it's in use before shutdown
```

Override with `--message` for a custom banner. Optional `--link` adds a single Argo
Workflow URL in the banner; `--links` (repeatable, `LABEL|URL`) renders multiple
labeled links instead and takes precedence over `--link`.

---

## Run the script

From the hs-ai-knowledge repo (or synced skill path):

```bash
cd skills/platform-cloud/jenkins-job-deprecation-msg/scripts
uv run --no-project --with requests --python 3.12 \
  python jenkins_deprecate_job.py \
  --job "<job-name>" \
  --server jenkins-ng --server eu-preprod --server eu-production \
  --server us-preprod --server us-production --server us-west-production
```

Multiple jobs — repeat `--job`:

```bash
uv run --no-project --with requests --python 3.12 \
  python jenkins_deprecate_job.py \
  --job "job-one" --job "job-two" \
  --server jenkins-ng --server eu-preprod
```

After dry-run review, add `--apply`:

```bash
# ... same flags ... --apply
```

### Per-server link sets

Different Jenkins servers often need different Argo Workflow links (e.g. a
US/NG server should link every relevant cell, while an EU-only server should
link only EU cells). Run the script **once per server** with a tailored
`--links` list:

```bash
# jenkins-ng: all legacy shared + all production cells
python jenkins_deprecate_job.py \
  --job "<job-name>" --server jenkins-ng \
  --links "legacy-preprod|https://argoworkflows-preprod.omcomcom.com/workflow-templates/<wf>" \
  --links "legacy-production|https://argoworkflows-prod.omcomcom.com/workflow-templates/<wf>" \
  --links "production-0001|https://argoworkflows-0001.production.omcomcom.com/workflow-templates/<wf>" \
  --apply --force-description

# eu-preprod: EU preprod cells only
python jenkins_deprecate_job.py \
  --job "<job-name>" --server eu-preprod \
  --links "preprod-0004|https://argoworkflows-0004.preprod.omcomcom.com/workflow-templates/<wf>" \
  --links "preprod-0006|https://argoworkflows-0006.preprod.omcomcom.com/workflow-templates/<wf>" \
  --apply --force-description
```

Use `--force-description` to overwrite a banner that was already set (e.g. to
correct an earlier run's link set) — normally the script leaves existing
descriptions untouched.

---

## Behavior notes

- **Banner** — set only when the job description is currently empty; existing descriptions are left unchanged (`already set, skipped`) unless `--force-description` is passed, which overwrites it (`would overwrite banner` in dry-run).
- **Links** — `--links LABEL|URL` (repeatable) renders a labeled link list; if omitted, `--link URL` renders a single unlabeled "View the Argo Workflow" link.
- **Disable** — always attempted on apply (even when description was skipped).
- **Not found** — jobs missing on a server show `job not reachable / not found` and are skipped safely (expected when a job exists only on some servers).
