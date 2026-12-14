---
name: hs-alpaca
scope: platform-cloud
description: HiredScore Alpaca authoritative reference — Workday Alpaca keystores and truststores across all 4 AWS accounts (dev 703671905811, preprod 273354670651, production 992382387429, legacy 749425658711); the granularity model (truststore per account x env x region; keystore per service x env x region); the Terragrunt `modules/aws/alpaca` flags (`create_keystore`, `create_truststore`, `name_override`); per-tier and legacy layouts; Workday `alpaca-publisher` `platsec_config` manifests; the Dovah-sidecar consumption contract; and a bundled AWS CLI script for manually provisioning legacy-account truststores. Use when creating or troubleshooting Alpaca keystores or truststores, onboarding a service to Workday Alpaca, backfilling the legacy account, registering ARNs in `sppr/alpaca-publisher`, or when the user mentions Alpaca, alpaca keystore, alpaca truststore, alpaca-publisher, hiredscore-legacy-preprod-eu-central-1, KMS encryption-context, or the Dovah sidecar JWT flow.
---

# hs-alpaca

Authoritative reference for HiredScore's **Workday Alpaca** keystore and
truststore architecture. This skill is what you load when the question
is *what is the Alpaca structure / how do I add a keystore or
truststore / how do we handle the legacy account / which ARNs go in
`alpaca-publisher`*.

Companion canonical docs:

- Confluence: [HiredScore Alpaca Structure (Keystores & Truststores)](https://confluence.workday.com/pages/viewpage.action?pageId=4444390136)
- Workday: [Alpaca — Keystore & Truststore](https://confluence.workday.com/pages/viewpage.action?pageId=3806578012)
- Workday: [Alpaca Publisher — Uptake Guide for Service Teams](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams)
- Repo: HiredScore [`terragrunt/modules/aws/alpaca/`](https://github.com/HiredScore/terragrunt/tree/master/modules/aws/alpaca) — module
- Repo: Workday [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher) — `platsec_config/{eng,prod}/{truststore,services}.yml`

For deep architecture and runbook detail, read the references:

- [references/architecture.md](references/architecture.md) — full structure: concept, granularity, accounts, inventories, Terragrunt layout, design rationale (mirrors the Confluence page in markdown).
- [references/runbooks.md](references/runbooks.md) — step-by-step creation runbooks for per-tier truststore, per-tier keystore, legacy keystore, and legacy truststore (Terragrunt and manual CLI paths), with pre-flight checks, expected plans, alpaca-publisher PR snippets, and post-create wiring into Dovah-sidecar Helm values.

## 1. One-screen mental model

```
Workday side                                       HiredScore side
─────────────                                      ───────────────
alpaca-publisher (sppr/alpaca-publisher)
  platsec_config/eng/  ── publisher: eng role  ─→  dev AWS account 703671905811
  platsec_config/prod/ ── publisher: prod role ─→  preprod 273354670651
                                                   production 992382387429
                                                   legacy 749425658711

Alpaca instances (one per HS endpoint)
  hiredscore-<env>-<region>           (per-tier)
  hiredscore-legacy-<env>-<region>    (legacy account)
        │
        ├── truststore.yml entry  ──→  HS truststore secret (1 per account x env x region)
        │                                used by Dovah sidecar to VALIDATE
        │                                JWTs from Workday  (WD → HS)
        │
        └── services.yml entries  ──→  HS keystore secrets (1 per service x env x region)
                                         used by Dovah sidecar to SIGN
                                         JWTs to Workday    (HS → WD)
```

**The two principles:**

1. **Keystore** is per-service (Workday's `services.yml` registers each
   service identity). Granularity: `Service x Environment x Region x
   Account`.
2. **Truststore** is shared by every service in the same `(Account x
   Environment x Region)` — the trust chain is identical for all of
   them because they all bind to the same Workday Alpaca instance.

Both are AWS-account-bound: a pod in account `273354670651` cannot
read a secret in account `749425658711`, so each account that runs HS
pods gets its own pair. That is why the legacy account `749425658711`
still has 4 truststores even though the new per-tier accounts have
their own.

## 2. AWS accounts

| Account name | AWS account ID | Hosts | Provisioner role |
|---|---|---|---|
| dev-dplane | `703671905811` | Dev Data Plane (us-west-2) | `arn:aws:iam::989554100562:role/alpaca-publisher-provisioner-eng` |
| preprod | `273354670651` | PreProd Data Plane (us-east-1, eu-central-1) | `arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod` |
| production | `992382387429` | Production Data Plane (us-east-1, eu-central-1) | `arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod` |
| legacy (default) | `749425658711` | Original shared HS account; still hosts services that haven't migrated | `arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod` |

`platsec_config/{eng,prod}/` in `alpaca-publisher` is **only** about
which provisioner role manages the secrets — it does **not** mean shared
trust material. Each entry in either file is a distinct Alpaca
instance with its own trust chain.

## 3. Truststore inventory (target state)

### 3.1 Per-tier accounts (new layout)

| # | Account | Env | Region | Secret name | Workday Alpaca instance |
|---|---|---|---|---|---|
| 1 | `703671905811` | dev | us-west-2 | `dev/us-west-2/alpaca/truststore` | `hiredscore-dev-us-west-2` |
| 2 | `273354670651` | preprod | us-east-1 | `preprod/us-east-1/alpaca/truststore` | `hiredscore-preprod-us-east-1` |
| 3 | `273354670651` | preprod | eu-central-1 | `preprod/eu-central-1/alpaca/truststore` | `hiredscore-preprod-eu-central-1` |
| 4 | `992382387429` | production | us-east-1 | `production/us-east-1/alpaca/truststore` | `hiredscore-production-us-east-1` |
| 5 | `992382387429` | production | eu-central-1 | `production/eu-central-1/alpaca/truststore` | `hiredscore-production-eu-central-1` |

Provisioned via Terragrunt at
`aws/<env>/dplane/<region>/alpaca-truststore/terragrunt.hcl` (composed
naming, no `cell_number`).

### 3.2 Legacy account `749425658711`

| # | Env | Region | Secret name | Workday Alpaca instance | Status |
|---|---|---|---|---|---|
| 1 | production | us-east-1 | `production/0000/alpaca/truststore` | `hiredscore-legacy-production-us-east-1` | Exists (historical) |
| 2 | production | eu-central-1 | `production/0000/alpaca/truststore` | `hiredscore-legacy-production-de-eu-central-1` | Exists (historical) |
| 3 | preprod | us-east-1 | `preprod/0000/alpaca/truststore` | `hiredscore-legacy-preprod-us-east-1` | Exists (historical) |
| 4 | preprod | eu-central-1 | `preprod/0000/alpaca/truststore` | `hiredscore-legacy-preprod-eu-central-1` | **Created manually** via `scripts/create-legacy-alpaca-truststore.sh` |

Naming quirks to remember:

- Legacy production EU uses the historical instance name
  `hiredscore-legacy-production-de-eu-central-1` (with `-de-`).
- Legacy keystore service instances under it follow the same pattern:
  `hiredscore-legacy-production-de-eu-central-1-<service>`.
- Legacy naming preserves the historical `0000` segment in the secret
  prefix (e.g. `preprod/0000/alpaca/truststore`) by using the module's
  `name_override = "<env>-0000-alpaca"` input. See
  [references/runbooks.md](references/runbooks.md) §4.

## 4. Terragrunt module — `modules/aws/alpaca/`

The shared module supports four practical modes via two boolean flags
plus optional `name_override`:

| Mode | `create_keystore` | `create_truststore` | Path |
|---|---|---|---|
| Per-tier truststore | `false` | `true` | `aws/<env>/dplane/<region>/alpaca-truststore/` |
| Per-tier keystore | `true` | `false` | `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` |
| Legacy truststore | `false` | `true` | `hiredscore/aws/<region>/alpaca/<env>/alpaca-truststore/` (`name_override = "<env>-0000-alpaca"`) |
| Legacy keystore | `true` | `false` | `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/` (`name_override = "<env>-0000-<service>-alpaca"`) |
| Both (legacy callers) | `true` (default) | `true` (default) | `aws/<env>/dplane/<region>/alpaca/<segment>/` or `hiredscore/aws/<region>/alpaca/<env>/<segment>/` |

`base_name` resolution priority (first non-null wins):

1. `var.name_override` — verbatim. Used by the legacy-account stacks.
2. Legacy composed: `<env>-<cell_number>-<segment>-alpaca` when both
   `segment` and `cell_number` are set.
3. Composed: `<env>-<region>-<service>-alpaca` (keystore) or
   `<env>-<region>-alpaca` (truststore).

The Secrets Manager secret prefix is `base_name` with `-` replaced by
`/`. Full details + KMS / secret resource policies are in
[references/architecture.md](references/architecture.md) §6 and
[references/runbooks.md](references/runbooks.md).

## 5. Creation runbooks

For step-by-step creation flows including pre-flight checks, expected
plans, and post-apply wiring, **read
[references/runbooks.md](references/runbooks.md)**. Quick map:

| Goal | Path |
|---|---|
| New per-tier truststore (one per env x region) | runbooks §1 |
| New per-tier keystore (per service) | runbooks §2 |
| New legacy keystore (per service, account `749425658711`) | runbooks §3 |
| New legacy truststore (rare; usually manual) | runbooks §4 + script |
| Manual AWS CLI for legacy truststore | `scripts/create-legacy-alpaca-truststore.sh` |

Cursor scaffolding skills (in the terragrunt repo, used for
Terragrunt-managed creations):

- `.cursor/skills/alpaca-keystore-create/SKILL.md` — supports both
  per-tier and legacy variants.
- `.cursor/skills/alpaca-truststore-create/SKILL.md` — supports both
  per-tier and legacy variants.

## 6. The legacy preprod EU gap

Background: 3 of the 4 legacy-account truststores
(`hiredscore-legacy-production-us-east-1`,
`hiredscore-legacy-preprod-us-east-1`,
`hiredscore-legacy-production-de-eu-central-1`) were created
historically and live in account `749425658711` without
Terragrunt state. The 4th
(`hiredscore-legacy-preprod-eu-central-1`) is **missing** from
production state.

We chose to fill the gap manually (not via Terragrunt) so the 4 legacy
truststores remain consistent — all created out-of-band. The
[`scripts/create-legacy-alpaca-truststore.sh`](scripts/create-legacy-alpaca-truststore.sh)
script:

- Defaults to creating `hiredscore-legacy-preprod-eu-central-1`.
- Mirrors what `modules/aws/alpaca` would generate (same KMS policy,
  same encryption-context scoping, same secret resource policy).
- Pre-flights: verifies the profile resolves to account `749425658711`,
  refuses if the KMS alias or Secrets Manager secret already exists.
- Supports `--dry-run`.
- On partial failure prints the exact `kms schedule-key-deletion` and
  `secretsmanager delete-secret` cleanup commands.

```bash
# dry-run first
./scripts/create-legacy-alpaca-truststore.sh --profile legacy-admin --dry-run

# real run (creates hiredscore-legacy-preprod-eu-central-1 by default)
./scripts/create-legacy-alpaca-truststore.sh --profile legacy-admin
```

After it succeeds, open a PR on
[`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher)
adding to `platsec_config/prod/truststore.yml`:

```yaml
hiredscore-legacy-preprod-eu-central-1:
  - key_arn:    <output of step 8 in the script>
    secret_arn: <output of step 8 in the script>
```

The same script works for any future legacy `(env, region)` endpoint —
override defaults with `--env preprod|production` and
`--region us-east-1|eu-central-1`.

## 7. Dovah-sidecar consumption contract

Every HS service that talks to or is talked to by Workday wires two
secret ARNs into its Helm values for the Dovah sidecar:

| Helm path | Secret |
|---|---|
| `dovah.sidecar.alpaca.publisher.service.secret.key` | Service keystore ARN (per-service x env x region) |
| `dovah.sidecar.alpaca.publisher.root.certs.secret.key` | Shared truststore ARN (per account x env x region) |

The sidecar exposes `localhost:50010/alpaca/<tenant>/jwt/create` and
`/validate` to the app container. The app speaks plain HTTP to the
sidecar; the sidecar handles all crypto. ARNs are stable; Alpaca
Publisher rotates the secret value (weekly) without touching the ARN.

See the `dovah-sidecar` skill (this same scope) for the full sidecar
configuration reference.

## 8. SUV vs trust-environment cheatsheet

| HiredScore env | alpaca-publisher folder | Workday SUV behavior |
|---|---|---|
| dev | `platsec_config/eng/` | SUVs use the dev cert chain — SUV ↔ dev works out of the box. |
| preprod | `platsec_config/prod/` | Workday SUVs use dev chain by default → will NOT validate against our preprod truststore. Use the SUV launcher "Use PDX Alpaca" option (see [Implementation Learnings — How To Test](https://confluence.workday.com/pages/viewpage.action?pageId=4118486632)). |
| production | `platsec_config/prod/` | Same as preprod re. SUVs. Never connect a default SUV directly to prod. |

## 9. Where things live

| Thing | Path |
|---|---|
| Terragrunt module | `terragrunt/modules/aws/alpaca/` |
| Per-tier truststore examples (one per env/region) | `terragrunt/aws/dev/dplane/us-west-2/alpaca-truststore/` + `terragrunt/aws/{preprod,production}/dplane/{us-east-1,eu-central-1}/alpaca-truststore/` |
| Per-tier keystore examples (one per env/region) | `terragrunt/aws/dev/dplane/us-west-2/alpaca-keystore/example-service/` + `terragrunt/aws/{preprod,production}/dplane/{us-east-1,eu-central-1}/alpaca-keystore/example-service/` |
| Legacy keystore example (prod EU) | `terragrunt/hiredscore/aws/eu-central-1/alpaca/production/alpaca-keystore/example-service/` |
| Legacy keystore example (prod US) | `terragrunt/hiredscore/aws/us-east-1/alpaca/production/alpaca-keystore/example-service/` |
| Legacy keystore example (preprod EU) | `terragrunt/hiredscore/aws/eu-central-1/alpaca/preprod/alpaca-keystore/example-service/` |
| Legacy keystore example (preprod US) | `terragrunt/hiredscore/aws/us-east-1/alpaca/preprod/alpaca-keystore/example-service/` |
| Legacy per-segment stacks (pre-refactor) | `terragrunt/hiredscore/aws/<region>/alpaca/<env>/<segment>/` |
| Manual legacy truststore script | `skills/platform-cloud/hs-alpaca/scripts/create-legacy-alpaca-truststore.sh` |
| Cursor scaffolding (terragrunt) | `terragrunt/.cursor/skills/alpaca-{keystore,truststore}-create/SKILL.md` |
| Workday side — instances | `sppr/alpaca-publisher/platsec_config/{eng,prod}/truststore.yml` |
| Workday side — services | `sppr/alpaca-publisher/platsec_config/{eng,prod}/services.yml` |
| Jira tracking | [HSDEV-39566 (epic)](https://jira2.workday.com/browse/HSDEV-39566), [HSDEV-46038 (module refactor)](https://jira2.workday.com/browse/HSDEV-46038) |

## 10. Common questions

- **Why one truststore per env x region and not one global one?** Each
  HiredScore (env x region) endpoint is a distinct Workday Alpaca
  instance with its own trust material; AWS additionally forces
  account+region scoping. See [references/architecture.md](references/architecture.md) §11.
- **Can a service in account `273354670651` (preprod) read the legacy
  truststore in `749425658711`?** No — Secrets Manager ARNs are not
  portable across accounts. Each account that runs HS pods gets its
  own truststore.
- **What happens on Alpaca rotation?** The ARN stays fixed; only the
  secret value updates. Dovah sidecar re-fetches on its interval. See
  the `dovah-sidecar` skill for two-layer rotation specifics.
- **Why does legacy production EU use `-de-` in the instance name?**
  Historical naming inherited from `production-de`. Match it exactly
  when registering keystores under that truststore:
  `hiredscore-legacy-production-de-eu-central-1-<service>`.
