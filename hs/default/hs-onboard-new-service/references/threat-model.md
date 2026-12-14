# Threat Model (mainline step 7)

Every repo needs a threat model. This step is a thin pointer — the work belongs to the
**`hs-create-threat-model`** skill.

## Delegate

Run **`hs-create-threat-model`**. It produces a TackrBot-format **STRIDE** threat model in
YAML (assets, attack vectors, risk ratings, mitigations) and can use Groundcover observability
to ground the analysis.

## Where it lives

Commit the threat model YAML into the service repo per
[Setting up threat model docs in a repo](https://confluence.workday.com/display/~nicholas.aiello/Setting+up+threat+model+docs+in+a+repo).
Program context and requirements:
[Repo Threat Modeling](https://confluence.workday.com/display/HSINFRA/Repo+Threat+Modeling).

## Definition of done

- STRIDE YAML generated, reviewed, and committed to the repo (Janus picks it up).
- Each identified risk has a rating and a mitigation or an accepted-risk note.
