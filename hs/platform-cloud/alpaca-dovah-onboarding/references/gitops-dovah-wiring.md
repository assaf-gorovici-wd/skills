# gitops Dovah wiring (Phase E reference)

The **thin glue** for turning applied+registered Alpaca secrets into a running
Dovah sidecar. This file covers only what is *not* owned by another skill:
enabling the sidecar, delegating ARN population, bumping the chart, and pointing
the app at the sidecar. The six Alpaca ARN fields themselves are owned by the
gitops `update-alpaca-dovah-values` skill — **do not hand-derive them here**.

Prerequisite: the keystore + shared truststore already exist and are registered
in `alpaca-publisher` (Phases A–D of the umbrella). Only then do the ARNs the
sidecar needs resolve.

---

## Step 1 — Enable the Dovah sidecar (onechart explicit mode)

`onechart` has first-class Dovah support. Prefer **explicit mode**
(`dovahSidecar.enabled: true`); the chart then auto-creates the native
init/sidecar container, the `dovah` service port (`50010`), the ConfigMap
(`<release>-dovah` `service.properties`), and the volume — no manual
`containers.dovah-sidecar`, no manual port, no manual volume.

Canonical example: `onechart/charts/onechart/examples/explicit-dovah/helm/values.yaml`.

In the service's base values (`gitops/<service>/helm/values.yaml`; for umbrella
charts prefix with the subchart alias, e.g. `screenit.dovahSidecar`):

```yaml
dovahSidecar:
  enabled: true                 # flip from false
  image:
    tag: "15.16.3"              # pin a current dovah-sidecar tag
  config:
    alpaca:
      authorizedServices: "HIREDSCORE"   # inbound allowlist (add OTS etc. only if needed)
    # region / serviceSecretKey / rootCertsSecretKey come from the dovah-<env>.yaml
    # region map (Step 2) — do NOT hardcode them here
  # health probes on 50010 — copy from the explicit-dovah example
```

Notes:
- `authorizedServices` is the inbound allowlist (who may call us). Keep it
  minimal; `HIREDSCORE` is the default for HS↔HS/WD.
- The pod's ServiceAccount must be the `extensions` IRSA SA so the sidecar can
  read the secrets at runtime (`serviceAccount.name: <service>-extensions` /
  the example's `extensions.serviceAccount`).

## Step 2 — Populate the Alpaca ARNs (DELEGATE)

Do **not** write the six ARN fields by hand. Use the gitops repo skill
**`update-alpaca-dovah-values`** — it sources every value from
`alpaca-publisher` (`platsec_config/{eng,prod}/{services,truststore}.yml`),
handles both layouts, applies the wildcard rules, and ships a validator.

Two layouts (the skill auto-detects):

| Layout | Files | ARN keys location |
|---|---|---|
| A — per-cell | `<service>/<cell>/dovah-values.yaml` | flat `publisher` + `extensions.aws.dovah` |
| B — per-env region map | `<service>/dovah-<env>.yaml` | `global.dovah.regions.<region>` (the 2 `*Key`) + `extensions.aws.dovah.regions.<region>` (the 4 KMS/Arn) |

The six fields (mapping owned by `update-alpaca-dovah-values`):
- Keystore (per service): `serviceSecretKey`, `serviceSecretKmsKeyArn`, `serviceSecretArn` (wildcard `-*`)
- Truststore (shared): `rootCertsSecretKey`, `rootCertsSecretKmsKeyArn`, `rootCertsSecretArn` (wildcard `-*`)

Mnemonic: `serviceSecret*` = **keystore** (our service); `rootCerts*` =
**truststore** (shared root CAs). `*Key` keeps the real `-<6char>` suffix;
`*Arn` ends with `-*`.

The `extensions.aws.dovah[.regions.<region>]` block is what the chart turns into
the pod's **IAM policy** (`kms:Decrypt` + `secretsmanager:GetSecretValue` on the
keystore/truststore ARNs) — so filling that block *is* the IAM step. There is no
separate hand-written inline policy to add.

Then validate (no AWS calls — shape/consistency only):

```bash
cd ~/hiredscore/git/gitops
.cursor/skills/update-alpaca-dovah-values/scripts/validate-dovah-values.sh <service-dir>
```

Exit `0` = every folder/region entry passes. Do not open the PR until green.

## Step 3 — Bump the onechart dependency (if needed)

If the pinned `onechart` version predates the `dovahSidecar` explicit support
you rely on, bump it in `gitops/<service>/helm/Chart.yaml` and re-resolve deps.

## Step 4 — Point the app at the sidecar

The app speaks plain HTTP to the sidecar on `localhost:50010`; the sidecar does
all crypto:
- create outbound JWT: `POST localhost:50010/alpaca/<tenant>/jwt/create`
- validate inbound JWT: `.../jwt/validate`

No AWS SDK / keystore access in the app itself — that's the sidecar's job.

---

## Verify

- `validate-dovah-values.sh` green for the service.
- After deploy: `service_cert_expiry_millis` metric present and the sidecar logs
  show both keystore + truststore secret values loaded.
- Chain sanity (optional, needs AWS creds): decode the keystore leaf and confirm
  its `Issuer` chains to a `Subject` in the truststore list
  (`openssl x509 -noout -subject -issuer`).

## Real example

`gitops/screenit/dovah-production.yaml` (Layout B) already carries the populated
region map for `us-east-1` + `eu-central-1` (keystore + truststore `*Key` under
`global.dovah.regions`, KMS/Arn under `extensions.aws.dovah.regions`). The
remaining step for screenit is flipping `screenit.dovahSidecar.enabled: true`.

## Related
- `update-alpaca-dovah-values` (gitops) — ARN field mapping + validator (source of truth for Step 2)
- `dovah-sidecar` (platform-cloud) — sidecar properties, ports, rotation
- `dovah-native-migration` (gitops) — migrating off the legacy manual sidecar
