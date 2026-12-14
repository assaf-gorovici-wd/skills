# Certificate Alerts — Response Guide

Authoritative priority ladder and remediation playbook for `devops-oncall-certificates`.
Synthesized from the mined PromQL/labels in the alert JSONs (see skill README for
source paths) and the in-repo rule definitions in
[`k8s_resources/infra-references/cert-manager/helm/values.yaml`](https://github.com/hiredscore/k8s_resources/blob/master/infra-references/cert-manager/helm/values.yaml).

Every finding written by the check scripts carries a `priority` field
(`P0`–`P3`). Use this table (highest to lowest) to order the final report.

| Priority | Alert / condition | Source script | Blocks | Typical cause |
|---|---|---|---|---|
| **P0** | `CertManagerAbsent` (controller gone) | `check-cert-manager-health.sh` | New cert issuance + all renewals cluster-wide | Controller pod `CrashLoopBackOff`/not `Running`, namespace deleted, deployment scaled to 0 |
| **P0** | `CertManagerWebhookCAExpiryCritical` | `check-cert-manager-health.sh` | Certificate/Issuer/ClusterIssuer create/update (webhook admission fails once CA expires) | Webhook self-signed CA secret age > 359 days, no auto-rotation |
| **P0** | `CertificateExpiry` (individual cert) | `check-certificate-resources.sh` | TLS for that specific service/ingress | `notAfter` < 14 days and renewal not keeping up (Issuer/ACME failure, DNS-01 broken, rate limits) |
| **P0** | `CriticalBlackboxSSLCertExpiry` | `check-blackbox-ssl-expiry.sh` | External/internal HTTPS clients trust that specific endpoint | Probed endpoint's serving cert `notAfter` < 7 days (`probe_ssl_earliest_cert_expiry - time() < 86400*7`) |
| **P1** | `CertManagerAbsent` (degraded, not fully absent) | `check-cert-manager-health.sh` | Same as P0 but pod is Ready=false / restarting, not yet fully down | Pod flapping, resource pressure, recent Karpenter consolidation eviction (see note below) |
| **P1** | `CertManagerWebhookCAExpiryWarning` | `check-cert-manager-health.sh` | Advance warning before P0 | CA secret age > 335 days |
| **P1** | `CertManagerCertNotReady` | `check-certificate-resources.sh` | That Certificate not yet serving from the new cert (old one may still be valid) | `Ready` condition != `True` for 10m+; issuance/renewal in progress or stuck |
| **P1** | `CertificateExpiryWarning` | `check-certificate-resources.sh` | Advance warning before P0 | `notAfter` < 30 days |
| **P1** | `BlackboxSslCertExpiring30d` | `check-blackbox-ssl-expiry.sh` | Advance warning before P0 | Endpoint cert `notAfter` < 30 days, >= 7 days |
| **P1** | `BlackboxProbeFailed` / `CertificateRequestFailed` | `check-blackbox-ssl-expiry.sh` / `check-certificate-resources.sh` | Can't determine expiry at all | TLS handshake failed, DNS failure, or CertificateRequest stuck in a non-`Pending` failure state |

`AopLeafCoverageDrop` (Cloudflare AOP / ACM mTLS origin-pull leaf certs, scraped via
YACE as `aws_certificatemanager_info{tag_purpose="cloudwatch-days-to-expiry-metric-only"}`)
is a related but **separate detection mechanism** (AWS ACM + CloudWatch/YACE, not
Kubernetes cert-manager or blackbox-exporter) and is **out of scope** for this skill's
scripts — see the skill's `SKILL.md` header note for why, and escalate that alert type
via ACM/IAM/YACE-pod investigation instead of the scripts here.

## Remediation snippets

### P0/P1 — CertManagerAbsent (controller missing from Prometheus SD)

The alert PromQL is a 40-minute uptime-fraction check, not a simple `absent()`:

```promql
avg_over_time((sum(up{job="cert-manager"}) or vector(0))[40m:1m]) < 0.15
```

This was deliberately tuned (see in-repo comment, HSDEV-47048) to ride out brief
Karpenter consolidation evictions of the single-replica controller — it only fires
when the controller has been down for roughly 34+ of the last 40 minutes. **If this
alert is firing, treat it as a real outage, not noise** — the threshold already
absorbs normal flapping.

1. Identify the cluster from alert labels (`cluster`, `awsAccountId`, `awsRegion`) and switch context: `kubectl config use-context <cluster>`.
2. Run `scripts/check-cert-manager-health.sh --context <ctx> --out /tmp/certificates-health/<ctx>/cert_manager_health.json`.
3. If pods are missing entirely: check whether the `cert-manager` ArgoCD Application (`cert-manager-<cluster-project>` in the `argocd` namespace on the matching **cplane** cluster) is `Synced`/`Healthy` — cert-manager is deployed via an ApplicationSet templated from `infra-references/cert-manager/helm` in `k8s_resources`, one child Application per dplane/shared/cplane cluster.
4. If `CrashLoopBackOff`: `kubectl -n cert-manager logs <pod> --previous --tail=200` for the panic/fatal line.
5. If resource-pressure related (OOM, CPU throttle from Karpenter consolidation): check `resources.limits` in `helm/values.yaml` (`cpu: 50m / memory: 512Mi` for the controller) against actual usage (`kubectl top pod -n cert-manager`).
6. Confirm recovery: `up{job="cert-manager"}` back to 1 and the 40m uptime-fraction rule above clears `< 0.15`.

### P0 — CertManagerWebhookCAExpiryCritical / P1 Warning

Root cause is well-documented in-repo — see
[`k8s_resources/infra-references/cert-manager/RCA-CertManagerWebhookCAExpiry.md`](https://github.com/hiredscore/k8s_resources/blob/master/infra-references/cert-manager/RCA-CertManagerWebhookCAExpiry.md)
for the full RCA. Summary:

1. The webhook's self-signed CA (`cert-manager-webhook-ca` secret in `cert-manager` ns) has ~1 year validity and no automatic rotation in the default Jetstack chart config used here.
2. Alert uses **Secret creation time** as a proxy for CA age: `time() - kube_secret_created{secret="cert-manager-webhook-ca", namespace="cert-manager"} > 359*24*3600` (critical) / `> 335*24*3600` (warning).
3. **Auto-remediation already exists**: this alert also triggers the `cert-manager-ca-rotator` Argo Workflow (`ops-workflows` repo, `wf-cert-manager-ca-rotator` namespace) via `vmalertmanagerconfig-cert-manager-ca-rotator.yaml` with a 24h `repeat_interval`. If that workflow runs successfully, the secret is regenerated and the alert stops on the next scrape (~1m) — **check the workflow run status before manually intervening**.
4. Verify ground truth: `kubectl -n cert-manager get secret cert-manager-webhook-ca -o jsonpath='{.data.ca\.crt}' | base64 -d | openssl x509 -noout -dates`.
5. If the rotator workflow did not run or failed, manually rotate: delete the secret (`kubectl -n cert-manager delete secret cert-manager-webhook-ca`) and restart the webhook deployment so it regenerates a fresh CA — this is disruptive to the webhook for a few seconds, prefer letting the automated workflow handle it first.

### P0/P1 — CertificateExpiry / CertificateExpiryWarning / CertManagerCertNotReady (individual Certificate)

These are per-`Certificate` resource issues, distinct from the controller being down —
the controller is healthy but this specific cert isn't renewing.

```promql
# CertificateExpiry / Warning
avg by(issuer_name, exported_namespace) (certmanager_certificate_expiration_timestamp_seconds{} - time()) < 14 * 24 * 60 * 60   # critical
avg by(issuer_name, exported_namespace) (certmanager_certificate_expiration_timestamp_seconds{} - time()) < 30 * 24 * 60 * 60   # warning
# CertManagerCertNotReady
max by (name, exported_namespace, namespace, condition) (certmanager_certificate_ready_status{condition!="True"} == 1)
```

1. Run `scripts/check-certificate-resources.sh --context <ctx> --out /tmp/certificates-health/<ctx>/certificate_resources.json` to enumerate every non-`Ready`/near-expiry `Certificate` cluster-wide.
2. `kubectl -n <ns> describe certificate <name>` — the `Events` section usually shows the exact issuance failure (Issuer not found, ACME challenge failure, rate limited, DNS-01 record propagation).
3. Check the backing `CertificateRequest` and `Order`/`Challenge` (if ACME): `kubectl -n <ns> get certificaterequest,order,challenge -l cert-manager.io/certificate-name=<name>`.
4. If the `Issuer`/`ClusterIssuer` itself is broken (e.g. ACME account key issue, IAM role for DNS-01), that's the actual root cause — fix the issuer, then delete the stuck `CertificateRequest` to force a retry.
5. If a cert is "not ready" but an old cert is still serving (check `kubectl -n <ns> get secret <cert-secret> -o jsonpath='{.data.tls\.crt}' | base64 -d | openssl x509 -noout -dates`), impact is lower — this is the "renewal in progress" case, not an outage.

### P0/P1 — CriticalBlackboxSSLCertExpiry / BlackboxSslCertExpiring30d (probed endpoint)

```promql
# from the alert's Grafana "Query"/"Dashboard" action button:
probe_ssl_earliest_cert_expiry > 0
and
probe_ssl_earliest_cert_expiry - time() < 86400 * 7
```

This is the **blackbox-exporter** probe metric on the `instance` URL (e.g.
`https://account-settings-0002.dev.omcomcom.com/ping`), job
`static-probe-internal-dns-urls` (or `-public-branded-dns-urls` / `-legacy-dns-urls`)
— a different signal from the cert-manager `Certificate` resource, even though the
underlying cert is usually the same K8s TLS secret behind an ingress/ALB. See the
`blackbox-exporter-alerts` skill (`gitops/.cursor/skills/blackbox-exporter-alerts/SKILL.md`)
for how these probes and the bundled `hsvmrule` `blackbox` alert group are configured
end-to-end (this skill is about **responding** to an already-firing alert, that one is
about **authoring** new probe-based alerts).

1. Extract the exact `instance` URL(s) from the alert `fallback`/labels (multiple URLs can be bundled in one Slack message under `[FIRING:N]`).
2. Run `scripts/check-blackbox-ssl-expiry.sh --out /tmp/certificates-health/blackbox/findings.json <host1> <host2> ...` to independently verify the expiry via `openssl s_client`, bypassing Prometheus/Grafana entirely.
3. Trace the URL to its backing ingress/service to find the TLS secret: `kubectl get ingress -A -o json | jq '.items[] | select(.spec.rules[]?.host=="<host>") | {ns: .metadata.namespace, name: .metadata.name, tls: .spec.tls}'`.
4. If the secret is managed by cert-manager (`cert-manager.io/certificate-name` annotation on the Secret, or check for a matching `Certificate` object in that namespace), follow the **CertificateExpiry** remediation above — this is almost always the same underlying renewal failure surfacing through two alert paths.
5. If the secret is **not** cert-manager managed (manually uploaded cert, external CA, or an Alpaca-issued cert), do not use cert-manager remediation — for Workday Alpaca-issued certs specifically, see the `dovah-sidecar`/`hs-alpaca` skills instead; this skill's scope is general cluster cert-manager + blackbox monitoring, not Alpaca's narrower rotation lifecycle.
6. Silence noisy duplicates only via the alert's own "Silence" action URL (`vmalertmanager-<cell>.<env>.omcomcom.com/#/silences/new?filter=...`) — never suppress by disabling the probe.

## Cross-references

- `blackbox-exporter-alerts` (`gitops/.cursor/skills/blackbox-exporter-alerts/SKILL.md`) — authoring new blackbox probe alerts (bundled `hsvmrule` `blackbox` group), probe metric reference, `instance`/`job` label semantics.
- `dovah-sidecar` / `hs-alpaca` skills — Workday Alpaca certificate issuance/rotation (a narrower, separate cert lifecycle from general cert-manager; only relevant if the flagged endpoint's cert is Alpaca-issued).
- `devops-oncall-argo-apps-health` — if `CertManagerAbsent` traces back to the cert-manager ArgoCD Application itself being unhealthy (not just its pods), use that skill to triage the Application/ApplicationSet/controller layer.
