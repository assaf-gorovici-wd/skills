# HiredScore Alpaca Structure (Keystores & Truststores) — Architecture Reference

Full markdown mirror of the [HiredScore Alpaca Structure Confluence page](https://confluence.workday.com/pages/viewpage.action?pageId=4444390136). Maintain in lockstep with that page.

## 1. Concept

Alpaca is Workday's ecosystem for managing trust between services via JWTs. In every HiredScore pod that talks to (or is talked to by) Workday, a **Dovah sidecar** handles authentication using two AWS Secrets Manager secrets that Alpaca Publisher writes into on a rotation schedule:

| Store | Purpose | Direction |
|---|---|---|
| **Keystore** | Private key + cert used by the sidecar to **sign / create** a JWT presented to the other side. | **HS → WD** (HS calls a Workday API; WD ingress). |
| **Truststore** | Bundle of trusted CA / signer certs used by the sidecar to **validate** JWTs presented by the other side. | **WD → HS** (Workday calls a HiredScore service; WD egress). |

HiredScore owns and provisions the AWS containers (KMS CMK + Secrets Manager secret + tight resource policies); Alpaca Publisher (Workday) owns the cert material and rotates it. The secret ARN is stable; only the secret value changes on rotation.

## 2. Granularity

| Store | Granularity | Why |
|---|---|---|
| **Keystore** | 1 per **Service x Environment x Region** (per AWS account) | Each service signs JWTs with its own identity. Per-service scope keeps Alpaca Publisher's write blast radius tight (enforced via KMS encryption-context). |
| **Truststore** | 1 per **AWS account x Environment x Region** (shared by all services in that account/env/region) | Every HS service in the same (account, env, region) is bound to the same Alpaca instance and the same truststore content. Duplicating the bundle per service adds no value. |

## 3. AWS accounts

| Account name | AWS account ID | Hosts |
|---|---|---|
| **dev-dplane** | `703671905811` | Dev Data Plane (single region: us-west-2). |
| **preprod** | `273354670651` | PreProd Data Plane (us-east-1, eu-central-1). |
| **production** | `992382387429` | Production Data Plane (us-east-1, eu-central-1). |
| **legacy** (default) | `749425658711` | Original shared HiredScore account. Still hosts a parallel set of Alpaca truststores consumed by legacy services that have not migrated to the per-tier accounts. |

## 4. Truststore inventory (target state)

Because the truststore container is bound to an AWS account, the legacy account requires its own parallel set in addition to the per-tier accounts. Both sets coexist until the legacy migration is complete.

### 4.1 Per-tier accounts (target architecture)

| # | Account | Env | Region | AWS Secrets Manager secret | Workday Alpaca instance |
|---|---|---|---|---|---|
| 1 | `703671905811` | dev | us-west-2 | `dev/us-west-2/alpaca/truststore` | `hiredscore-dev-us-west-2` |
| 2 | `273354670651` | preprod | us-east-1 | `preprod/us-east-1/alpaca/truststore` | `hiredscore-preprod-us-east-1` |
| 3 | `273354670651` | preprod | eu-central-1 | `preprod/eu-central-1/alpaca/truststore` | `hiredscore-preprod-eu-central-1` |
| 4 | `992382387429` | production | us-east-1 | `production/us-east-1/alpaca/truststore` | `hiredscore-production-us-east-1` |
| 5 | `992382387429` | production | eu-central-1 | `production/eu-central-1/alpaca/truststore` | `hiredscore-production-eu-central-1` |

Provisioned via the new `aws/<env>/dplane/<region>/alpaca-truststore/` stacks (composed naming, no `cell_number`).

### 4.2 Legacy account `749425658711`

| # | Env | Region | AWS Secrets Manager secret | Workday Alpaca instance | Status |
|---|---|---|---|---|---|
| 1 | production | us-east-1 | `production/0000/alpaca/truststore` | `hiredscore-legacy-production-us-east-1` | Exists (historical, manual). |
| 2 | production | eu-central-1 | `production/0000/alpaca/truststore` | `hiredscore-legacy-production-de-eu-central-1` | Exists (historical, manual). |
| 3 | preprod | us-east-1 | `preprod/0000/alpaca/truststore` | `hiredscore-legacy-preprod-us-east-1` | Exists (historical, manual). |
| 4 | preprod | eu-central-1 | `preprod/0000/alpaca/truststore` | `hiredscore-legacy-preprod-eu-central-1` | **Created manually** via the script in this skill. |

The legacy naming keeps the historical `0000` cell segment so that already-deployed Workday `alpaca-publisher` entries continue to match. Either provisioned via the legacy `hiredscore/aws/<region>/alpaca/<env>/alpaca-truststore/` Terragrunt stack (`name_override = "<env>-0000-alpaca"`), or — as historically done — manually via AWS CLI (see [runbooks §4](runbooks.md)).

## 5. Keystore inventory

One per service x env x region *per AWS account*. The number grows with onboarded services. Per-tier accounts adopt the new composed naming:

| Naming convention | Example |
|---|---|
| KMS alias | `alias/<env>-<region>-<service>-alpaca-kms-keystore` |
| Secrets Manager secret | `<env>/<region>/<service>/alpaca/keystore` |
| Concrete example | `preprod/us-east-1/example-service/alpaca/keystore` |

Legacy keystores (still in `749425658711`) follow the historical `<env>/0000/<segment>/<service>/alpaca/keystore` pattern for pre-refactor stacks, or `<env>/0000/<service>/alpaca/keystore` for new ones using the alpaca-keystore split layout with `name_override = "<env>-0000-<service>-alpaca"`.

## 6. Terragrunt layout

All Alpaca resources are managed in the **terragrunt** repo via the shared module `modules/aws/alpaca/`. The module supports three modes via two boolean toggles:

| Mode | `create_keystore` | `create_truststore` | Caller path |
|---|---|---|---|
| Shared truststore (per-tier account, per env/region) | `false` | `true` | `aws/<env>/dplane/<region>/alpaca-truststore/` |
| Per-service keystore (per-tier account) | `true` | `false` | `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` |
| Legacy account truststore (account 749425658711) | `false` | `true` | `hiredscore/aws/<region>/alpaca/<env>/alpaca-truststore/` (with `name_override = "<env>-0000-alpaca"`) |
| Legacy account keystore (account 749425658711) | `true` | `false` | `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/` (with `name_override = "<env>-0000-<service>-alpaca"`) |
| Both (legacy, original) | `true` (default) | `true` (default) | `aws/<env>/dplane/<region>/alpaca/<segment>/` or `hiredscore/aws/<region>/alpaca/<env>/<segment>/` |

### 6.1 Naming logic

Inside the module, `base_name` is resolved in this priority order (first non-null wins):

1. `var.name_override` — verbatim. Used by the legacy-account stacks to preserve the historical `<env>-0000-...-alpaca` prefix.
2. **Legacy** — `<environment>-<cell_number>-<segment>-alpaca` when both legacy inputs are set.
3. **Composed** (recommended; tier == environment) —
   - With `service`: `<environment>-<region>-<service>-alpaca` (keystore).
   - Without `service`: `<environment>-<region>-alpaca` (shared truststore in per-tier accounts).

The Secrets Manager prefix is `base_name` with every `-` replaced by `/`.

### 6.2 Resource details (what the module creates)

Per truststore (or keystore) the module provisions:

1. **`aws_kms_key`** — `enable_key_rotation = true`, `deletion_window_in_days = 30`, key policy:
   - `Enable IAM User Permissions` — `arn:aws:iam::<account>:root` gets `kms:*` on `Resource: "*"`.
   - `Allow Alpaca Provisioner` — `var.provisioner_arn` gets `kms:Encrypt`, `kms:GenerateDataKey` on `Resource: "*"` with conditions:
     - `kms:ViaService = secretsmanager.<region>.amazonaws.com`
     - `kms:EncryptionContext:SecretARN` `StringLike` `arn:aws:secretsmanager:<region>:<account>:secret:<secret_prefix>/{truststore,keystore}*`
2. **`aws_kms_alias`** — `alias/<base_name>-kms-{keystore,truststore}` pointing at the CMK.
3. **`aws_secretsmanager_secret`** — name `<secret_prefix>/{keystore,truststore}`, `kms_key_id = <CMK ARN>`, resource policy with one statement:
   - `AlpacaPublisherSecretAccess` — `var.provisioner_arn` gets `secretsmanager:PutSecretValue` and `secretsmanager:UpdateSecret` on `Resource: "*"`.

A keystore-only or truststore-only stack creates **3 resources** (1 KMS key, 1 alias, 1 secret). The secret's resource policy and the KMS key policy are both **inline**, so they are not separate resources — `terragrunt run plan` shows `3 to add`. A "both" stack creates 6.

### 6.3 Worked examples in the repo

**Per-tier accounts (one pair per env/region in-repo):**

| Env / Region | Truststore | Keystore (example-service) |
|---|---|---|
| dev / us-west-2 | `terragrunt/aws/dev/dplane/us-west-2/alpaca-truststore/` | `terragrunt/aws/dev/dplane/us-west-2/alpaca-keystore/example-service/` |
| preprod / us-east-1 | `terragrunt/aws/preprod/dplane/us-east-1/alpaca-truststore/` | `terragrunt/aws/preprod/dplane/us-east-1/alpaca-keystore/example-service/` |
| preprod / eu-central-1 | `terragrunt/aws/preprod/dplane/eu-central-1/alpaca-truststore/` | `terragrunt/aws/preprod/dplane/eu-central-1/alpaca-keystore/example-service/` |
| production / us-east-1 | `terragrunt/aws/production/dplane/us-east-1/alpaca-truststore/` | `terragrunt/aws/production/dplane/us-east-1/alpaca-keystore/example-service/` |
| production / eu-central-1 | `terragrunt/aws/production/dplane/eu-central-1/alpaca-truststore/` | `terragrunt/aws/production/dplane/eu-central-1/alpaca-keystore/example-service/` |

All ten stacks delegate `environment`/`region`/`account_id` to `include.root.locals` and the provisioner ARN to `aws/<env>/alpaca.hcl`; `service` in the keystore stacks comes from the folder name. Note: dev uses the `alpaca-publisher-provisioner-eng` IAM role and the `platsec_config/eng/` folder in `sppr/alpaca-publisher`; preprod and production use `-prod`.

**Legacy account (`749425658711`) — keystore examples in-repo:**

- `terragrunt/hiredscore/aws/eu-central-1/alpaca/production/alpaca-keystore/example-service/`
- `terragrunt/hiredscore/aws/us-east-1/alpaca/production/alpaca-keystore/example-service/`
- `terragrunt/hiredscore/aws/eu-central-1/alpaca/preprod/alpaca-keystore/example-service/`
- `terragrunt/hiredscore/aws/us-east-1/alpaca/preprod/alpaca-keystore/example-service/`

All four use `create_keystore = true`, `create_truststore = false`, and `name_override = "${environment}-0000-${service}-alpaca"` to preserve the historical `<env>/0000/<service>/alpaca/keystore` secret prefix consumed by existing Workday `alpaca-publisher` entries.

**Legacy account truststores** are **not** Terragrunt-managed — see `scripts/create-legacy-alpaca-truststore.sh` in this skill and §4.2 below.

### 6.4 Scaffolding shortcuts

- Per-service keystore: terragrunt repo `.cursor/skills/alpaca-keystore-create/SKILL.md` (supports per-tier and legacy variants).
- Shared truststore: terragrunt repo `.cursor/skills/alpaca-truststore-create/SKILL.md` (supports per-tier and legacy variants).
- Manual legacy truststore (no Terragrunt state): `scripts/create-legacy-alpaca-truststore.sh` in this skill.

## 7. Workday `alpaca-publisher` manifests

The Workday side declares which Alpaca instances exist and what AWS resources they write into. Repo: [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher).

Two folder buckets exist, distinguished only by which Workday provisioner IAM role manages the secrets:

- `platsec_config/eng/` — HiredScore *dev*. Provisioner: `arn:aws:iam::989554100562:role/alpaca-publisher-provisioner-eng`.
- `platsec_config/prod/` — HiredScore *preprod*, *production*, and *legacy*. Provisioner: `arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod`.

Within each folder, every YAML entry is a **distinct Alpaca instance** (different trust material, different keys). Sharing a folder does not mean sharing values.

### 7.1 Truststores — `platsec_config/prod/truststore.yml`

Combined target state: 5 per-tier entries + 4 legacy entries.

```yaml
# Per-tier accounts (new architecture)
hiredscore-production-us-east-1:
  - key_arn: arn:aws:kms:us-east-1:992382387429:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:us-east-1:992382387429:secret:production/us-east-1/alpaca/truststore-<SUFFIX>
hiredscore-production-eu-central-1:
  - key_arn: arn:aws:kms:eu-central-1:992382387429:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:eu-central-1:992382387429:secret:production/eu-central-1/alpaca/truststore-<SUFFIX>
hiredscore-preprod-us-east-1:
  - key_arn: arn:aws:kms:us-east-1:273354670651:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:us-east-1:273354670651:secret:preprod/us-east-1/alpaca/truststore-<SUFFIX>
hiredscore-preprod-eu-central-1:
  - key_arn: arn:aws:kms:eu-central-1:273354670651:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:eu-central-1:273354670651:secret:preprod/eu-central-1/alpaca/truststore-<SUFFIX>

# Legacy account 749425658711 (still required while legacy services migrate)
hiredscore-legacy-production-us-east-1:
  - key_arn: arn:aws:kms:us-east-1:749425658711:key/77299bca-61e7-4a18-b482-430911d46131
    secret_arn: arn:aws:secretsmanager:us-east-1:749425658711:secret:production/0000/alpaca/truststore-nbeLN2
hiredscore-legacy-production-de-eu-central-1:
  - key_arn: arn:aws:kms:eu-central-1:749425658711:key/2b34340c-e048-40f7-b757-b140224439cf
    secret_arn: arn:aws:secretsmanager:eu-central-1:749425658711:secret:production/0000/alpaca/truststore-YnUhtB
hiredscore-legacy-preprod-us-east-1:
  - key_arn: arn:aws:kms:us-east-1:749425658711:key/6ad5fd99-7cfe-4fef-9f90-5bb447b3ef79
    secret_arn: arn:aws:secretsmanager:us-east-1:749425658711:secret:preprod/0000/alpaca/truststore-tZk0T9
hiredscore-legacy-preprod-eu-central-1:
  # Created manually via scripts/create-legacy-alpaca-truststore.sh
  - key_arn: arn:aws:kms:eu-central-1:749425658711:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:eu-central-1:749425658711:secret:preprod/0000/alpaca/truststore-<SUFFIX>
```

### 7.2 Dev truststore — `platsec_config/eng/truststore.yml`

```yaml
hiredscore-dev-us-west-2:
  - key_arn: arn:aws:kms:us-west-2:703671905811:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:us-west-2:703671905811:secret:dev/us-west-2/alpaca/truststore-<SUFFIX>
```

### 7.3 Services (keystores) — `platsec_config/prod/services.yml`

One entry per service x env x region in a per-tier account. Instance name format: `hiredscore-<env>-<region>-<service>`:

```yaml
req-service:
  - instance: hiredscore-production-us-east-1-req-service
    key_arn: arn:aws:kms:us-east-1:992382387429:key/<NEW-KMS-UUID>
    secret_arn: arn:aws:secretsmanager:us-east-1:992382387429:secret:production/us-east-1/req-service/alpaca/keystore-<SUFFIX>
    expiration_days: 23
```

For legacy-account services, the instance name uses the legacy parent (`hiredscore-legacy-<env>-<region>-<service>` or with `-de-` for production EU) and the secret prefix is `<env>/0000/<service>/alpaca/keystore`.

## 8. End-to-end flow

1. **HiredScore** (terragrunt or manual CLI) provisions an empty KMS CMK + Secrets Manager secret per the granularity above. Resource policies grant the Workday Alpaca Publisher IAM role `kms:Encrypt` / `kms:GenerateDataKey` and `secretsmanager:PutSecretValue` / `UpdateSecret` only on that exact secret.
2. **Workday** registers the new ARN pair in `alpaca-publisher` (`truststore.yml` or `services.yml`).
3. **Alpaca Publisher** writes the initial cert material into the Secrets Manager secret and rotates it on schedule. The ARN never changes; only the secret value does.
4. **Dovah sidecar** in each pod reads:
   - its service's **keystore** ARN (per-service) to sign outgoing JWTs to Workday, and
   - the shared **truststore** ARN for its (account, env, region) to validate incoming JWTs from Workday.

## 9. Backward compatibility

The existing per-segment Terragrunt callers under `aws/<env>/dplane/<region>/alpaca/<segment>/` and `hiredscore/aws/<region>/alpaca/<env>/<segment>/` remain valid — the module ships `moved {}` blocks so they plan as no-op after the refactor. Their truststores are deduplicated in a follow-up rollout, gated on each service's Dovah sidecar Helm values switching to the shared truststore ARN.

## 10. Design rationale

### 10.1 Workday's Alpaca model — one instance per HS endpoint

The `platsec_config/{eng,prod}/` folder split is **only about which provisioner IAM role manages the secrets** — not about whether the trust material is the same:

| HiredScore env | alpaca-publisher folder | Provisioner role |
|---|---|---|
| dev | `platsec_config/eng/` | `arn:aws:iam::989554100562:role/alpaca-publisher-provisioner-eng` |
| preprod, production, legacy | `platsec_config/prod/` | `arn:aws:iam::577413905703:role/alpaca-publisher-provisioner-prod` |

Each entry under either folder — e.g. `hiredscore-production-us-east-1`, `hiredscore-legacy-production-us-east-1`, `hiredscore-preprod-eu-central-1` — is a **distinct Alpaca instance**. Distinct instances → distinct trust material → distinct secret values, even when they share a folder. `production us-east-1` (per-tier) and `legacy production us-east-1` do **not** share trust material.

### 10.2 AWS forces region and account split on the container

| Reason | Detail |
|---|---|
| Secrets Manager is regional | A pod in `eu-central-1` cannot read a secret in `us-east-1` without cross-region `GetSecretValue` + IAM. |
| KMS CMK is regional | Every secret needs a CMK in the same region; you would duplicate the CMK anyway. |
| Account boundary | The legacy account `749425658711`, dev-dplane `703671905811`, preprod `273354670651`, and production `992382387429` are separate AWS accounts. ARNs are not portable across accounts, so each account that runs HS services needs its own truststore secret — even when the Workday Alpaca instance and trust material differ per (env, region). |
| Blast-radius scoping | The KMS policy condition `kms:EncryptionContext:SecretARN = ...:secret:<env>/<region>/...alpaca/keystore*` pins the provisioner role to that exact secret. Per-account, per-region containers keep this scope clean. |

### 10.3 Therefore

- **Keystore per Service x Env x Region x Account** — "per service" is required by Workday's identity model; the rest follows the Alpaca instance and AWS account/region scoping.
- **Truststore per Account x Env x Region** — each Alpaca instance has its own trust material, and the AWS container must live in the account+region where the consuming pods run.

### 10.4 Quick reference — which trust env applies?

| HiredScore env | alpaca-publisher folder | SUV behavior |
|---|---|---|
| dev | eng | SUVs use the dev cert chain (matches — SUV ↔ dev works out of the box). |
| preprod | prod | Workday SUVs use dev chain by default → will NOT validate against our preprod truststore. Use the SUV launcher "Use PDX Alpaca" option (see [Implementation Learnings — How To Test](https://confluence.workday.com/pages/viewpage.action?pageId=4118486632)). |
| production | prod | Same as preprod re. SUVs. Never connect a default SUV directly to prod for validation. |
