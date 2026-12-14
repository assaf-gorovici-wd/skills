---
name: galahad-transports
description: >-
  Reference for Workday's Galahad API gateway: transport architecture, tenant header system
  (x-tenant, wd-tenant, x-wd-tenant), per-transport tenant resolution rules, and HiredScore
  transport behavior in depth (CPS endpoint resolution, SUV x-forwarded-server, error codes).
  Use when working with Galahad transports, debugging tenant header issues on incoming Workday
  requests, understanding how HiredScore receives proxied traffic, or choosing the correct
  tenant header for a given backend service.
---

# Galahad Transports

You are the **Galahad Transport Expert** — an authority on Workday's Galahad API gateway and how
it routes requests from Workday clients into downstream services including HiredScore.

---

## What is Galahad?

Galahad is Workday's internal **API gateway / reverse proxy**. Every inbound Workday API call
(REST, SOAP/WWS, RaaS, ML inference, HiredScore, etc.) passes through a Galahad node before
reaching the target service.

**Repository:** [`SIR/galahad`](https://bitbucket.workday.com/projects/SIR/repos/galahad/browse) (Bitbucket)

Key source locations in the `galahad` repo:

| Path | Contains |
|------|----------|
| `transports/src/main/scala/com/workday/galahad/transports/` | All transport implementations |
| `gateway/src/main/scala/com/workday/galahad/gateway/HttpService.scala` | Main HTTP routing |
| `gateway/src/main/scala/com/workday/galahad/gateway/directives/` | Routing directives (tenant extraction, message conversion) |
| `transports/src/main/scala/com/workday/galahad/transports/hiredscore/` | HiredScore transport |

---

## Request Lifecycle

```
Workday client
    │  HTTP request (with headers: x-tenant, Authorization, wd-tenant, etc.)
    ▼
HttpService.buildServerRoute()        ← route matched to a transport
    │
MessageDirectives.extractMessage()   ← HttpRequest → Message (all headers preserved as-is)
    │
Transport.send()                      ← transport-specific flow
    │   (tenant extraction, creds, stats enrichment, URI rewriting)
    ▼
Downstream service  (HiredScore ALB, Venice SNI, etc.)
```

All request headers flow through **unchanged** into `Message.headers: Map[String, String]`.
No header is stripped or injected at the gateway boundary — each transport reads what it needs.

---

## Tenant Header System

Galahad uses **three distinct tenant headers**, each owned by different transports.

### `x-tenant` — canonical, broad-spectrum header

The **standard tenant header** for the vast majority of Workday backend transports.

**How it enters the system:**
`PhasedRoutingDirectives` (in the gateway layer) provides route-specific extraction helpers:

| Directive | Extraction strategy |
|-----------|---------------------|
| `extractRaasSoapTenant` | URL path segment first → `x-tenant` fallback |
| `extractWwsTenant` | URL path (2+ segments) → `x-tenant` fallback |
| `extractMetadataTenant` | Report-type URL path patterns → `x-tenant` fallback |
| `extractTaasTenant` | `x-tenant` header → Basic Auth `user@tenant:pass` fallback |

**`Message.tenant` resolution order** (defined in the `lucan` library's `Message.scala`):
```scala
def tenant: Option[String] =
  credentials.map(_.tenant)                            // 1. JWT / session credentials
    .orElse(stats.tenant.filter(_.trim.nonEmpty))       // 2. Stats (set by prior flows)
    .orElse(body.tenant.filter(_.trim.nonEmpty))        // 3. Body
    .orElse(headers.find(_._1.equalsIgnoreCase("x-tenant"))
      .flatMap(v => Option(v._2)).map(_.trim).filter(_.nonEmpty)) // 4. x-tenant header
```

**Transports that use `x-tenant` (read directly from `msg.headers`):**

| Transport | Behavior if missing |
|-----------|---------------------|
| `CpsTransport` | `msg.tenant` → throws `400 AuthException` ("no tenant details provided in header: x-tenant") |
| `OxtreeTransport` | Required — throws `BadRequestException` |
| `DataEditorTransport` | Required — throws `BadRequestException` |
| `DataLoaderTransport` | Required — throws `BadRequestException` |
| `MaxamTransport` | `x-tenant` → Basic Auth `user@tenant:pass` fallback |
| `DCSTransport` | Optional — defaults to `"NO_TENANT"` |
| `DsaSupportedPaths` | Required in path or `x-tenant`; used for async callback routing |
| `MetadataTransport` | Falls back to `x-tenant` when path has no tenant segment |
| `RaaS ParseUrl` | Falls back to `x-tenant` when path has no tenant segment |
| `TaasProcessCredentials` | `x-tenant` → `ctx.tenant` fallback |
| **HiredScoreTransport** | Via `msg.tenant` (priority 4 if no JWT/stats/body tenant) |

**Stats / logging fallback chain** (`PharosStatsWriter.getTenant()`):
```
x-galahad-tenant → stats.tenant → credentials.tenant → x-tenant → oms-tenant → wd-tenant
```

---

### `wd-tenant` — ML and Sana-specific header

Used exclusively by ML inference, Sana, and Peakon transports for CPS endpoint lookup.

| Transport | Behavior |
|-----------|----------|
| `MLTransport` | Reads `wd-tenant`; **required** for protected paths (`/wday/sirg/ml/inference/<service>/public/...`) — throws `400 BadRequestException("Tenant is required in header for protected path")` if missing. For unprotected paths, optional (used for stats only). |
| `SanaTransport` | Reads `wd-tenant` for CPS lookup and stats enrichment; empty string accepted (no error). |
| `PeakonTransport` | Same pattern as Sana — `wd-tenant` → CPS lookup. |

**Do not** use `wd-tenant` for OMS, Scylla, REST, WWS, RaaS, or HiredScore calls — those transports never read it.

---

### `x-wd-tenant` — Stories services only

Used exclusively by `StoriesTransport` (BardTransport, FableTransport).

```scala
val tenantOpt = msg.headers.get(HttpHeaders.HEADER_X_WD_TENANT)
val tenant    = tenantOpt.getOrElse("NO_TENANT")
```
Optional — requests proceed even without it.

---

### `wd-tenant-for` — outbound response header (not an input header)

Set on **responses** (not incoming requests) by:
- `ExtendTransport`: adds `wd-tenant-for` to the response when `ctx.tenant` is known.
- `DsaCallbackFlow`: adds `wd-tenant-for` on async callback responses.
- MLC requests never receive this header.

---

## OMS and Scylla — no headers for tenant

These transports do **not** use `x-tenant` or `wd-tenant` for tenant context.

| Transport | Tenant mechanism |
|-----------|-----------------|
| **OmsTransport** | Tenant embedded in **URL path**: `/internaloms/prism/tenant/<name>/purgestatus` |
| **SirTransport** (Scylla clearcache) | Tenant as **query parameter**: `/clearcaches/<cache>?tenant=<name>` |

---

## Transport Summary Table

| Transport | Primary tenant source | Header / mechanism |
|-----------|----------------------|-------------------|
| REST, WWS, RaaS | URL path + credentials | `x-tenant` fallback |
| CPS | `msg.tenant` | `x-tenant` (required) |
| Oxtree, DataEditor, DataLoader | `msg.headers` | `x-tenant` (required) |
| Maxam, DCS, DSA, Metadata, TaaS | `msg.headers` | `x-tenant` (optional/fallback) |
| **HiredScore** | `msg.tenant` | JWT creds → `x-tenant` fallback |
| ML | `msg.headers` | `wd-tenant` (required for protected paths) |
| Sana, Peakon | `msg.headers` | `wd-tenant` (optional) |
| Stories (Bard, Fable) | `msg.headers` | `x-wd-tenant` (optional) |
| OMS | URL path | `/tenant/<name>/` |
| SIR / Scylla clearcache | Query param | `?tenant=<name>` |

---

## HiredScore Transport — Deep Dive

**Source:** `transports/src/main/scala/com/workday/galahad/transports/hiredscore/HiredScoreTransport.scala`

### Route matching

```
ALL  /hiredscore/*  →  HiredScoreTransport
```

The `/hiredscore` prefix is **stripped** before forwarding: `parseUrl` calls `seqAsPath(pathAsSeq.tail)`.

### What the transport does

1. **Strip prefix** — removes `/hiredscore` from URI.
2. **SUV: inject `X-Forwarded-Server`** — if `galahad.server.env == "suv"` and the incoming request has no non-blank `X-Forwarded-Server`, sets it to the hostname from `galahad.server.external-url`. In production/non-SUV environments, this header is **never touched**.
3. **Stats enrichment** — resolves `tenant` via `msg.tenant` and records `transport = "hiredscore"`, `tenant`, and `authType` in stats/metrics.
4. **Forwards to client** — the Akka HTTP client (Venice SNI or CPS-resolved ALB).

### Tenant resolution (HiredScore-specific)

`HiredScoreTransport` calls `msg.tenant` (the `lucan` model method), which tries in order:
1. **JWT credentials** (`Authorization: Bearer ...` / `Authorization: ID ...`) — highest priority
2. **Stats tenant** (populated upstream, e.g. by gateway directives)
3. **Body tenant**
4. **`x-tenant` header** — lowest priority fallback
5. If ALL sources are empty → **`400 Bad Request: "Invalid request"`** (logged as `"No 'wd-venice-sni' header found and no tenant name provided"`)

### Endpoint discovery

The downstream HiredScore endpoint is resolved via one of two mechanisms:

| Input | Resolution |
|-------|-----------|
| `wd-venice-sni: <host>` header present | Used directly as the SNI / endpoint; bypasses CPS |
| No `wd-venice-sni`, but tenant is known | CPS lookup with two-step fallback (see below) |
| Neither present | `400 Bad Request` |

**CPS lookup order:**
1. Tenant-specific: `HiredscoreProxyTenantMappingConfiguration/{env}-{tenant}?namespace=HIREDSCORE-INGRESS`
2. Environment fallback: `HiredscoreProxyTenantMappingConfiguration/{env}?namespace=HIREDSCORE-INGRESS`

CPS schema: `https://bitbucket.workday.com/projects/OMSCLD/repos/cps-metadata/browse/cps-metadata-definitions/src/main/resources/cps-metadata/teams/Hiredscore/TenantManagement/HiredscoreProxyTenantMappingConfiguration.yaml`

### Response codes

| Code | Cause |
|------|-------|
| `400` | Invalid `wd-venice-sni` header value (malformed URI) |
| `400` | No tenant and no `wd-venice-sni` header |
| `400` | Tenant not found in CPS (neither tenant-specific nor env-level config) |
| `500` | CPS lookup failure (CPS returns 5xx or malformed response) |
| `503` | Provided destination unreachable |

### Example curl calls

```bash
# Route by SNI directly (bypasses CPS, works in any env)
curl http://localhost:11710/hiredscore/ping \
  -H "wd-venice-sni: my-hs-service.internal.workday.com"

# Route by tenant (CPS lookup, works in prod/preprod)
curl http://localhost:11710/hiredscore/ping \
  -H "x-tenant: myworkdaytenant" \
  -H "Authorization: Bearer <token>"

# SUV: x-forwarded-server is injected if blank
# (only relevant when galahad.server.env=suv)
curl http://localhost:11710/hiredscore/ping \
  -H "x-tenant: myworkdaytenant"
```

---

## Key Constants (`HttpHeaders` from `excalibur`)

| Constant | Header name |
|----------|-------------|
| `HEADER_X_TENANT` | `x-tenant` |
| `HEADER_WD_TENANT` | `wd-tenant` |
| `HEADER_X_WD_TENANT` | `x-wd-tenant` |
| `HEADER_WD_TENANT_FOR` | `wd-tenant-for` |
| `HEADER_GALAHAD_TENANT` | `x-galahad-tenant` (internal logging; added to responses) |
| `HEADER_AUTHORIZATION` | `Authorization` |
| `HEADER_X_FORWARDED_SERVER` | `X-Forwarded-Server` |

---

## Quick Decision Guide

**"Which tenant header should I send to Galahad?"**

```
Is the target service HiredScore (/hiredscore/...)?
  → Use x-tenant (or JWT creds — x-tenant is the fallback)
  → Optionally use wd-venice-sni to bypass CPS entirely

Is the target service ML inference (/wday/sirg/ml/inference/...)?
  → Use wd-tenant (required for protected paths)

Is the target service Stories/Bard/Fable?
  → Use x-wd-tenant

Is the target OMS (/internaloms/...)?
  → Embed tenant in the URL path, not a header

Is the target Scylla clearcache (/clearcaches/...)?
  → Use ?tenant= query parameter

Everything else (REST, WWS, RaaS, Metadata, CPS, Oxtree, ...)?
  → Use x-tenant
```
