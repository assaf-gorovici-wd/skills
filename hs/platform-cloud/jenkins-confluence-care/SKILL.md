---
name: jenkins-confluence-care
description: >-
  Jenkins job deprecation hygiene: search Confluence for pages mentioning
  deprecated Jenkins jobs, update legacy job URLs to the replacement doc,
  run jenkins_deprecate_job.py to banner/disable jobs across servers, collect
  users who triggered the job, and draft Slack/email notification text.
  Use when deprecating a Jenkins job, cleaning up Integration Jenkins docs,
  or as a comms step after jenkins-to-ops-workflow-migration.
---

# Jenkins Confluence Care

End-to-end **deprecation hygiene** for a Jenkins job: find and update Confluence
documentation, disable the job with a deprecation banner, identify who used it,
and draft notification text for humans to send.

> **Complements:** [`jenkins-to-ops-workflow-migration`](../jenkins-to-ops-workflow-migration/SKILL.md)
> builds the Argo Workflow replacement. Run this skill once the workflow exists
> and you have a Confluence runbook URL. For fragile Confluence edits (inline
> comment markers), compose with [`hs-update-confluence`](../../org/hs-update-confluence/SKILL.md).

---

## Inputs

Collect before starting:

| Input | Required | Notes |
|-------|----------|-------|
| Jenkins job name(s) | Yes | Repeatable, e.g. `shovel_messages` |
| Canonical Jenkins URL(s) | Yes | Per job; path style may differ (`/job/` vs `/view/integration/job/`) |
| Replacement Confluence URL | Yes | Argo workflow runbook, e.g. `https://confluence.workday.com/display/HSCG/Integration+argo+workflows` |
| User lookback | No | Default **12 months**; allow `all-time` |
| Jenkins servers | No | Default all from `jenkins_lib.servers.JENKINS_SERVERS` + legacy `jenkins-hs` when `HIREDSCORE_JENKINS_HS_TOKEN` is set |

---

## Workflow overview

```mermaid
flowchart TD
  inputs[Inputs: job names, replacement Confluence URL, time window]
  search[Phase1: Confluence discovery]
  review[AskQuestion: pages to update]
  update[Phase2: Update Confluence links]
  deprecate[Phase3: jenkins_deprecate_job.py]
  users[Phase4: collect_job_trigger_users.py]
  notify[Phase5: Draft notification text]
  inputs --> search --> review --> update --> deprecate --> users --> notify
```

Do **not** skip **AskQuestion** gates before Confluence writes or `--apply` on deprecation.

---

## Phase 1 — Confluence discovery

See [references/confluence-search-patterns.md](references/confluence-search-patterns.md).

1. `GetMcpTools` → `search_confluence` on `user-confluence` before each call.
2. Per job, run text + CQL searches (job name, host variants, view paths).
3. Classify hits: **exact**, **legacy**, **conceptual**, **false_positive**.
4. Present a table: page title, space, URL, match class, job(s), notes.

**Do not edit** until Phase 2 is approved.

---

## Phase 2 — Confluence updates (gated)

**AskQuestion** before any write:

- Which pages to update
- Per job: exact replacement URL (preserve path style)

**Update mechanism:**

- Prefer Confluence MCP `manage_page` `update` with `mode: replace` for targeted table rows.
- Fall back to **`hs-update-confluence`** when `ac:inline-comment-marker` tags are present.
- Never bulk-edit **conceptual** pages without explicit approval.
- Re-read the page after update; confirm unrelated content unchanged.

Example `manage_page` call pattern:

```json
{
  "action": "update",
  "action_data": {
    "pageUrl": "https://confluence.workday.com/display/HSCG/Integration+Jenkins+jobs",
    "mode": "replace",
    "content": "<updated markdown or HTML table section only>"
  }
}
```

---

## Phase 3 — Jenkins deprecation

Use the existing script (do not duplicate REST logic):

```bash
uv run --with requests ~/.claude/.scripts/jenkins_deprecate_job.py \
  --job "<job>" \
  --server jenkins-ng \
  --server eu-production \
  --server eu-preprod \
  --server us-production \
  --server us-preprod \
  --server us-west-production \
  --link "<replacement Confluence URL>" \
  # omit --apply for dry-run; add --apply after user confirms
```

Script behavior:

- Sets a red HTML deprecation banner (with link to replacement doc) when description is empty.
- Disables the job on each server.
- Reports `not found` for servers without the job.

**Always dry-run first.** Apply only after user confirms.

---

## Phase 4 — Collect trigger users

Bundled script:

```bash
cd skills/platform-cloud/jenkins-confluence-care/scripts
uv run --no-project --with requests --python 3.12 collect_job_trigger_users.py \
  --job "<job>" \
  --months 12 \
  --dedupe-emails
```

Flags:

| Flag | Purpose |
|------|---------|
| `--job` | Repeatable job name |
| `--months N` | Lookback window (default 12) |
| `--all-time` | All builds |
| `--dedupe-emails` | Merge display names with matching emails |

Requires `HIREDSCORE_JENKINS_*_TOKEN` env vars per server (see
`jenkins-to-ops-workflow-migration` for the token list). Optional legacy host:
`HIREDSCORE_JENKINS_HS_TOKEN`.

Jenkins API lib (shared): `~/hiredscore/git/scripts/valeriy.soloviov/jenkins/jenkins_lib/`

---

## Phase 5 — Draft notification (human sends)

**Do not auto-send.** Produce copy-paste drafts for Slack and email.

Include:

- Job name(s) deprecated and Jenkins servers affected
- Replacement: Argo workflow name + Confluence runbook link
- Confluence pages updated (from Phase 2)
- Recipient list (deduplicated emails from Phase 4)
- Suggested email subject: `Jenkins job <name> deprecated — use Argo Workflow instead`

### Slack template

```
Heads up: Jenkins job `<job>` has been deprecated and disabled on:
- <server list>

Please use the Argo Workflow instead:
<Confluence runbook URL>

Updated Confluence pages:
- <page 1>
- <page 2>

Recipients (recent users): <comma-separated emails>
```

### Email template

```
Subject: Jenkins job <job> deprecated — use Argo Workflow instead

Hi,

The Jenkins job `<job>` has been deprecated and disabled across our Jenkins
servers (<server list>).

Please use the Argo Workflow documented here:
<Confluence runbook URL>

We updated these Confluence pages to reflect the change:
- <page 1>
- <page 2>

If you have questions, reach out to Platform Cloud.

Thanks,
<your name>
```

---

## Out of scope

- Auto-sending Slack/email/Jira/Confluence @mentions
- Migrating Jenkins job logic to Argo (see `jenkins-to-ops-workflow-migration`)
- Updating every tangentially related Confluence page without explicit approval

---

## References

- [Confluence search patterns](references/confluence-search-patterns.md)
- Deprecation script: `~/.claude/.scripts/jenkins_deprecate_job.py`
- User collector: `scripts/collect_job_trigger_users.py`
