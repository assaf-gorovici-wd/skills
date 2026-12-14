---
name: alpaca-dovah-onboarding
scope: platform-cloud
description: Active end-to-end orchestrator that operationalizes the canonical runbook for onboarding a service to Workday Alpaca via the Dovah sidecar, driving all three stages. Stage 1 (registration and identity) files the SPPR/CERT prerequisite tickets, provisions the per-service keystore + shared truststore in terragrunt (modules/aws/alpaca), registers ARNs via a fork PR to sppr/alpaca-publisher, and requests PagerDuty + Backstage from platform-cloud. Stage 2 (authorized services) tracks the CERT ticket that updates the Workday alpaca_services/services.json allowlist. Stage 3 wires the sidecar in gitops (onechart dovahSidecar + update-alpaca-dovah-values) and verifies the JWT exchange. Invokes the existing doer-skills, runs register scripts dry-run then real, pausing before each PR. Use when onboarding a NEW service to Alpaca/Dovah end to end, or when the user says "onboard <service> to alpaca/dovah" or "add dovah sidecar". For architecture use hs-alpaca; for sidecar config use dovah-sidecar.
---

# alpaca-dovah-onboarding

**Active orchestrator** for onboarding a HiredScore service to Workday Alpaca end
to end, until it authenticates through its Dovah sidecar. This skill *drives* the
process: gathers inputs, invokes the existing doer-skills in order, runs the
register scripts, and opens the PRs — pausing for your confirmation before every
side-effecting step (dry-run first, always).

> Canonical runbook (source of truth, keep in sync):
> [Onboarding a New Service to Workday Alpaca (End-to-End)](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681)
> (space HSINFRA). This skill operationalizes that page's **three stages**. For
> architecture read [`hs-alpaca`](../hs-alpaca/SKILL.md); for sidecar config read
> [`dovah-sidecar`](../dovah-sidecar/SKILL.md); for the knowledge-map view read
> [`alpaca-keystore-onboarding`](../alpaca-keystore-onboarding/SKILL.md).

---

## Mental model (30s)

- **Keystore** = the service's own signing identity. One **per (service, env,
  region)**. Sidecar SIGNS outbound HS→Workday JWTs.
- **Truststore** = shared root CA bundle. One **per (account, env, region)**.
  Sidecar VALIDATES inbound Workday→HS JWTs.
- Alpaca auth is **signed JWTs** (not raw mTLS); the Dovah sidecar does the crypto
  and exposes `localhost:50010` to the app.
- terragrunt creates **empty** secret containers; Workday **Alpaca Publisher**
  fills + rotates them once registered. ARNs are stable; only the value rotates.
- Being trusted is **two things**: register the ARNs (Stage 1) AND be added to the
  Workday **authorized-services allowlist** (Stage 2). Both are required.

## The three stages

```mermaid
flowchart TD
  I["Gather inputs (service, deployments: legacy vs cells,\nenv(s)+region(s), AWS profiles, gitops dir, SPPR/CERT ids)"] --> S1
  subgraph s1 [Stage 1 - Registration & Identity]
    S1["File SPPR + CERT (+ PLATSEC-18405, SPPR-201) tickets"] --> S1b["terragrunt: truststore (if new) + keystore -> apply -> PR"]
    S1b --> S1c["alpaca-publisher fork PR: register ARNs (dry-run->real)"]
    S1c --> S1d["Request PagerDuty + Backstage (platform-cloud) -> notify #sppr-public"]
  end
  subgraph s2 [Stage 2 - Authorized Services]
    S2["CERT ticket -> Workday alpaca_services/services.json allowlist -> notify approver"]
  end
  subgraph s3 [Stage 3 - Service wiring]
    S3["gitops: dovahSidecar.enabled + ARNs via update-alpaca-dovah-values -> PR"] --> V["Verify: validator + cert expiry metric + JWT round-trip"]
  end
  S1d --> S2 --> S3
```

## Delegation map (who does what)

| Step | Repo / system | Delegated skill / tool |
|---|---|---|
| Truststore (once per env+region) | terragrunt | [`alpaca-truststore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-truststore-create/SKILL.md) |
| Per-service keystore | terragrunt | [`alpaca-keystore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-keystore-create/SKILL.md) |
| Register truststore ARNs | alpaca-publisher | [`alpaca-publisher-register-truststore`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register-truststore/SKILL.md) |
| Register keystore ARNs | alpaca-publisher | [`alpaca-publisher-register`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register/SKILL.md) |
| PagerDuty + Backstage | platform-cloud team | request in Slack `#hs-ask-platform-cloud` |
| Authorized services allowlist | Workday (CERT) | CERT ticket → `PS/alpaca_services/services.json` |
| Dovah values (ARNs) | gitops | `update-alpaca-dovah-values` (+ `scripts/validate-dovah-values.sh`) |
| Enable sidecar + app wiring | gitops | [references/gitops-dovah-wiring.md](references/gitops-dovah-wiring.md) |

## Preconditions

1. Clones: `~/hiredscore/git/{terragrunt, alpaca-publisher (forked), gitops}`.
2. AWS profiles (account → typical profile): dev `703671905811` → `dev-dplane`,
   preprod `273354670651` → `preprod`, production `992382387429` → `production`,
   legacy `749425658711` → *(legacy profile)*. Verify with
   `aws --profile <p> sts get-caller-identity`.
3. `docker login` to Workday Artifactory for the sidecar image.
4. Access to Workday PagerDuty + Backstage; Slack `#sppr-public` and
   `#hs-ask-platform-cloud`.
5. A personal **fork** of `sppr/alpaca-publisher` (HS can't push directly).
6. GHE auth for opening the fork PR: `gh auth status --hostname ghe.megaleo.com`.
   If not logged in, both `gh pr create` and any GHE-integrated MCP PR-creation
   tool will fail with `401 Unauthorized`. Push the branch to your fork
   regardless (`git push -u origin <branch>`) and fall back to the manual GHE
   compare URL to open the PR in a browser:
   `https://ghe.megaleo.com/sppr/alpaca-publisher/compare/master...<your-ghe-user>:<branch>`.

## Inputs to gather (AskQuestion)

Ask only what you don't already know. Prefer concrete choices over free text.

1. **Service name** — `^[a-z][a-z0-9-]{1,40}$` (e.g. `screenit`).
2. **Which deployments?** — a service runs as **legacy** and/or **cell**
   deployments. This is **not** just env+region: it decides the terragrunt stack
   path **and** the gitops layout, and legacy + cell in the *same* env/region are
   **separate** keystores. Enumerate the actual targets (read
   `gitops/<service>/argo-application-set.yaml` + the `gitops/<service>/` folder)
   and confirm each:

   | Type | Deployment names (examples) | terragrunt keystore stack | gitops layout |
   |---|---|---|---|
   | **Legacy** (one Argo App per env/region) | `services-preprod`, `services-production-big` (prod us-east-1), `services-production-de` (prod eu-central-1) | `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/` (`/0000/`, `hiredscore-legacy-<env>-<region>`, EU prod `-de-`) | **A** — `<service>/<env>/dovah-values.yaml` |
   | **Cell** (numbered ApplicationSet cells) | `dev-0002`, `preprod-0003`, `production-0001` | `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` | **B** — `<service>/dovah-<env>.yaml` (region map) |

   Ask explicitly: *"Legacy (services-preprod / services-production-big /
   services-production-de …), cells (preprod-0003 / production-0001 …), or both?"*
3. **AWS profile(s)** for the target accounts (see Preconditions).
4. **gitops service directory** (`gitops/<service>/`).
5. **SPPR + CERT ticket ids** (or file them — 1.1).

---

## Stage 1 — Registration and identity

### 1.1 Tickets (lead time — file early)

Open the **SPPR** onboarding ticket + its **CERT** ticket. For a brand-new
service also file **PLATSEC-18405** (Register New Service With Alpaca) and
**SPPR-201** (Modify List of Services to an Existing Uber Actor). Cert validity
defaults to ~7 days, so file these first.

> **Hidden prerequisite gate:** an SPPR ticket that *adds a service to an
> existing uber actor* can itself be blocked on the service first being added
> to Workday's authoritative **Alpaca Services rpm** (`services.json` in
> `PS/alpaca_services`) **and that rpm version being deployed to Workday's Prod
> environment** — a separate internal deployment, not just a merged ticket/PR.
> This gate is not always spelled out in the ticket description; check the
> ticket's **comments** for confirmation of the rpm version and its Prod
> deployment status before assuming the 5-business-day SLA clock has started.

### 1.2 Provision keystore/truststore (terragrunt)

Per (env, region), skipping what exists:
1. If the shared truststore is missing, invoke **`alpaca-truststore-create`**.
2. Invoke **`alpaca-keystore-create`** (refuses unless the truststore exists).
3. `terragrunt run plan` (**3 to add** — KMS key, KMS alias, Secrets Manager
   secret; policy is inline) → **confirm** → `terragrunt run apply` (secret
   created **empty**). Set `TERRAGRUNT_NON_INTERACTIVE=true` (or pass
   `--non-interactive`) so provider/prompt steps don't hang.
4. PR: `HSDEV-XXXXX add alpaca keystore for <service> in <env>/<region>`.

> **Atlantis-gated repos (e.g. `HiredScore/terragrunt`):** if the stack files
> already exist in an open PR (someone else scaffolded it, or you're backfilling),
> the real apply usually happens via an `atlantis apply` PR comment, not a local
> `terragrunt run apply`. Atlantis assigns each project directory its own
> **server-side named Terraform workspace** (derived from the path), which is
> **distinct from the CLI's `default` workspace** a local apply would use — the
> two keep separate state files in the same S3 backend. If you (or anyone) ran a
> local apply on the same stack before Atlantis last planned it, Atlantis's cached
> plan will look stale and re-creating already-existing resources on `atlantis
> apply` can fail (`EntityAlreadyExists`/alias-exists errors). **Always comment
> `atlantis plan` fresh immediately before `atlantis apply`** and confirm the
> plan now shows `0 to add` for anything already applied out-of-band.

Naming (must match 1.3): per-tier keystore `<env>/<region>/<service>/alpaca/keystore`,
truststore `<env>/<region>/alpaca/truststore`; legacy uses the `/0000/` segment
and `hiredscore-legacy-<env>-<region>` (EU prod quirk `-de-`).

### 1.3 Register ARNs in alpaca-publisher (fork PR)

Without this the secrets stay empty forever. Fork setup + PR-template checklist:
see [`alpaca-keystore-onboarding`](../alpaca-keystore-onboarding/SKILL.md) §4.
1. Truststore (if 1.2 created one): **`alpaca-publisher-register-truststore`** →
   `scripts/add_hiredscore_truststore.py` **`--dry-run`** → show → **confirm** →
   real.
2. Keystore: **`alpaca-publisher-register`** → `scripts/add_hiredscore_keystore.py`
   **`--dry-run`** → show → **confirm** → real.
   Target `platsec_config/eng/` for dev, else `prod/`.
3. Push to your fork, open the PR (`SPPR-XXXXX: register alpaca <...>`), complete
   the upstream checklist, link the terragrunt PR.

### 1.4 PagerDuty + 1.5 Backstage (platform-cloud team)

Request in `#hs-ask-platform-cloud`: the team creates the **PagerDuty service**
(returns a Service ID) and registers/links the **Backstage** component. Required
before SPPR approval.

### 1.6 Notify #sppr-public

Post your fork PR in `#sppr-public` and ask SPPR for review/approval.

> Wait for merge + first rotation — the secret value appears only after Workday
> runs its rotation. Stage 3 gitops work can proceed in parallel but the JWT
> exchange won't succeed until this lands.

## Stage 2 — Authorized services

Being registered (Stage 1) is not enough — the service must also be **trusted**
by consuming Workday services.
1. The **CERT** ticket tracks the Authorized Services request.
2. On approval, the Workday-side allowlist
   [`PS/alpaca_services/services.json`](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json)
   is updated to include the service.
3. Notify the CERT approver so it can progress.

> **Verify skip (re-add / existing service):** before chasing a new CERT ticket,
> check whether the service is already on the allowlist — open
> [`services.json`](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json)
> and search for the service name (each consuming Uber Actor lists its trusted
> callers). Present + Stage 1 registered ⇒ **skip Stage 2**.

## Stage 3 — Service wiring (gitops) + verify

Follow [references/gitops-dovah-wiring.md](references/gitops-dovah-wiring.md):
1. **Enable** the sidecar: `dovahSidecar.enabled: true` (onechart explicit mode)
   in `gitops/<service>/helm/values.yaml`; set `config.alpaca.authorizedServices`;
   use the `extensions` IRSA ServiceAccount.
2. **Populate ARNs** — DELEGATE to **`update-alpaca-dovah-values`** (sources from
   alpaca-publisher, feeds the pod IAM policy). Note a service may use **either or
   both** gitops layouts, and **every** matching file must be updated:
   - **Layout A** (legacy Argo Applications): `<service>/<env>/dovah-values.yaml`
     (e.g. `production/`, `production-qa/`, `production-de/`).
   - **Layout B** (ApplicationSet cells): `<service>/dovah-<env>.yaml` (region map).

   The populate step is largely **manual** (hand-map ARNs from alpaca-publisher);
   only validation is scripted. Then:
   ```bash
   cd ~/hiredscore/git/gitops
   .cursor/skills/update-alpaca-dovah-values/scripts/validate-dovah-values.sh <service-dir>
   ```
   Do not PR until it exits `0` (it checks both layouts).
3. Bump the `onechart` dep in `helm/Chart.yaml` if required; app talks to
   `localhost:50010` for JWT create/validate.
4. PR: `HSDEV-XXXXX enable dovah sidecar + alpaca values for <service>`.

**Verify:** validator green; after deploy `service_cert_expiry_millis` present +
sidecar logs show keystore+truststore loaded; a JWT create+validate round-trip
succeeds. Optional chain check: `openssl x509 -noout -subject -issuer` on the
keystore leaf — its `Issuer` chains to a `Subject` in the truststore list.

> SUV caveat: Workday SUVs use the dev cert chain by default and won't validate
> against preprod/prod truststores — use the SUV launcher "Use PDX Alpaca".

---

## Decision tree — what to skip

```
Onboarding <service> in (env, region)?
├── Truststore for (account, env, region) exists?  No → create + register it
├── Keystore stack exists & applied?               No → create → register (1.2/1.3)
│                                                   applied but not in services.yml → register only (backfill)
├── Authorized-services approved (CERT)?            No → Stage 2
└── Sidecar wired in gitops?                        No → Stage 3
```

Register scripts are idempotent (`skipped (already present)`) — safe to re-run.

### Re-adding after a rollback (backfill)

A previously-onboarded service whose sidecar was rolled back (or was migrated
incorrectly) is **not** a clean net-new onboarding. Establish ground truth first,
then run only the missing steps:

1. **Skip net-new tickets** (PLATSEC-18405 / SPPR-201) and PagerDuty/Backstage —
   these usually already exist. Confirm the SPPR/CERT tickets are still open.
2. **Truststores** are shared per (account, env, region) — almost always already
   present. Verify, don't recreate.
3. **Keystores** may be missing even though gitops already has ARNs — a common
   failure mode is gitops values copied from another service pointing at KMS/
   secrets that were **never provisioned**. Confirm each keystore secret actually
   exists (`aws --profile <p> secretsmanager describe-secret --secret-id <name>`);
   if not, run 1.2 + 1.3 for that (env, region).
4. **Re-sync ARNs, don't trust existing gitops values.** After apply + register +
   first rotation, re-derive every dovah field from alpaca-publisher (Stage 3.2)
   — pre-rollback ARNs / secret suffixes may differ.
5. Enable the sidecar (`dovahSidecar.enabled: true`) only once the secrets are
   provisioned, registered, and rotated.

## Common pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| Secret empty after PRs merged | alpaca-publisher PR not merged / first rotation not run | Ping `#sppr-public` with the PR link |
| `ResourceNotFoundException` from register script | Partial apply (KMS made, secret not) | Re-run `terragrunt run apply`, re-run script |
| `AccessDenied` **or** `NotFoundException` (alias/secret not found) from register script | Wrong AWS profile — `NotFoundException` means the active profile resolved to a *different, valid* account, not that access was denied | Pass `--profile <p>`; verify `aws --profile <p> sts get-caller-identity` matches the account expected for that env |
| Atlantis re-creates an already-applied stack / `EntityAlreadyExists` on `atlantis apply` | Atlantis's cached plan predates a local/out-of-band apply on the same stack (separate named-workspace state vs. `default`) | Comment `atlantis plan` fresh right before `atlantis apply`; confirm `0 to add` for anything already applied |
| SPPR ticket stalls with no visible progress toward its SLA | Uber-actor modification gated on the service being deployed in Workday's Alpaca Services rpm to **Prod** — separate from the ticket/PR itself | Check ticket comments for the rpm version + Prod deployment status; ping the assignee/commenter for an update |
| `401 Unauthorized` opening the alpaca-publisher PR via `gh` or an MCP tool | Not authenticated against `ghe.megaleo.com` | Push the branch to your fork manually; open the PR via the browser compare URL instead |
| Sidecar can't read secret | Pod not on `extensions` IRSA SA / wrong `extensions.aws.dovah` ARNs | Fix via `update-alpaca-dovah-values`; re-validate |
| Our JWT accepted but Workday's rejected | Truststore not registered / wrong `rootCerts*` ARN | Re-check 1.3 truststore + dovah values |
| Trusted-but-unauthorized (registered, still rejected) | Stage 2 not done | Chase the CERT ticket / `services.json` |
| Legacy EU prod `-de-` name | Historical quirk | Scripts apply `hiredscore-legacy-production-de-eu-central-1` |

## Reference

- Canonical runbook: [Onboarding a New Service to Workday Alpaca (E2E)](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681)
- Knowledge map + fork-PR flow: [`alpaca-keystore-onboarding`](../alpaca-keystore-onboarding/SKILL.md)
- Architecture: [`hs-alpaca`](../hs-alpaca/SKILL.md) · Sidecar config: [`dovah-sidecar`](../dovah-sidecar/SKILL.md)
- gitops ARN mapping + validator: `update-alpaca-dovah-values` · gitops glue: [references/gitops-dovah-wiring.md](references/gitops-dovah-wiring.md)
- Module: [`terragrunt/modules/aws/alpaca/`](https://github.com/HiredScore/terragrunt/tree/master/modules/aws/alpaca) · Workday: [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher) · [`PS/alpaca_services`](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json)
