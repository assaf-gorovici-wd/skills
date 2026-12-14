---
name: hs-onboard-new-service
scope: default
description: End-to-end guide for taking a new HiredScore service to production -- GitHub repo, AL2023 base image from Artifactory, ECR and webhook Argo workflows, the cicd build plus CD PR (metadata-multi.yaml and cd/), Workday Artifactory (Throg) repo onboarding, gitops ApplicationSet deployment, and a threat model -- plus a conditional Workday/Alpaca track covering the Alpaca Jira tickets (SPPR + CERT), the keystore terragrunt PR (applied by platform-cloud), the hs-service-metadata DynamoDB item, the alpaca-publisher instance PR, the Authorized Services allowlist, Dovah sidecar wiring, and CLM onboarding (PagerDuty + Backstage handled by platform-cloud). Use when a developer asks how to bring a new service to production, onboard a new microservice end to end, set up CI/CD and deployment for a new repo, or integrate a new service with Workday via Alpaca. Delegates to gitops-new-service-onboarding, alpaca-keystore-create, alpaca-publisher-register, dovah-sidecar, and hs-create-threat-model.
---

# New Service Onboarding (to Production)

Take a brand-new HiredScore service from an empty repo to running in production. This skill
is the **umbrella**: it sequences every step and delegates the deep work to focused skills
(`gitops-new-service-onboarding`, `alpaca-publisher-register`, `alpaca-keystore-create`,
`hs-create-threat-model`, and the `dovah-sidecar` skill).

Sources: [How to setup a new Service 101](https://confluence.workday.com/display/HSINFRA/How+to+setup+a+new+Service+101)
and, for the WD/Alpaca track, the MUST-READ runbook
[Onboarding a New Service to Workday Alpaca (End-to-End)](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681).

## How to use this skill

1. Work the **mainline** (steps 0-8) — required for **every** service.
2. After the gitops step, ask the single gate question: **does this service talk to Workday?**
   If yes, work the **WD/Alpaca track** (W1-W7). If no, you are done after step 8.
3. Each step below is a summary. Open the linked `references/*.md` for the full inputs,
   examples, and gotchas before acting.

```mermaid
flowchart TB
    subgraph M [Mainline - every service]
      M0["0. GitHub repo"] --> M1["1. AL2023 base image"]
      M1 --> M2["2. ECR workflow"]
      M2 --> M3["3. Webhook workflow"]
      M3 --> M4["4. cicd PR: build + CD"]
      M4 --> M5["5. WD Artifactory (Throg)"]
      M5 --> M6["6. gitops AppSet"]
      M6 --> M7["7. Threat model"]
      M7 --> M8["8. E2E test"]
    end
    M6 --> Q{"Talks to Workday?"}
    Q -->|no| DONE["Done"]
    Q -->|yes| W1
    subgraph W [Conditional - WD/Alpaca track]
      W1["W1. Alpaca Jira tickets"] --> W2["W2. Alpaca keystore PR"]
      W2 --> W3["W3. DDB hs-service-metadata PR"]
      W3 --> W4["W4. alpaca-publisher instance PR"]
      W4 --> W5["W5. Authorized Services (CERT)"]
      W5 --> W6["W6. Dovah sidecar + JWT verify"]
      W6 --> W7["W7. CLM onboarding"]
    end
```

## Progress checklist

Copy this and track as you go:

```
Mainline:
- [ ] 0. GitHub repo requested (+ it-observer-hs read access)
- [ ] 1. AL2023 base image from Artifactory
- [ ] 2. ECR repos created (wft-ecr-repository-creator)
- [ ] 3. Webhook created (wft-github-webhook-creator)
- [ ] 4. cicd PR merged (metadata-multi.yaml + cd/)
- [ ] 5. WD Artifactory repo onboarded with Throg (promote dev -> release works)
- [ ] 6. gitops AppSet PR merged
- [ ] 7. Threat model created + tracked
- [ ] 8. E2E test: merge -> build -> deploy verified
WD/Alpaca track (only if it talks to Workday):
NOTE: File W1 tickets right after step 6 — do NOT wait for steps 7-8 (cert lead time ~7 days).
- [ ] W1. Alpaca Jira tickets filed (SPPR + CERT [+ PLATSEC-18405 / SPPR-201])
- [ ] W2. Alpaca keystore terragrunt PR -> platform-cloud applied
- [ ] W3. hs-service-metadata DDB item PR -> platform-cloud applied
- [ ] W4. alpaca-publisher instance PR merged (ping #sppr-public)
- [ ] W5. Authorized Services: CERT approved -> services.json updated
- [ ] W6. Dovah sidecar wired + JWT verified
- [ ] W7. CLM onboarding (Pharos verified; PagerDuty + Backstage via platform-cloud)
```

---

## Mainline (every service)

Full detail: [references/cicd-onboarding.md](references/cicd-onboarding.md) and
[references/gitops-deployment.md](references/gitops-deployment.md).

### 0. GitHub repo

Request the repo in `#ask-platform-admin` (named after the service). Add `it-observer-hs`
as a **read** collaborator — the build's `git-sync` uses that account's SSH key and fails
on every build without it.

### 1. Base image — AL2023 from Artifactory

Workday policy: base images must be **AL2023-based and pulled from Workday Artifactory**.
Example: `docker-release-artifactory.workday.com/hiredscore/base/python-3-12-final-al2023:v0.2.0`
(built on [base-images](https://github.com/HiredScore/base-images)). Non-AL2023 images are
being removed going forward — do not introduce new ones.

### 2. ECR creation (workflow, not a manual call)

CRUCIAL — the build fails without ECR repos. **Submit the `wft-ecr-repository-creator` Argo
workflow** ([template](https://argoworkflows-cicd.omcomcom.com/workflow-templates/image-build-push/wft-ecr-repository-creator),
namespace `image-build-push`). Prepare the inputs and ask the developer to open the link and
click **Submit**:

- `ecr_base_name` — must equal `imageRegistry` in `metadata-multi.yaml`
- `create_base_repository: "true"`, `create_cache_mode: "ALL_ARCH_CACHE"`,
  `create_mutable_repository: "true"`, `scan_on_push: "true"`

Cache repos follow `{base}-cache-{arch}`. See
[references/cicd-onboarding.md](references/cicd-onboarding.md) for all inputs.

### 3. Webhook (workflow, not a manual call)

Same pattern: give the developer the `wft-github-webhook-creator` Argo template
([link](https://argoworkflows-cicd.omcomcom.com/workflow-templates/image-build-push/wft-github-webhook-creator),
namespace `image-build-push`) with inputs prefilled and ask them to **Submit**:

- `repository_name`, `operation: "CREATE_HOOK"`,
  `hook_endpoint_url: "https://image-build-push-cicd.omcomcom.com/push"`,
  `github_webhook_events: "push"`

### 4. cicd PR — build + CD in ONE PR

In [cicd](https://github.com/HiredScore/cicd), one PR adds **both** the build metadata and
the CD config (commit message tagged `[build]`):

- `repository-meta-data/{repo}/metadata-multi.yaml` — folder name MUST match the repo name.
- `cd/{service}/application.yaml` + `cd/{service}/values.yaml` — the CD sensors that bump the
  image tag in gitops.

Before writing the CD config, derive the gitops naming and **confirm with the developer**:
gitops folder = repo name, onechart container key = camelCase of the service. Full templates,
trigger rules (`[build]`, `[skip-build]`, `[force-build]`), the `yqScript`, and CODEOWNERS are
in [references/cicd-onboarding.md](references/cicd-onboarding.md).

### 5. Workday Artifactory — onboard the repo path with Throg

**Do this only after the first build has pushed an image to _dev_ artifactory** (step 4 merged +
one build run). The **Throg** Slack bot only lists images it has already discovered, and it takes
a **few hours** after that first dev push for the image to show up — before then the Throg Slack
modal has **nothing to select**. Once it appears, onboard the repo path (e.g. `hiredscore/{repo}`)
**once** with Throg in `#devtools-console` so images can be promoted `docker-images-dev` ->
`docker-images-release` (tier deploys pull from release). Without it, `promote-image3` /
`devops-sync-tags` fail with a Throg-approval error even though the dev image exists. One-time per
repo. See [references/cicd-onboarding.md](references/cicd-onboarding.md) and
[Artifactory image lifecycle: validate (GHA) and sync-tags](https://confluence.workday.com/pages/viewpage.action?pageId=4427550657).

### 6. gitops — ApplicationSet from day 1

Delegate to the **`gitops-new-service-onboarding`** skill. It asks the deployment **variant**
(regular / stateless-only / bg / dovah-only / bg+dovah) and always uses the **latest**
`onechart` + `extensions` charts. Keep step 4's CD config and the gitops `image.tag` key in
lockstep. Example PR: [gitops#3203](https://github.com/HiredScore/gitops/pull/3203). See
[references/gitops-deployment.md](references/gitops-deployment.md).

### 7. Threat model

Run **`hs-create-threat-model`** (TackrBot STRIDE YAML) and track it per
[Repo Threat Modeling](https://confluence.workday.com/display/HSINFRA/Repo+Threat+Modeling).
Required for all repos. See [references/threat-model.md](references/threat-model.md).

### 8. End-to-end test

Merge to `master` -> image builds -> CD bumps the tag in gitops -> Argo CD deploys. Confirm
the running pod and the new tag in the gitops `values.yaml`.

---

## Gate: does this service talk to Workday?

Ask the developer **once** (after mainline step 6). If **no**, stop here. If **yes**, work the
WD/Alpaca track below. The MUST-READ source is
[Onboarding a New Service to Workday Alpaca (End-to-End)](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681).
Full detail: [references/wd-alpaca-integration.md](references/wd-alpaca-integration.md) and
[references/clm-onboarding.md](references/clm-onboarding.md).

> **Terragrunt ownership:** the developer never runs `terragrunt run apply`. W2 and W3 are
> terragrunt **PRs**; this skill opens the PR and posts the link in `#hs-ask-platform-cloud`
> for the **platform-cloud team** to review, approve, and apply. W2 and W3 can be the same PR.

### W1. Alpaca Jira tickets (file early — lead time)

Alpaca registration is ticket-driven. File these at the **start** of the WD track because cert
validity defaults to ~7 days and the platsec prerequisites have lead time:

- **SPPR onboarding ticket** + its **CERT ticket** (the CERT ticket also drives W5 Authorized
  Services). Worked example: [SPPR-6279](https://jira2.workday.com/browse/SPPR-6279) +
  [CERT-169](https://jira2.workday.com/browse/CERT-169).
- For a **brand-new** Alpaca service, the `alpaca-publisher` PR template also requires
  [PLATSEC-18405](https://jira2.workday.com/browse/PLATSEC-18405) (Register New Service With
  Alpaca) + [SPPR-201](https://jira2.workday.com/browse/SPPR-201) (Modify List of Services to an
  Existing Uber Actor). See [Alpaca Publisher - Uptake Guide](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams).

### W2. Alpaca keystore (terragrunt PR -> platform-cloud applies)

Scaffold a keystore-only stack via the terragrunt repo's `alpaca-keystore-create` skill at
`aws/{env}/dplane/{region}/alpaca-keystore/{service}/` (`create_keystore=true`,
`create_truststore=false`). The shared truststore (per `account x env x region`) must pre-exist;
if it does not, create + register it first with `alpaca-truststore-create` /
`alpaca-publisher-register-truststore`. One keystore stack per tier x region.
**Open the terragrunt PR and post it in `#hs-ask-platform-cloud`** — platform-cloud applies.

### W3. DDB hs-service-metadata (terragrunt PR -> platform-cloud applies)

Append item(s) to
`aws/{env}/dplane/{region}/cells/shared-network/tenant-mapping/dynamodb/tables/hs-service-metadata/services-metadata-items.yaml`.
Most fields are deterministic — **auto-fill** them and only **ask** a few:

- **Ask:** `service_name` (logical DNS name; default = repo name, confirm); `is_stateless`
  (`0`/`1`, derive from the gitops variant); `is_branded` (default `0`); whether to also add
  the legacy `is_cell="0"` row (non-stateless services have both `1` and `0`; stateless have
  only `1`).
- **Auto-fill:** `service_type=one-service`, `is_cell`, and the DNS/ALB templates (per
  env+region+is_cell — see the reference).

Same ownership as W2: open the PR, post in `#hs-ask-platform-cloud`.

### W4. alpaca-publisher registration (one PR)

HiredScore is **already** a registered Alpaca uber actor: `services.yml` has a single
`hiredscore:` block holding every keystore as a `- instance:` entry. A new keystore is just
**one new `- instance:` under `hiredscore:`** with its `key_arn` + `secret_arn`.

- **GHE login pre-check:** if the developer can log into `ghe.megaleo.com` and fork, skip.
  Otherwise a ServiceHub request to add AD group `github-users` (login only; no repo access).
- **The PR:** delegate to the terragrunt **`alpaca-publisher-register`** skill — it resolves
  the live ARNs and opens the fork-based PR to
  [sppr/alpaca-publisher](https://ghe.megaleo.com/sppr/alpaca-publisher). Tick the PR template
  checklist (incl. the W1 tickets for a brand-new service) and **ping `#sppr-public`** for
  review. Requires W2 to be **applied** first (live ARNs must exist).

### W5. Authorized Services (CERT-driven)

This is what authorizes the Alpaca service to be **trusted by consuming Workday services** — it
is **separate** from the Dovah `authorized.services` sidecar allowlist (W6). Driven by the W1
CERT ticket: on approval, the Workday-side allowlist
[PS/alpaca_services - services.json](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json)
is updated to include the service. Notify the CERT approver on the ticket to progress it.

### W6. Dovah sidecar + JWT verify

Wire the W2 keystore/truststore into the service's gitops chart with the **`dovah-sidecar`**
skill (source of truth for the Helm keys, ARNs, and IAM). Then verify: `service_cert_expiry_millis`
is exposed, the caller is in the sidecar `authorized.services` allowlist, and a request through
the Workday path returns 200. See [references/wd-alpaca-integration.md](references/wd-alpaca-integration.md).

### W7. CLM onboarding (mandatory for Alpaca services)

Per [CLM - Onboard service](https://confluence.workday.com/display/HSINFRA/CLM+-+Onboard+service),
the service name must be **1:1 across Pharos, PagerDuty, and Backstage**. The developer confirms
the `service_cert_expiry_millis` -> Pharos metric is flowing (W6); **PagerDuty + Backstage
registration is done by the platform-cloud team** — request it in `#hs-ask-platform-cloud`. Full
steps in [references/clm-onboarding.md](references/clm-onboarding.md).

---

## Delegated skills

| Step | Delegate to |
|------|-------------|
| 6. gitops | `gitops-new-service-onboarding` |
| 7. threat model | `hs-create-threat-model` |
| W2. keystore | `alpaca-keystore-create` (terragrunt repo) |
| W4. publisher PR | `alpaca-publisher-register` (terragrunt repo) |
| W6. Dovah wiring | `dovah-sidecar` |

## References

- [references/cicd-onboarding.md](references/cicd-onboarding.md) — repo, ECR, webhook, metadata-multi.yaml, CD config, Throg/Artifactory, triggers, CODEOWNERS.
- [references/gitops-deployment.md](references/gitops-deployment.md) — variant choice, latest charts, CD coupling.
- [references/wd-alpaca-integration.md](references/wd-alpaca-integration.md) — tickets, keystore, DDB items, publisher PR, Authorized Services, GHE access, Dovah.
- [references/clm-onboarding.md](references/clm-onboarding.md) — Pharos cert metric, PagerDuty + Backstage via platform-cloud, 1:1 naming.
- [references/threat-model.md](references/threat-model.md) — pointer to `hs-create-threat-model`.
