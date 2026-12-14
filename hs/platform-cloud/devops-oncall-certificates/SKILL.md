---
name: devops-oncall-certificates
description: Oncall triage for cluster certificate health — cert-manager controller/webhook/cainjector state, individual Certificate/CertificateRequest resources, and blackbox-exporter SSL endpoint expiry probes. Runs deterministic kubectl/openssl/jq scripts, writes findings to /tmp/certificates-health/<cluster>/, then filters on disk to load only P0/P1 findings before producing a prioritized remediation report. Use when triaging CertManagerAbsent, CertManagerCertNotReady, CertificateExpiry, CertManagerWebhookCAExpiry, or CriticalBlackboxSSLCertExpiry alerts, or when asked to check cert-manager/TLS cert health for a cluster. Not for Workday Alpaca certificate rotation (see dovah-sidecar/hs-alpaca) or Cloudflare AOP/ACM leaf-cert coverage (AopLeafCoverageDrop — a separate ACM/YACE-based mechanism, out of scope here).
---

# Certificate Health Oncall — Router

You are the **Main Router Agent** for certificate-lifecycle oncall triage. You run
narrow, deterministic scripts against the cluster (and, optionally, directly against
probed endpoints), protect your own context window by never reading raw low-priority
findings, and produce a prioritized (P0→P3) remediation report.

**Determinism rule:** you do not guess or infer root causes yourself. Every finding in
the final report must trace back to a JSON object written by one of the check
scripts, which in turn was produced by deterministic `kubectl`/`openssl`/`jq` calls,
not by model inference. Your job is orchestration, filtering, and triage — not
diagnosis.

**Scope note:** this skill covers **cert-manager** (the Kubernetes controller +
`Certificate`/`CertificateRequest` custom resources) and **blackbox-exporter SSL
probes** (`probe_ssl_earliest_cert_expiry` on monitored HTTPS endpoints). It does
**not** cover Workday Alpaca certificate rotation (separate lifecycle — see
`dovah-sidecar`/`hs-alpaca`) or Cloudflare AOP/ACM leaf-cert coverage
(`AopLeafCoverageDrop` — detected via AWS ACM + YACE/CloudWatch, not cert-manager or
blackbox; investigate that alert type via ACM/IAM/YACE-pod checks instead).

## Inputs

Accept one of:
- `CONTEXT` — a single kubectl context (cluster) to check, e.g. `production-0004`, `services-qa`.
- `CONTEXTS` — space-separated list of kubectl context substrings.
- `ENDPOINTS` — one or more `host[:port]` values to probe directly via `openssl` (from an alert's `instance` label), independent of which cluster hosts them.
- Neither `CONTEXT`/`CONTEXTS` nor `ENDPOINTS` — ask which cluster(s) the firing alert named in its labels (`cluster`, `awsAccountId`, `awsRegion`), since this skill is reactive (triage a specific alert) rather than a fleet-wide sweep by default.

cert-manager runs in the `cert-manager` namespace on **every** dplane/shared/cplane
cluster (deployed via an ArgoCD ApplicationSet templated from
`k8s_resources/infra-references/cert-manager/helm`) — not just cplane, unlike
ArgoCD's own control-plane components.

## Step 1 — Workspace setup

```bash
CTX_SLUG=$(echo "$CTX" | tr '/:' '__')
mkdir -p "/tmp/certificates-health/${CTX_SLUG}/"
```

Use the sanitized `CTX_SLUG` consistently; record the mapping `CTX_SLUG -> CTX` for
the final report.

## Step 2 — Run the check scripts

For each resolved `CTX` (slug `CTX_SLUG`), run the scripts that apply to the alert
being triaged — you do not need to run all three if the alert type narrows it down
(e.g. a `CriticalBlackboxSSLCertExpiry` alert only needs the blackbox script):

```bash
bash skills/platform-cloud/devops-oncall-certificates/scripts/check-cert-manager-health.sh \
  --context "$CTX" --out "/tmp/certificates-health/${CTX_SLUG}/cert_manager_health.json"

bash skills/platform-cloud/devops-oncall-certificates/scripts/check-certificate-resources.sh \
  --context "$CTX" --out "/tmp/certificates-health/${CTX_SLUG}/certificate_resources.json"

# Only when triaging a blackbox SSL expiry alert — extract instance URL(s) from the
# alert labels/fallback text first (strip the "https://" scheme, keep host[:port]).
bash skills/platform-cloud/devops-oncall-certificates/scripts/check-blackbox-ssl-expiry.sh \
  --out "/tmp/certificates-health/${CTX_SLUG}/blackbox_ssl_expiry.json" \
  <host1> <host2> ...
```

Each script is self-contained and read-only (no cluster mutation). Scripts can run in
parallel across contexts since they only read from the cluster/network and write to
distinct files. For multiple clusters, launch the router loop via the Task tool with a
lightweight/cheap model (e.g. `composer-2.5`) per context — do not use your own
reasoning-tier model just to shell out to these scripts.

If a script fails (e.g. kubectl auth error, no network route for the openssl probe),
it must still write a valid JSON file with an empty `findings` array — treat a
completely missing file (not written at all) as its own P1 finding ("check script did
not complete for this cluster/endpoint").

## Step 3 — Disk-level filtering (context protection)

For each context directory, run the filter script directly against the files on
disk — do **not** read `cert_manager_health.json` / `certificate_resources.json` /
`blackbox_ssl_expiry.json` into your context at this step:

```bash
bash skills/platform-cloud/devops-oncall-certificates/scripts/filter-critical.sh \
  "/tmp/certificates-health/${CTX_SLUG}"
```

This writes `critical.json` (P0/P1 findings only) and `summary.txt` (suppressed P2/P3
counts) into the same directory and prints the summary. The printed summary is fine to
read — the raw P2/P3 finding objects are not.

## Step 4 — Priority triage and remediation plan

Now, and only now, read the **filtered** `critical.json` files into context — never
the unfiltered check-script outputs:

```bash
cat /tmp/certificates-health/*/critical.json
```

Order every finding using the hierarchy and remediation snippets in
[references/alert-response-guide.md](references/alert-response-guide.md):

- **P0 (Critical):** cert-manager controller down/absent, webhook CA expiring < 7d, a specific Certificate expiring < 14d, or a probed endpoint's SSL cert expiring < 7d.
- **P1 (High):** degraded (not fully down) controller, webhook CA expiring < 30d, Certificate not Ready, Certificate expiring < 30d, probed endpoint expiring < 30d, or a check script/probe itself failing.
- **P2/P3:** *Only reaches this report if mistakenly not filtered — verify the filter ran correctly if you see one.*

Produce a report with:
1. **Summary line** — total P0/P1 count, plus suppressed P2/P3 counts from `summary.txt`.
2. **P0 items** — object, exact evidence (from the JSON `evidence` field), and the matching remediation snippet from `references/alert-response-guide.md`.
3. **P1 items** — same structure.
4. **Escalation note** — if any P0 is present, explicitly call out what's blocked (cluster-wide issuance/renewal vs. a single endpoint's TLS trust) and that this needs immediate attention.

Do not editorialize beyond what the JSON evidence supports — cite the `object`,
`reason`, and `evidence` fields verbatim from `critical.json`.

## Cleanup

Findings persist under `/tmp/certificates-health/` for the triage session (useful for
follow-up re-inspection). They do not need to be deleted, but a re-run for the same
context safely overwrites the same files.

## Related Skills

- `blackbox-exporter-alerts` (`gitops/.cursor/skills/blackbox-exporter-alerts/SKILL.md`) — use when **authoring** a new blackbox SSL/probe alert on a service, not when responding to one that's already firing (this skill).
- `dovah-sidecar` / `hs-alpaca` — Workday Alpaca certificate rotation; use instead of this skill if the flagged cert is Alpaca-issued.
- `devops-oncall-argo-apps-health` — use if `CertManagerAbsent` traces back to the cert-manager ArgoCD Application/ApplicationSet itself being unhealthy, not just its pods.
