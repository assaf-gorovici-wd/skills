# Workday / Alpaca Integration Track

Only for services that talk to Workday (the gate after mainline step 6). Steps W1-W6 here;
CLM (W7) is in [clm-onboarding.md](clm-onboarding.md). MUST-READ source:
[Onboarding a New Service to Workday Alpaca (End-to-End)](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681).

```mermaid
flowchart LR
    W1["W1. Alpaca Jira tickets"] --> W2["W2. keystore PR"]
    W2 --> W3["W3. DDB item PR"]
    W3 --> W4["W4. publisher instance PR"]
    W4 --> W5["W5. Authorized Services"]
    W5 --> W6["W6. Dovah + JWT verify"]
    W6 --> W7["W7. CLM onboarding"]
```

## Ownership rule (W2 + W3)

The developer **never** runs `terragrunt run apply`. W2 and W3 are terragrunt **PRs**. This
skill opens the PR(s) and posts the link in **`#hs-ask-platform-cloud`**; the **platform-cloud
team** reviews, approves, and applies. W2 and W3 can be combined into one terragrunt PR.

**Dependency:** W4 (publisher) needs the W2 keystore **applied** first, because the publisher
script resolves the **live** KMS + Secrets Manager ARNs. Start W4's external PR early, but it
cannot resolve ARNs until platform-cloud has applied W2.

## W1. Alpaca Jira tickets

Alpaca registration is ticket-driven; file these **first** (cert validity defaults to ~7 days,
and platsec prerequisites have lead time).

- **SPPR onboarding ticket** + its **CERT ticket**. The CERT ticket also drives W5 (Authorized
  Services). Worked example: [SPPR-6279](https://jira2.workday.com/browse/SPPR-6279) +
  [CERT-169](https://jira2.workday.com/browse/CERT-169).
- For a **brand-new** Alpaca service, the upstream `alpaca-publisher` PR template also requires:

| Ticket | Purpose |
|--------|---------|
| [PLATSEC-18405](https://jira2.workday.com/browse/PLATSEC-18405) | Register New Service With Alpaca |
| [SPPR-201](https://jira2.workday.com/browse/SPPR-201) | Modify List of Services to an Existing Uber Actor |

These ticket IDs are referenced verbatim in the `alpaca-publisher` PR checklist (W4). See
[Alpaca Publisher - Uptake Guide for Service Teams](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams).

## W2. Alpaca keystore

Delegate to the terragrunt repo's **`alpaca-keystore-create`** skill
(`~/hiredscore/git/terragrunt/.cursor/skills/alpaca-keystore-create/SKILL.md`).

- **per-tier** (default): `aws/<env>/dplane/<region>/alpaca-keystore/<service>/`, accounts
  dev `703671905811` / preprod `273354670651` / production `992382387429`.
- **legacy**: `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/`, account
  `749425658711` (only for services still on the legacy account).
- Keystore-only: `create_keystore=true`, `create_truststore=false`. The shared truststore is
  per `(account x env x region)` and **must already exist**. If it does not, create + register
  it first with the `alpaca-truststore-create` + `alpaca-publisher-register-truststore` skills.
- One stack per tier x region the service runs in.
- Output: a terragrunt PR. Post it in `#hs-ask-platform-cloud` for platform-cloud to apply.

Structure reference (secret prefixes, per-tier vs legacy naming, shared-truststore scope):
[HiredScore Alpaca Structure (Keystores & Truststores)](https://confluence.workday.com/pages/viewpage.action?pageId=4444390136).

## W3. DynamoDB `hs-service-metadata`

The tenant-mapping-reader resolves a service from this table. Append item(s) to:

```
aws/<env>/dplane/<region>/cells/shared-network/tenant-mapping/dynamodb/tables/hs-service-metadata/services-metadata-items.yaml
```

(one file per env x region: production us-east-1 / eu-central-1, preprod us-east-1 /
eu-central-1, dev us-west-2.)

### Ask the developer

| Field | How to get it |
|-------|---------------|
| `service_name` | logical DNS name. Default = repo name; **confirm** (it appears in `service_dns_template`). |
| `is_stateless` | `"1"` stateless / `"0"` not. Derive from the gitops variant (stateless-only -> `"1"`). |
| `is_branded` | almost always `"0"`. Confirm only if the service is branded. |
| legacy `is_cell="0"` row? | non-stateless services have **both** `is_cell="1"` and `is_cell="0"`; stateless have **only** `is_cell="1"`. |

### Auto-fill (deterministic)

- `service_type: "one-service"` for all entries.
- `service_dns_template` / `alb_dns_template`: **copy the exact strings from a sibling
  `one-service` entry with the same `is_cell` in the same file** — they are identical across
  services in that file. For reference:

| env / region | is_cell | service_dns_template | alb_dns_template |
|--------------|---------|----------------------|------------------|
| production us-east-1 | 1 | `{{.ServiceName}}-{{.CellId}}.production.omcomcom.com` | `{{.ServiceType}}-{{.CellId}}.production.omcomcom.com` |
| production us-east-1 | 0 | `{{.ServiceName}}-0000-production.omcomcom.com` | `{{.ServiceType}}-0000-us-east-1-production.omcomcom.com` |
| preprod eu-central-1 | 1 | `{{.ServiceName}}-{{.CellId}}.preprod.omcomcom.com` | `{{.ServiceType}}-{{.CellId}}.preprod.omcomcom.com` |
| preprod eu-central-1 | 0 | `{{.ServiceName}}-0000-preprod.de.omcomcom.com` | `{{.ServiceType}}-0000-eu-central-1-preprod.de.omcomcom.com` |
| dev us-west-2 | 1 | `{{.ServiceName}}-{{.CellId}}.dev.omcomcom.com` | `{{.ServiceType}}-{{.CellId}}.dev.omcomcom.com` |

Example item (non-stateless, production us-east-1) — add both rows:

```yaml
  - service_name: "my-service"
    is_cell: "1"
    service_type: "one-service"
    service_dns_template: "{{.ServiceName}}-{{.CellId}}.production.omcomcom.com"
    alb_dns_template: "{{.ServiceType}}-{{.CellId}}.production.omcomcom.com"
    is_branded: "0"
    is_stateless: "0"
  - service_name: "my-service"
    is_cell: "0"
    service_type: "one-service"
    service_dns_template: "{{.ServiceName}}-0000-production.omcomcom.com"
    alb_dns_template: "{{.ServiceType}}-0000-us-east-1-production.omcomcom.com"
    is_branded: "0"
    is_stateless: "0"
```

Same ownership as W2: open the terragrunt PR, post in `#hs-ask-platform-cloud`.

## W4. alpaca-publisher registration

HiredScore is **already** a registered Alpaca uber actor. `services.yml` has one `hiredscore:`
block, and every keystore is a `- instance:` entry under it. A new keystore is **one new
instance entry** under that block. (The W1 PLATSEC-18405 / SPPR-201 tickets are still required
in the PR checklist when onboarding a brand-new service.)

### GHE login pre-check

The PR is a fork-based PR to the Workday repo
[sppr/alpaca-publisher](https://ghe.megaleo.com/sppr/alpaca-publisher). If the developer can
log into `ghe.megaleo.com` and fork, proceed. Otherwise: a **ServiceHub** request to add AD
group **`github-users`** (login only — no repo access PR / no `identity/ghe-manage`).

### The PR

Delegate to the terragrunt repo's **`alpaca-publisher-register`** skill
(`~/hiredscore/git/terragrunt/.cursor/skills/alpaca-publisher-register/SKILL.md`). It wraps
`scripts/add_hiredscore_keystore.py`, which resolves the **live** ARNs and inserts the entry
(text-based; preserves comments). Run **dry-run first**; it is idempotent.

- Target file: **dev -> `platsec_config/eng/services.yml`**; **preprod / production / legacy ->
  `platsec_config/prod/services.yml`**.
- Instance name: per-tier `<env>-<region>-<service>` (e.g.
  `preprod-eu-central-1-tenant-mapping-reader`); legacy `<env>-legacy-<region>-<service>`.
- The inserted entry (appended to the end of the `hiredscore:` block):

```yaml
  - instance: <env>-<region>-<service>
    key_arn: arn:aws:kms:<region>:<account>:key/<uuid>
    secret_arn: arn:aws:secretsmanager:<region>:<account>:secret:<env>/<...>/keystore-<6chars>
    expiration_days: 23
```

Requires W2 **applied** (the script errors with `ResourceNotFoundException` if the secret does
not exist yet). Start early — external review has lead time.

**PR checklist + review:** tick every box in the upstream `.github/PULL_REQUEST_TEMPLATE.md`
(JIRA ID in the title; a contact channel for the SPPR team; and, for a brand-new service, the W1
PLATSEC-18405 + SPPR-201 tickets). Once ticked, **ping `#sppr-public`** with the fork PR link and
ask the SPPR team to review/approve.

Confluence: [Alpaca Publisher - Uptake Guide for Service Teams](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams).

## W5. Authorized Services (CERT-driven)

This authorizes the Alpaca service to be **trusted by consuming Workday services**. It is
**separate** from the Dovah `authorized.services` sidecar allowlist (W6, HiredScore side).

- Driven by the **W1 CERT ticket** (example [CERT-169](https://jira2.workday.com/browse/CERT-169)).
- On approval, the Workday-side allowlist
  [PS/alpaca_services - services.json](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json)
  is updated to include the service.
- Notify the CERT approver on the ticket so the Authorized Services change can progress.

### Definition of done

- CERT ticket approved (resolved on the W1 ticket).
- The service appears in the Workday-side
  [services.json](https://bitbucket.workday.com/projects/PS/repos/alpaca_services/browse/services.json) allowlist.

## W6. Dovah sidecar + JWT verification

Wire the W2 keystore/truststore into the service's **gitops** chart with the **`dovah-sidecar`**
skill — it is the source of truth for the sidecar container block, the keystore/truststore KMS +
Secrets Manager ARNs and IAM, and the `authorized.services` allowlist. Those keys are not
restated here. Helm keys (for orientation): `dovah.sidecar.alpaca.publisher.service.secret.key`
= keystore ARN; `dovah.sidecar.alpaca.publisher.root.certs.secret.key` = truststore ARN. The
sidecar exposes `localhost:50010/alpaca/{tenant}/jwt/create` and `/validate` to the app.

Background (concept / how inbound + outbound JWT validation works):
[Working With Dovah Sidecar](https://confluence.workday.com/pages/viewpage.action?pageId=1898492039).

Verify before declaring done:

- `service_cert_expiry_millis` is exposed by the sidecar (feeds CLM / Pharos — see W7).
- the caller is present in the sidecar's `authorized.services` allowlist.
- a request through the Workday path returns **200** (JWT validated end to end).
- (SUV caveat: SUVs use the dev cert chain; use the SUV launcher "Use PDX Alpaca" option to test
  against preprod/prod truststores.)

Then continue to **W7 — CLM onboarding** in [clm-onboarding.md](clm-onboarding.md).

## Source-of-truth skills

| Step | Skill | Location |
|------|-------|----------|
| W2 | `alpaca-keystore-create` (+ `alpaca-truststore-create` if missing) | terragrunt `.cursor/skills/` |
| W4 | `alpaca-publisher-register` (+ `alpaca-publisher-register-truststore`) | terragrunt `.cursor/skills/` |
| W6 | `dovah-sidecar` | `~/.claude/skills/dovah-sidecar/` |
