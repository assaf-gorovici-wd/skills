# Dovah Sidecar Feature Toggles

Set these properties in your sidecar `service.properties` configuration file.

> **Design intent for HiredScore**: The sidecar is used purely as an **authentication/identity bridge** — creating and validating Alpaca JWT tokens for HiredScore ↔ Workday service-to-service communication. All other platform features are disabled.

---

## Enabled Features (HiredScore / WD Reverse Proxy)

| Property | Value | Description |
|----------|-------|-------------|
| `dovah.sidecar.feature.enabled.alpaca` | `true` | **Alpaca Identity** — Enables Alpaca JWT token creation and validation. Core feature for service-to-service authentication. |
| `dovah.sidecar.feature.enabled.alpaca.publisher` | `true` | **Alpaca Certificate Publisher** — Enables automatic fetching and rotation of Alpaca certificates from AWS Secrets Manager. Required for services that present their own identity. |
| `dovah.micrometer.alpaca-service-expiry-metrics.enabled` | `true` | **Certificate Expiry Metrics** — Exposes the `service_cert_expiry_millis` Prometheus gauge on the sidecar's `/metrics` endpoint for Pharos/PagerDuty alerting. |

---

## Disabled Features (and Why)

| Property | Value | Description |
|----------|-------|-------------|
| `dovah.sidecar.feature.enabled.circuitbreaker` | `false` | **Circuit Breaker** — Prevents cascading failures by short-circuiting unhealthy downstream calls. Disabled because the reverse proxy handles its own resilience. |
| `dovah.sidecar.feature.enabled.configmonitor` | `false` | **Configuration Monitor** — Hot-reloads configuration without restarting. Disabled for a simpler, static configuration model. |
| `dovah.sidecar.feature.enabled.encryption` | `false` | **Encryption Service** — Data encryption/decryption via Workday's key management infrastructure. Not needed for proxy operations. |
| `dovah.sidecar.feature.enabled.kraken` | `false` | **Kraken Key Management** — Cryptographic key operations (generation, wrapping, unwrapping). Not required for proxy operations. |
| `dovah.sidecar.feature.enabled.sek` | `false` | **SEK (Security Event Keys)** — Secure audit logging and security event tracking. Not needed for proxy operations. |
| `dovah.sidecar.feature.enabled.servicediscovery` | `false` | **Service Discovery** — Resolves service endpoints dynamically from Workday's service registry. Disabled because the proxy uses its own routing/discovery. |
| `dovah.sidecar.feature.enabled.servicepublication` | `false` | **Service Publication** — Publishes this service's endpoints to the Workday service registry. The reverse proxy is not published via Workday's internal registry. |
| `dovah.sidecar.feature.enabled.sharedsession` | `false` | **Shared Session** — Maintains user session state across multiple Workday services. Not applicable to the proxy. |
| `dovah.sidecar.feature.enabled.solas` | `false` | **Solas Logging** — Sends structured logs to Workday's Solas centralized logging platform. Disabled; the proxy uses its own logging (ELK, CloudWatch). |
| `dovah.sidecar.feature.enabled.stats` | `false` | **Statistics/Metrics** — Sidecar's internal metrics collection. Disabled in favor of the proxy's own Prometheus-based observability. |
| `dovah.sidecar.feature.enabled.tenantstatus` | `false` | **Tenant Status** — Provides APIs to check the operational status of a Workday tenant. Not required for proxy operations. |
| `dovah.sidecar.feature.enabled.zonda` | `false` | **Zonda Event Streaming** — Publishes/consumes Kafka-based events via Workday's Zonda platform. Not needed for proxy request routing. |
