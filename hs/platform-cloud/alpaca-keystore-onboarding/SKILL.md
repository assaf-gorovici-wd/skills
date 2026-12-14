---
name: alpaca-keystore-onboarding
description: End-to-end knowledge map for onboarding a HiredScore service to Workday Alpaca via the terragrunt repo — what each of the four Alpaca skills in `hiredscore/git/terragrunt/.cursor/skills/` does (`alpaca-truststore-create`, `alpaca-keystore-create`, `alpaca-publisher-register-truststore`, `alpaca-publisher-register`), how keystores and truststores are structured (per-tier vs legacy accounts, granularity, naming conventions, KMS+Secrets Manager resources), and the full step-by-step flow including the Workday `sppr/alpaca-publisher` PR that wires the freshly applied ARNs into `platsec_config/{eng,prod}/{services,truststore}.yml`. Use when onboarding a new service to Alpaca, when bringing up a new (account x env x region) endpoint, when asked "how do I add an alpaca keystore end to end", "what's the alpaca publisher PR for", "which terragrunt alpaca skill do I use first", or when navigating between the keystore/truststore terragrunt skills and the alpaca-publisher repo PR.
---

# alpaca-keystore-onboarding

End-to-end **knowledge & navigation** skill for the HiredScore ↔ Workday
Alpaca onboarding workflow. It does **not** scaffold files itself —
instead it explains the structure, points to the four authoritative
**terragrunt** skills that do the work, and walks the full path from
zero to a service that authenticates via the Dovah sidecar, including
the cross-repo PR to Workday's `sppr/alpaca-publisher`.

For deep architecture (granularity, KMS encryption-context, JWT flow,
all 4 accounts, inventories), read the companion skill
[`hs-alpaca`](../hs-alpaca/SKILL.md). This skill is the **process /
how-to-onboard** view; `hs-alpaca` is the **architecture reference**.

---

## 1. The four terragrunt skills

All four live in [`hiredscore/git/terragrunt/.cursor/skills/`](https://github.com/HiredScore/terragrunt/tree/master/.cursor/skills)
and wrap the same module ([`modules/aws/alpaca`](https://github.com/HiredScore/terragrunt/tree/master/modules/aws/alpaca)).
They split along two axes: **provision vs register**, and
**truststore vs keystore**.

| | Truststore (shared per env+region) | Keystore (per service) |
|---|---|---|
| **Provision (terragrunt)** | [`alpaca-truststore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-truststore-create/SKILL.md) — scaffolds `aws/<env>/dplane/<region>/alpaca-truststore/` (per-tier) or `hiredscore/aws/<region>/alpaca/<env>/alpaca-truststore/` (legacy). One per `(account, env, region)`. | [`alpaca-keystore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-keystore-create/SKILL.md) — scaffolds `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` (per-tier) or `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/` (legacy). One per service per `(env, region)`. |
| **Register with `alpaca-publisher`** | [`alpaca-publisher-register-truststore`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register-truststore/SKILL.md) — wraps `scripts/add_hiredscore_truststore.py`. Appends top-level `hiredscore-<env>-<region>:` entry to `truststore.yml`. | [`alpaca-publisher-register`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register/SKILL.md) — wraps `scripts/add_hiredscore_keystore.py`. Appends `- instance: <env>-<region>-<service>` entry under the `hiredscore:` block of `services.yml`. |

Both register scripts are **idempotent**, **dry-run first**, and resolve
live KMS + Secrets Manager ARNs via AWS CLI before inserting.

---

## 2. Structure refresher — keystore vs truststore

```
Workday side                                       HiredScore side
─────────────                                      ───────────────
sppr/alpaca-publisher  (manifest repo, Workday-side)
  platsec_config/eng/  → dev publisher role → dev account 703671905811
  platsec_config/prod/ → prod publisher role → preprod 273354670651
                                              production 992382387429
                                              legacy   749425658711

For each HS endpoint Alpaca creates an "instance":
  hiredscore-<env>-<region>          (per-tier)
  hiredscore-legacy-<env>-<region>   (legacy account; EU prod uses
                                       hiredscore-legacy-production-de-eu-central-1)
        │
        ├── truststore.yml  (top-level key)  → HS truststore secret
        │                                       1 per (account x env x region)
        │                                       Dovah sidecar VALIDATES inbound
        │                                       Workday → HS JWTs
        │
        └── services.yml    (entries under `hiredscore:`) → HS keystore secrets
                                                            1 per (service x env x region)
                                                            Dovah sidecar SIGNS
                                                            outbound HS → WD JWTs
```

### Granularity rules

| Resource | Scope | Count |
|---|---|---|
| **Truststore** secret + KMS CMK | `(account, env, region)` | One, shared by every service in that scope |
| **Keystore** secret + KMS CMK | `(account, env, region, service)` | One per service |

### Per-stack AWS resources (always 3 to add on first `terragrunt run apply`)

1. KMS CMK
2. KMS alias  (`alias/<env>-<region>-alpaca-kms-truststore` or `alias/<env>-<region>-<service>-alpaca-kms-keystore`)
3. Secrets Manager secret (initially **empty** — Alpaca Publisher populates it on its rotation cycle). The secret resource policy is **inline** on the secret, so it is not a separate resource in the plan.

### Naming (composed by `modules/aws/alpaca`)

| Variant | Truststore secret prefix | Keystore secret prefix |
|---|---|---|
| **per-tier** | `<env>/<region>/alpaca/truststore` | `<env>/<region>/<service>/alpaca/keystore` |
| **legacy** (`name_override = "<env>-0000-alpaca"` / `cell_number = "0000"`) | `<env>/0000/alpaca/truststore` | `<env>/0000/<service>/alpaca/keystore` |

### Instance names (must match the register scripts)

| Variant | Truststore (top-level YAML key) | Keystore (`instance:` field) |
|---|---|---|
| per-tier | `hiredscore-<env>-<region>` | `<env>-<region>-<service>` |
| legacy | `hiredscore-legacy-<env>-<region>` (EU prod quirk: `…-de-eu-central-1`) | `<env>-legacy-<region>-<service>` |

---

## 3. End-to-end onboarding flow

Use this when adding a brand-new service to Alpaca **for the first time
in its (env, region)**. If the shared truststore already exists, skip
steps 1–4.

### Phase A — HiredScore terragrunt (truststore, one-time per env+region)

> Skip entirely if `aws/<env>/dplane/<region>/alpaca-truststore/` (per-tier)
> or `hiredscore/aws/<region>/alpaca/<env>/alpaca-truststore/` (legacy)
> already exists.

1. **Scaffold the shared truststore** — invoke
   [`alpaca-truststore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-truststore-create/SKILL.md).
2. **`terragrunt run plan`** in the new folder — expect `3 to add`.
3. **`terragrunt run apply`** — KMS+secret exist but the secret is empty.
4. **PR the terragrunt change** with title:
   `HSDEV-XXXXX add <per-tier|legacy> alpaca truststore for <env>/<region>`

### Phase B — Workday alpaca-publisher (truststore registration)

5. **Register the truststore** — invoke
   [`alpaca-publisher-register-truststore`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register-truststore/SKILL.md).
   It runs `scripts/add_hiredscore_truststore.py` in dry-run, then for
   real, inserting a top-level `hiredscore-<env>-<region>:` entry into
   the appropriate file:

   | Env source | Target file in `sppr/alpaca-publisher` |
   |---|---|
   | `dev` | `platsec_config/eng/truststore.yml` |
   | `preprod` / `production` / `legacy` | `platsec_config/prod/truststore.yml` |

6. **PR the alpaca-publisher change** to
   [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher)
   via a **personal fork** (see [§4 Fork-based PR workflow](#4-fork-based-pr-workflow-to-sppralpaca-publisher) below).
   Title: `HSDEV-XXXXX: register alpaca truststore <instance-name>`.
   Body must follow the upstream
   [`.github/PULL_REQUEST_TEMPLATE.md`](https://ghe.megaleo.com/sppr/alpaca-publisher/blob/master/.github/PULL_REQUEST_TEMPLATE.md)
   checklist and link the HiredScore terragrunt PR from step 4.

7. **Wait for Workday merge + first rotation** before moving on. The
   truststore secret value remains empty until Alpaca Publisher writes
   the trust chain on its own rotation schedule.

### Phase C — HiredScore terragrunt (per-service keystore)

8. **Scaffold the per-service keystore** — invoke
   [`alpaca-keystore-create`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-keystore-create/SKILL.md)
   under `aws/<env>/dplane/<region>/alpaca-keystore/<service>/` (per-tier)
   or `hiredscore/aws/<region>/alpaca/<env>/alpaca-keystore/<service>/`
   (legacy). The skill refuses to scaffold unless the parent truststore
   stack exists.
9. **`terragrunt run plan`** — expect `3 to add`.
10. **`terragrunt run apply`** — empty secret created.
11. **PR the terragrunt change** with title
    `HSDEV-XXXXX add alpaca keystore for <service> in <env>/<region>`.

### Phase D — Workday alpaca-publisher (keystore registration)

12. **Register the keystore** — invoke
    [`alpaca-publisher-register`](https://github.com/HiredScore/terragrunt/blob/master/.cursor/skills/alpaca-publisher-register/SKILL.md).
    It runs `scripts/add_hiredscore_keystore.py` in dry-run, then for
    real, inserting a `- instance: <env>-<region>-<service>` entry under
    the `hiredscore:` block of:

    | Env source | Target file |
    |---|---|
    | `dev` | `platsec_config/eng/services.yml` |
    | `preprod` / `production` / `legacy` | `platsec_config/prod/services.yml` |

    The inserted block looks like:

    ```yaml
      - instance: <env>-<region>-<service>
        key_arn: arn:aws:kms:<region>:<account>:key/<uuid>
        secret_arn: arn:aws:secretsmanager:<region>:<account>:secret:<prefix>/keystore-<6chars>
        expiration_days: 23
    ```

13. **PR the alpaca-publisher change** to
    [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher)
    via a **personal fork** (see [§4 Fork-based PR workflow](#4-fork-based-pr-workflow-to-sppralpaca-publisher) below).
    Title: `HSDEV-XXXXX: register alpaca keystore <instance-name>`.
    Body must follow the upstream
    [`.github/PULL_REQUEST_TEMPLATE.md`](https://ghe.megaleo.com/sppr/alpaca-publisher/blob/master/.github/PULL_REQUEST_TEMPLATE.md)
    checklist and link the HiredScore terragrunt PR from step 11.

### Phase E — Service wiring (gitops, out of scope of these skills)

14. **Wire the ARNs into the service's Helm chart** — `dovah-sidecar`
    consumes the keystore ARN
    (`arn:aws:secretsmanager:<region>:<account>:secret:<env>/<region>/<service>/alpaca/keystore`)
    + the shared truststore ARN
    (`arn:aws:secretsmanager:<region>:<account>:secret:<env>/<region>/alpaca/truststore`).
    See the local
    [`dovah-sidecar`](../dovah-sidecar/SKILL.md) skill.
15. **Verify** — after deploy, check the `service_cert_expiry_millis`
    metric and Dovah sidecar logs to confirm both keystore and
    truststore secret values are now populated and the JWT exchange
    with Workday Alpaca works.

---

## 4. Fork-based PR workflow to `sppr/alpaca-publisher`

`sppr/alpaca-publisher` is a Workday GHE repo — HiredScore engineers
**cannot push branches directly**. Both the truststore PR (Phase B)
and the keystore PR (Phase D) must go through a **personal fork**.

> **Before opening either PR, read the upstream
> [`README.md`](https://ghe.megaleo.com/sppr/alpaca-publisher/blob/master/README.md)
> and
> [`.github/PULL_REQUEST_TEMPLATE.md`](https://ghe.megaleo.com/sppr/alpaca-publisher/blob/master/.github/PULL_REQUEST_TEMPLATE.md)
> and follow their instructions.** The PR template's checklist is the
> source of truth — copy it into the PR body verbatim and tick the boxes.

### One-time fork setup

1. Create a personal fork of `sppr/alpaca-publisher` via the GHE UI.
2. Wire the local clone at `~/hiredscore/git/alpaca-publisher` to use the
   fork as `origin` and the upstream Workday repo as `upstream`:
   ```bash
   cd ~/hiredscore/git/alpaca-publisher
   git remote rename origin upstream 2>/dev/null || true
   git remote set-url upstream https://ghe.megaleo.com/sppr/alpaca-publisher.git
   git remote add origin https://ghe.megaleo.com/<your-ghe-user>/alpaca-publisher.git
   git remote -v
   ```
   `origin` must point at your fork (push target); `upstream` at
   `sppr/alpaca-publisher` (read-only base).

### Per-PR flow

> **Auth check first:** `gh auth status --hostname ghe.megaleo.com`. If not
> logged in, both `gh pr create` below and any GHE-integrated MCP PR-creation
> tool will fail with `401 Unauthorized`. Push the branch regardless (it still
> works over `git`/SSH) and fall back to opening the PR via the browser compare
> URL: `https://ghe.megaleo.com/sppr/alpaca-publisher/compare/master...<your-ghe-user>:HSDEV-XXXXX-register-<instance-name>`.

```bash
cd ~/hiredscore/git/alpaca-publisher
git fetch upstream
git checkout -b HSDEV-XXXXX-register-<instance-name> upstream/master

# the register script (alpaca-publisher-register / -truststore)
# has already inserted the entry on this branch
git add platsec_config/
git commit -m "HSDEV-XXXXX register alpaca <truststore|keystore> <instance-name>"

git push -u origin HEAD
gh pr create \
  --repo sppr/alpaca-publisher \
  --base master \
  --head <your-ghe-user>:HSDEV-XXXXX-register-<instance-name> \
  --title "HSDEV-XXXXX: register alpaca <truststore|keystore> <instance-name>"
```

### PR template requirements (from upstream `.github/PULL_REQUEST_TEMPLATE.md`)

- **Title** starts with a JIRA ID in capital letters
  (`HSDEV-XXXXX: <short description>`).
- **Body** includes the upstream checklist verbatim with each item ticked:
  prerequisites confirmed, secret + IAM permissions verified, PR-validation
  tests green, and a Slack/contact channel SPPR can reach the HiredScore
  team on for cert/secret incidents.
- **Body** must also link the matching HiredScore terragrunt PR from
  Phase A (truststore) or Phase C (keystore).
- After opening, **ping `#sppr-public`** for review per the template's
  final instruction.

---

## 5. Where the PRs land

Two repos receive PRs in every onboarding:

| Repo | What lands | When | PR title |
|---|---|---|---|
| `HiredScore/terragrunt` | Truststore stack (`alpaca-truststore/`) | Phase A (skip if exists) | `HSDEV-XXXXX add <per-tier\|legacy> alpaca truststore for <env>/<region>` |
| `sppr/alpaca-publisher` (Workday GHE) | Top-level `hiredscore-<env>-<region>:` block in `truststore.yml` | Phase B | `HSDEV-XXXXX register alpaca truststore <instance-name>` |
| `HiredScore/terragrunt` | Keystore stack (`alpaca-keystore/<service>/`) | Phase C | `HSDEV-XXXXX add alpaca keystore for <service> in <env>/<region>` |
| `sppr/alpaca-publisher` (Workday GHE) | `- instance: …` entry under `hiredscore:` in `services.yml` | Phase D | `HSDEV-XXXXX register alpaca keystore <instance-name>` |

The `sppr/alpaca-publisher` PRs are the **cross-repo step that bridges
HiredScore IaC to Workday platform automation**. Without them the
Secrets Manager secrets stay empty forever and Dovah-sidecar JWT
exchange never succeeds.

---

## 6. Decision tree — which skill to invoke first

```
Adding a service to Alpaca?
├── Does the (env x region) truststore exist on the HS side?
│    ├── No  → start with `alpaca-truststore-create`     (Phase A → B)
│    └── Yes → skip to keystore creation                 (Phase C → D)
│
├── Does the per-service keystore stack exist?
│    ├── No  → `alpaca-keystore-create`                  (Phase C)
│    └── Yes → skip to register                          (Phase D)
│
└── Is the keystore applied but missing from services.yml?
     └── `alpaca-publisher-register`                     (Phase D only — backfill)
```

The two register skills are **safe to re-run** — they print
`skipped (already present)` if the entry exists.

---

## 7. Common pitfalls

| Symptom | Likely cause | Fix |
|---|---|---|
| Secret is still empty days after PRs merged | `alpaca-publisher` PR not merged on Workday side, or first rotation not yet run | Ping Workday Alpaca team referencing the `sppr/alpaca-publisher` PR; rotation cadence is documented in the Uptake Guide |
| `ResourceNotFoundException` from the register script | Terragrunt apply was partial — KMS exists but secret does not | `cd <stack> && terragrunt run apply` again, then re-run the register script |
| `AccessDenied` **or** `NotFoundException` (alias/secret not found) from the register script | Wrong AWS profile — `NotFoundException` means the active profile resolved to a *different, valid* account rather than lacking permissions | Pass `--profile <p>`; verify with `aws --profile <p> sts get-caller-identity` that it matches the expected account for that env |
| Atlantis re-creates an already-applied stack / `EntityAlreadyExists` on `atlantis apply` | Terragrunt repos gated by Atlantis (e.g. `HiredScore/terragrunt`) use a server-side named workspace per project directory, separate from the CLI's `default` workspace; a cached plan predating a local/out-of-band apply is stale | Comment `atlantis plan` fresh immediately before `atlantis apply`; confirm it now shows `0 to add` for anything already applied |
| `401 Unauthorized` from `gh pr create` or an MCP PR-creation tool | Not authenticated against `ghe.megaleo.com` | Push the branch to your fork manually; open the PR via the browser compare URL instead |
| Service can't validate Workday JWT but its own JWT is accepted | Truststore wasn't registered, or Dovah sidecar points at the wrong truststore ARN | Re-check Phase B PR + the `dovah-sidecar` Helm values |
| Legacy EU production has a weird `-de-` infix | Historical naming quirk — instance is `hiredscore-legacy-production-de-eu-central-1` | The register scripts apply this quirk automatically; do **not** override |

---

## 8. Out of scope

- **Deep architecture / KMS encryption-context / JWT internals** — see
  [`hs-alpaca`](../hs-alpaca/SKILL.md) and the linked Confluence pages.
- **Dovah sidecar Helm wiring** — see the local
  [`dovah-sidecar`](../dovah-sidecar/SKILL.md) skill.
- **Importing pre-existing legacy truststores into terragrunt state** —
  the four historical legacy truststores were created manually; do not
  re-provision them with `alpaca-truststore-create` without an explicit
  state import.

---

## 9. Reference

- Companion architecture skill: [`hs-alpaca`](../hs-alpaca/SKILL.md)
- Consumer-side skill: [`dovah-sidecar`](../dovah-sidecar/SKILL.md)
- Terragrunt module: [`modules/aws/alpaca/`](https://github.com/HiredScore/terragrunt/tree/master/modules/aws/alpaca)
- Terragrunt scripts:
  [`scripts/add_hiredscore_truststore.py`](https://github.com/HiredScore/terragrunt/blob/master/scripts/add_hiredscore_truststore.py),
  [`scripts/add_hiredscore_keystore.py`](https://github.com/HiredScore/terragrunt/blob/master/scripts/add_hiredscore_keystore.py)
- Workday repo: [`sppr/alpaca-publisher`](https://ghe.megaleo.com/sppr/alpaca-publisher)
- Confluence:
  [HiredScore Alpaca Structure (Keystores & Truststores)](https://confluence.workday.com/pages/viewpage.action?pageId=4444390136),
  [Alpaca Publisher — Uptake Guide for Service Teams](https://confluence.workday.com/display/SPD/Alpaca+Publisher+-+Uptake+Guide+for+Service+Teams)
