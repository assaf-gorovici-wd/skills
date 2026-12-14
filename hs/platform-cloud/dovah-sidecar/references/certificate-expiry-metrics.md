# Certificate Expiry Metrics

> **Source**: [Exposing Leaf Certificate Expiration Metrics (SPD)](https://confluence.workday.com/display/SPD/Exposing+Leaf+Certificate+Expiration+Metrics), [Dovah Sidecar Metrics to Pharos — Executive Summary](https://confluence.workday.com/pages/viewpage.action?pageId=4354757900)

---

## Enable

```properties
dovah.micrometer.alpaca-service-expiry-metrics.enabled=true
```

When enabled alongside `dovah.sidecar.feature.enabled.alpaca.publisher=true`, the sidecar exposes a Prometheus gauge on its `/metrics` endpoint (port `50010`).

---

## Exposed Metric

```
# HELP service_cert_expiry_millis Milliseconds until the leaf certificate expires (negative if expired)
# TYPE service_cert_expiry_millis gauge
service_cert_expiry_millis{cert_serial_number="12312312",cert_subject="wd.com"} 1209600000
```

| Metric | Type | Description |
|--------|------|-------------|
| `service_cert_expiry_millis` | Gauge | Milliseconds until the leaf certificate expires. **Negative if already expired.** |

| Label | Description | Example |
|-------|-------------|---------|
| `cert_serial_number` | Serial number of the current leaf certificate | `12312312` |
| `cert_subject` | Certificate subject DN | `wd.com` |

### Reference Values

| Milliseconds | Human readable |
|-------------|----------------|
| `1296000000` | 15 days (freshly issued leaf cert) |
| `1209600000` | 14 days |
| `604800000` | 7 days |
| `0` | Expiring now |
| `< 0` | Already expired |

---

## Alerting Guidance

This metric is scraped by Pharos/VMAgent and used to fire PagerDuty alerts before certs expire.

**Recommended alert thresholds:**

| Severity | Threshold | Rationale |
|----------|-----------|-----------|
| Warning | `< 7 days` | Alpaca Publisher missed at least one weekly renewal run |
| Critical | `< 3 days` | Imminent outage; engage SPPR immediately |
| Emergency | `< 0` | Certificate expired; JWT creation is already failing |

**Example PromQL alert:**

```promql
service_cert_expiry_millis < 604800000
```

---

## Rotation Signal

After a successful rotation by Alpaca Publisher and re-fetch by the sidecar, the `cert_serial_number` label **changes**. This is the most reliable signal that end-to-end rotation is working:

```
# Before rotation
service_cert_expiry_millis{cert_serial_number="aaa111",...} 432000000   # 5 days

# After rotation (new serial, back to ~14 days)
service_cert_expiry_millis{cert_serial_number="bbb222",...} 1209600000
```

For full rotation mechanics and verification steps, see [publisher-rotation.md](publisher-rotation.md).

---

## Architecture: How Metrics Reach Pharos

```
┌─────────────────────────────────────────────┐
│  Pod                                        │
│  ┌────────────┐   ┌────────────────────┐   │
│  │ App :8080  │   │ Dovah Sidecar      │   │
│  │ /metrics   │   │ :50010 /metrics    │   │
│  └────────────┘   └─────────┬──────────┘   │
│                              │               │
│  ┌───────────────────────────▼───────────┐  │
│  │  VMAgent (Prometheus scraper)         │  │
│  │  scrapes both /metrics endpoints      │  │
│  └───────────────────────────┬───────────┘  │
└──────────────────────────────│──────────────┘
                               │ remote_write
                               ▼
                    Pharos Metrics (Mimir)
                               │
                    PagerDuty alerts via Alertmanager
```

See [Dovah Sidecar Metrics to Pharos Executive Summary](https://confluence.workday.com/pages/viewpage.action?pageId=4354757900) for the full onboarding guide.
