---
name: dovah-sidecar
scope: platform-cloud
description: Guide through Dovah Sidecar configuration, Docker image pull, Artifactory login (encrypted password), Alpaca authentication, authorized services allowlist, certificate lifecycle management, certificate expiry metrics (service_cert_expiry_millis), feature toggles, JVM heap tuning, and AWS Secrets Manager ARN setup for HiredScore/WD Reverse Proxy. Covers Alpaca Publisher two-layer rotation architecture (ARN stays fixed, only secret value changes), weekly renewal schedule, sidecar re-fetch interval, and how to verify rotation. Use when the user mentions Dovah, Dovah Sidecar, Alpaca, Alpaca Publisher, sidecar configuration, authorized.services, keystore, truststore, service_cert_expiry_millis, Workday Artifactory Docker login, certificate rotation, ARN change, publisher rotation, wd.max.heap, or integrating services with Workday authentication.
---

# Dovah Sidecar

**Dovah Sidecar** is a Workday service that runs alongside your application as a sidecar container. It acts as a bridge between your application and Workday infrastructure services such as **Alpaca** (certificate authority), **Kraken** (key management), **Zonda** (event streaming), **Solas** (logging), and more.

HiredScore uses the sidecar purely as an **authentication/identity bridge** — creating and validating Alpaca JWT tokens for HiredScore ↔ Workday service-to-service communication.

**Canonical docs**: [Dovah Sidecar](https://dovah.workday.build/) · [Working With Dovah Sidecar](https://confluence.workday.com/pages/viewpage.action?pageId=1898492039) · [Certificate Expiration Metrics](https://confluence.workday.com/display/SPD/Exposing+Leaf+Certificate+Expiration+Metrics)

---

## Reference Files

| Topic | File |
|-------|------|
| Publisher & rotation mechanics, ARN immutability, verification, incidents | [references/publisher-rotation.md](references/publisher-rotation.md) |
| All feature toggles (enabled + disabled) with rationale | [references/feature-toggles.md](references/feature-toggles.md) |
| Alpaca Publisher config, ARN patterns, JWT API (create/validate/use) | [references/alpaca-configuration.md](references/alpaca-configuration.md) |
| `service_cert_expiry_millis` metric, alert thresholds, Pharos integration | [references/certificate-expiry-metrics.md](references/certificate-expiry-metrics.md) |

---

## Docker Image & Login

Images are hosted in Workday Artifactory:

| Registry | Use Case |
|----------|----------|
| `docker-dev-artifactory.workday.com/dovah/dovah-sidecar/master:<version>` | Development / QA |
| `docker-release-artifactory.workday.com/dovah/dovah-sidecar/master:<version>` | Release / Production |
| `docker-images-release.wdpipeline.com/dovah/dovah-sidecar/master:<version>` | Helm / K8s deployments |

**Login requires an encrypted password** — not your AD password. Get it from [Artifactory Edit Profile](https://artifactory.workday.com): log in → username → Edit Profile → Unlock → Copy encrypted password.

```bash
docker login docker-release-artifactory.workday.com
# Username: <your-wd-username>
# Password: <encrypted password from Artifactory UI>
```

> The encrypted password changes when you change your Workday/AD password.

---

## Enabled Features (HiredScore Default)

| Feature | Property | Set to |
|---------|----------|--------|
| Alpaca JWT create/validate | `dovah.sidecar.feature.enabled.alpaca` | `true` |
| Certificate lifecycle management | `dovah.sidecar.feature.enabled.alpaca.publisher` | `true` |
| Certificate expiry metrics | `dovah.micrometer.alpaca-service-expiry-metrics.enabled` | `true` |

Everything else is `false`. Full rationale: [references/feature-toggles.md](references/feature-toggles.md).

---

## Quick Configuration Reference

```properties
# Inbound allowlist
dovah.sidecar.alpaca.authorized.services=HIREDSCORE,OTS

# Publisher — how often the sidecar re-reads secrets from AWS Secrets Manager
dovah.sidecar.alpaca.publisher.rotation.duration=4h
dovah.sidecar.alpaca.publisher.in-memory-keystore.include-full-chain=true
dovah.sidecar.alpaca.publisher.region=us-west-2

# ARNs (fixed paths — only values change on renewal, not the ARNs themselves)
dovah.sidecar.alpaca.publisher.service.secret.key=arn:aws:secretsmanager:us-west-2:<account>:secret:<env>/<tenant>/<service>/alpaca/keystore-<suffix>
dovah.sidecar.alpaca.publisher.root.certs.secret.key=arn:aws:secretsmanager:us-west-2:<account>:secret:<env>/<tenant>/<service>/alpaca/truststore-<suffix>

# JVM heap
wd.min.heap=768m
wd.max.heap=768m
```

Full property details and dev example ARNs: [references/alpaca-configuration.md](references/alpaca-configuration.md).

---

## Architecture

```
                Inbound Request (with Alpaca JWT)
                          │
                          ▼
                ┌─────────────────────┐
                │   Dovah Sidecar     │
                │                     │
                │  1. Validate JWT    │◄── truststore (root CAs from Secrets Manager)
                │  2. Check subject   │◄── authorized.services allowlist
                │     is in allowlist │
                │  3. Create JWT      │◄── keystore (private key from Secrets Manager)
                │     for outbound    │
                └─────────┬───────────┘
                          │
                          ▼
                ┌─────────────────────┐
                │   Your Application  │
                │  (WD Reverse Proxy) │
                └─────────────────────┘
```

For the publisher rotation flow (how ARNs and secret values relate), see [references/publisher-rotation.md](references/publisher-rotation.md).
