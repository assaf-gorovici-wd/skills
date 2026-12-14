# Alpaca creation runbooks

Step-by-step flows for creating Alpaca keystores and truststores in
each AWS account. All paths are inside the HiredScore `terragrunt` repo
unless noted.

## 1. Per-tier truststore (one per env x region per per-tier account)

**Goal:** create the shared truststore for a HiredScore `(env, region)`
endpoint in one of the per-tier accounts (`703671905811` / `273354670651`
/ `992382387429`).

**Preconditions:**

- `aws/<env>/alpaca.hcl` exists and pins `alpaca_provisioner_arn`.
- `aws/<env>/dplane/<region>/region.hcl` exists.
- The target folder `aws/<env>/dplane/<region>/alpaca-truststore/` does
  NOT yet exist.

**Steps:**

1. Scaffold via the terragrunt Cursor skill
   `.cursor/skills/alpaca-truststore-create/SKILL.md` (variant
   `per-tier`), or copy the canonical
   `aws/preprod/dplane/us-east-1/alpaca-truststore/terragrunt.hcl`.
2. `cd aws/<env>/dplane/<region>/alpaca-truststore/` and run
   `terragrunt run plan`. Expected: **3 to add, 0 to change, 0 to
   destroy**. If not, stop and investigate `provisioner_arn` /
   `account_id`.
3. `terragrunt run apply`.
4. The secret is created empty — Alpaca Publisher writes the trust
   chain on its own rotation schedule.
5. Open a PR on
   [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher)
   adding to `platsec_config/<eng|prod>/truststore.yml`:

   ```yaml
   hiredscore-<env>-<region>:
     - key_arn:    arn:aws:kms:<region>:<account>:key/<NEW-UUID>
       secret_arn: arn:aws:secretsmanager:<region>:<account>:secret:<env>/<region>/alpaca/truststore-<SUFFIX>
   ```

   Use `platsec_config/eng/` for dev, `platsec_config/prod/` for preprod
   and production.

6. Once Workday Platform Security merges, Alpaca Publisher writes the
   initial trust chain and starts rotation.

## 2. Per-tier keystore (per service x env x region in per-tier account)

**Goal:** create a per-service keystore for a HiredScore service running
in a per-tier account.

**Preconditions:**

- The shared truststore for `(env, region)` already exists at
  `aws/<env>/dplane/<region>/alpaca-truststore/`. If not, run §1 first.
- `aws/<env>/alpaca.hcl` is in place.
- The target folder
  `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` does NOT yet
  exist.

**Steps:**

1. Scaffold via the terragrunt Cursor skill
   `.cursor/skills/alpaca-keystore-create/SKILL.md` (variant
   `per-tier`), or copy the canonical
   `aws/preprod/dplane/us-east-1/alpaca-keystore/example-service/`.
   Rename the inner folder to your service.
2. The folder name becomes the `service` input via
   `basename(get_terragrunt_dir())`. The module composes:
   ```
   base_name      = <env>-<region>-<service>-alpaca
   secret_prefix  = <env>/<region>/<service>/alpaca
   ```
3. `terragrunt run plan` → expect **3 to add**.
4. `terragrunt run apply`.
5. Open a PR on `sppr/alpaca-publisher` adding to
   `platsec_config/<eng|prod>/services.yml`:

   ```yaml
   <service>:
     - instance: hiredscore-<env>-<region>-<service>
       key_arn:    arn:aws:kms:<region>:<account>:key/<NEW-UUID>
       secret_arn: arn:aws:secretsmanager:<region>:<account>:secret:<env>/<region>/<service>/alpaca/keystore-<SUFFIX>
       expiration_days: 23
   ```

6. Wire the keystore secret ARN into the service's Helm chart values
   for the Dovah sidecar
   (`dovah.sidecar.alpaca.publisher.service.secret.key`), alongside the
   shared truststore ARN
   (`dovah.sidecar.alpaca.publisher.root.certs.secret.key`).

## 3. Legacy-account keystore (per service x env x region in `749425658711`)

**Goal:** create a per-service keystore for a HiredScore service still
running in the legacy account `749425658711`.

**Preconditions:**

- `hiredscore/aws/<region>/alpaca.hcl` exists with the prod publisher
  ARN. If `us-east-1` doesn't have one yet, copy
  `hiredscore/aws/eu-central-1/alpaca.hcl` verbatim.
- The historical legacy truststore for `(env, region)` already exists
  in account `749425658711` (`<env>/0000/alpaca/truststore`). All 4
  exist (`production us-east-1`, `production eu-central-1`,
  `preprod us-east-1`, `preprod eu-central-1` — the last one was
  created via the script in §4).
- The target folder
  `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/`
  does NOT yet exist.

**Steps:**

1. Scaffold via the terragrunt Cursor skill
   `.cursor/skills/alpaca-keystore-create/SKILL.md` (variant `legacy`),
   or copy the canonical example
   `hiredscore/aws/eu-central-1/alpaca/production/alpaca-keystore/example-service/`
   (or its us-east-1 sibling).
2. Set the stack locals to your `(env, region)`. The terragrunt.hcl
   includes:
   ```hcl
   locals {
     environment = "<env>"        # "production" or "preprod"
     region      = "<region>"     # "us-east-1" or "eu-central-1"
     account_id  = "749425658711"
     service     = basename(get_terragrunt_dir())
   }
   inputs = {
     create_keystore   = true
     create_truststore = false
     name_override     = "${local.environment}-0000-${local.service}-alpaca"
     # → secret: <env>/0000/<service>/alpaca/keystore
     # → alias:  alias/<env>-0000-<service>-alpaca-kms-keystore
   }
   ```
3. `terragrunt run plan` → expect **3 to add**.
4. `terragrunt run apply`.
5. Register in `sppr/alpaca-publisher` → `platsec_config/prod/services.yml`:

   ```yaml
   <service>:
     - instance: hiredscore-legacy-<env>-<region>-<service>
       # for legacy production EU use -de-:
       # instance: hiredscore-legacy-production-de-eu-central-1-<service>
       key_arn:    arn:aws:kms:<region>:749425658711:key/<NEW-UUID>
       secret_arn: arn:aws:secretsmanager:<region>:749425658711:secret:<env>/0000/<service>/alpaca/keystore-<SUFFIX>
       expiration_days: 23
   ```

6. Wire ARNs into the service's Helm chart values; the shared
   truststore ARN is the historical legacy one in the same account +
   region: `<env>/0000/alpaca/truststore`.

## 4. Legacy-account truststore (rare; usually manual)

**Goal:** create or backfill a shared truststore in the legacy account
`749425658711`.

**Status:** the 3 historical legacy truststores
(`hiredscore-legacy-production-us-east-1`,
`hiredscore-legacy-preprod-us-east-1`,
`hiredscore-legacy-production-de-eu-central-1`) and the 4th
(`hiredscore-legacy-preprod-eu-central-1`) were all created **outside
Terragrunt** to keep the four consistent. Going forward, use the
manual script below; do NOT attempt a Terragrunt import unless you also
plan to import the other three.

### 4.1 Manual creation via the bundled script

Path: `scripts/create-legacy-alpaca-truststore.sh` (in this skill).

```bash
# preview only — no AWS writes
./scripts/create-legacy-alpaca-truststore.sh --profile legacy-admin --dry-run

# real run (defaults: env=preprod, region=eu-central-1)
./scripts/create-legacy-alpaca-truststore.sh --profile legacy-admin

# different legacy endpoint
./scripts/create-legacy-alpaca-truststore.sh \
  --profile legacy-admin \
  --env production \
  --region us-east-1
```

The script:

- Verifies the AWS profile resolves to `749425658711`.
- Refuses to proceed if the KMS alias
  `alias/<env>-0000-alpaca-kms-truststore` or the secret
  `<env>/0000/alpaca/truststore` already exists.
- Creates KMS key with rotation enabled, the alias, the Secrets Manager
  secret encrypted with that key, and attaches the secret resource
  policy. Encryption context and policy are identical to what the
  Terragrunt module would generate.
- Prints the final `key_arn` and `secret_arn` ready to paste into the
  `alpaca-publisher` PR.
- On partial failure prints the exact `kms schedule-key-deletion` and
  `secretsmanager delete-secret` cleanup commands using the IDs it
  already created.

After the script succeeds, open the `sppr/alpaca-publisher` PR:

```yaml
hiredscore-legacy-<env>-<region>:
  - key_arn:    <printed by script>
    secret_arn: <printed by script>
```

### 4.2 Alternative: Terragrunt-managed legacy truststore

Only for brand-new legacy `(env, region)` endpoints that do not yet
exist on AWS — the existing 4 are intentionally not in Terragrunt
state.

Scaffold via `.cursor/skills/alpaca-truststore-create/SKILL.md` (variant
`legacy`). The stack uses:

```hcl
locals {
  environment = "<env>"
  region      = "<region>"
  account_id  = "749425658711"
}
inputs = {
  create_keystore   = false
  create_truststore = true
  name_override     = "${local.environment}-0000-alpaca"
  # → secret: <env>/0000/alpaca/truststore
  # → alias:  alias/<env>-0000-alpaca-kms-truststore
}
```

`terragrunt run plan` → expect **3 to add** → `terragrunt run apply` →
register in `platsec_config/prod/truststore.yml` exactly as the
manual flow.

## 5. Common follow-up wiring (Dovah sidecar)

For any new keystore or truststore, the service's gitops Helm values
need both ARNs wired into the Dovah sidecar:

```yaml
dovahSidecar:
  alpaca:
    publisher:
      service:
        secret:
          # per-service keystore ARN (this stack)
          key: arn:aws:secretsmanager:<region>:<account>:secret:.../alpaca/keystore
      root:
        certs:
          secret:
            # shared truststore ARN (sibling stack or historical legacy)
            key: arn:aws:secretsmanager:<region>:<account>:secret:.../alpaca/truststore
```

See the `dovah-sidecar` skill (same scope) for the full Helm reference,
including authorized-services allowlist and JVM heap tuning.

## 6. Verification after rotation lands

1. Check the secret has a value:
   ```bash
   aws secretsmanager describe-secret --secret-id <secret-arn> --profile <profile>
   # look at LastChangedDate, KmsKeyId
   ```
2. Check the Dovah sidecar metric `service_cert_expiry_millis` is
   non-zero in Grafana — that means the sidecar successfully read and
   parsed the keystore.
3. For end-to-end validation, send a request through the service and
   inspect the JWT.

## 7. Decommission / cleanup

- KMS keys must be scheduled for deletion (not deleted immediately).
  Use `aws kms schedule-key-deletion --pending-window-in-days 30` (or 7
  for cleanup of a failed create).
- Secrets Manager: `aws secretsmanager delete-secret
  --recovery-window-in-days 7` (or
  `--force-delete-without-recovery` for failed-create cleanup).
- Remove the `alpaca-publisher` YAML entry **before** deleting the AWS
  resources — otherwise Alpaca Publisher will keep trying to write to
  the missing secret.

## 8. References

- [architecture.md](architecture.md) — full structure.
- Confluence: [HiredScore Alpaca Structure](https://confluence.workday.com/pages/viewpage.action?pageId=4444390136).
- Workday: [Alpaca Publisher — Uptake Guide](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams).
- Tracking: [HSDEV-39566](https://jira2.workday.com/browse/HSDEV-39566) (epic), [HSDEV-46038](https://jira2.workday.com/browse/HSDEV-46038) (module refactor).
