# Pharos Metrics — Venice linkage destinations

After you create a **Venice ingress** and **VPC endpoint** (see [SKILL.md](../SKILL.md)), create a **Venice linkage** from your ingress to the **Pharos service** listed below for the API you need. Use the **Ingress Service Name** as the linkage **destination** (same pattern as the **`venice-linkage`** skill: destination is the service `name`, not the SNI).

**Important:** **Ingestion** (`api-ingestion…` / `metrics-ingestion…`) and **Metrics APIs** (`metrics.dev…` / `metrics.produs…` — **query**, ruler, alertmanager paths) are **different rows** in the tables below. If you only link **Ingestion**, remote write can work while **PromQL query `curl`** to the **metrics** hostname still fails until you add **ingress + linkage for Metrics APIs** (and matching Route 53 `A` records for that hostname).

Verify service details with the Venice API (`$VENICE_BEARER_TOKEN` / `$VENICE_TOKEN`) and the SNI in the `curl` examples.

---

## Dev Venice account (ENG / `dev.api.venice.inday.io`)

| Pharos service | Ingress service name (destination) | Public DNS / URL |
|----------------|-----------------------------------|------------------|
| Ingestion | `pharos-dev-metrics-7b976c55553b42d88f8057b88ac435f1` | `https://api-ingestion.dev.wdpharos.io/api/v1/push` |
| Metrics APIs | `pharos-dev-metrics-apis-469d4f50b83648b380e61ae3795e1264` | `https://metrics.dev.wdpharos.io` |
| Metrics APIs Forwarder* | `metrics-prod-forwarder-b524412bf929481e9149853272fb3803` | `https://metrics-prod-forwarder.dev.wdpharos.io` |

\*Forwarder can reach Pharos Auth API and CUST Metrics APIs in some flows; see Pharos docs on “Accessing Pharos Metrics Cust APIs” from PDX-ENG / Tier 3.

**Lookup examples (Dev mesh):**

```bash
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=api-ingestion.dev.wdpharos.io" | jq

curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=metrics.dev.wdpharos.io" | jq
```

---

## CUST Venice account (`cust.api.venice.inday.io`)

| Pharos service | Ingress service name (destination) | Public DNS / URL |
|----------------|-----------------------------------|------------------|
| Ingestion | `pharos-prod-metrics-92755c7029284409ad7945cde7ee8676` | `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push` |
| Metrics APIs | `pharos-prod-metrics-apis-4761efa0acea47a09c9b43116b56be51` | `https://metrics.produs.us.wdpharos.io` |
| Auth API | `authgateway-prod-service-2cecb11b048641a2b654e3b7654aa31c` | `https://prod-us.auth.wdpharos.io` |

**Lookup examples (Cust mesh):**

```bash
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/services?sni=metrics-ingestion.produs.us.wdpharos.io" | jq

curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/services?sni=metrics.produs.us.wdpharos.io" | jq

curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://cust.api.venice.inday.io/v1/services?sni=prod-us.auth.wdpharos.io" | jq
```

---

## FedRAMP staging (`https://fedramp-staging.api.venice.inday.io/v1`)

| Pharos service | Ingress service name (destination) | Public DNS / URL |
|----------------|-----------------------------------|------------------|
| Ingestion | `pharos-prod-metrics-19eb27e29380455c816d657aee0f0446` | `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push` |
| Metrics APIs | `pharos-prod-metrics-apis-54101ba4035c41998a97ec8cc0cf3933` | `https://metrics.produs.us.wdpharos.io` |
| Auth APIs | `authgateway-prod-service-ce4fe8dd45ca4771a394c1d49b1c89eb` | `https://prod-us.auth.wdpharos.io` |

```bash
export VENICE_API=https://fedramp-staging.api.venice.inday.io/v1
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "$VENICE_API/services?sni=metrics-ingestion.produs.us.wdpharos.io" | jq
```

---

## FedRAMP (`https://fedramp.api.venice.inday.io/v1`)

| Pharos service | Ingress service name (destination) | Public DNS / URL |
|----------------|-----------------------------------|------------------|
| Ingestion | `pharos-prod-metrics-4546d703d1d04df8975cf32cc3fa133f` | `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push` |
| Metrics APIs | `pharos-prod-metrics-apis-110d82c12c684ba0a5fa063486f2fcb6` | `https://metrics.produs.us.wdpharos.io` |
| Auth APIs | `authgateway-prod-service-9598fa1df36b422fbde608c9f1c2599f` | `https://prod-us.auth.wdpharos.io` |

```bash
export VENICE_API=https://fedramp.api.venice.inday.io/v1
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "$VENICE_API/services?sni=metrics.produs.us.wdpharos.io" | jq
```

> **Note:** Ingress service name UUIDs are environment-specific; re-resolve with the Venice API if linkages fail after a Pharos-side change.
