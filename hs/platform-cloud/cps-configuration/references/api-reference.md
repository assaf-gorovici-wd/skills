# CPS REST API Reference

Full curl examples for interacting with CPS Core on a SUV (via SSH tunnel on `localhost:17060`).

**Required header for all calls:** `authentication: ID 123`  
**Base URL:** `http://localhost:17060`  
**Path prefix:** `/v1` (direct tunnel) or `/cps-core/v1` (via SUV hostname)

---

## SSH Tunnel Setup

```bash
# Open tunnel (CPS Core on port 17060)
ssh -A -L 17060:localhost:17060 root@<suv-instance-id>.workdaysuv.com

# Swagger UI
open http://localhost:17060/swagger-ui.html
```

---

## Schema / Types

**Always verify the schema before creating or updating configs.** If the schema is missing, CPS returns `Unknown configuration type` and all CRUD operations for that type will fail.

> **Note:** There is no `/v1/types` endpoint in the CPS V1 API (returns 404). To check if a schema is deployed, query configs of that type — CPS returns an error if the type is unknown.

```bash
# Verify HiredscoreProxyTenantMappingConfiguration schema is deployed
# A successful response (even with empty content) means the type exists.
# An error response means the schema has not been deployed.
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' | jq

# Alternative: use Swagger UI to browse all available types
open http://localhost:17060/swagger-ui.html
```

If the schema is missing, it must be deployed via the CPS schema registration process before any config CRUD is possible. Schema definitions live in [`cps-metadata` repo](https://bitbucket.workday.com/projects/OMSCLD/repos/cps-metadata/browse/cps-metadata-definitions/src/main/resources/cps-metadata/). See [CPS Registration](https://confluence.workday.com/pages/viewpage.action?pageId=3232570923).

---

## Namespace Management

```bash
# List all namespaces
curl -s 'http://localhost:17060/v1/namespaces' -H 'authentication: ID 123' | jq

# Create namespace
curl -s -X POST 'http://localhost:17060/v1/namespaces' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '{"name":"HIREDSCORE-INGRESS"}'

# Delete namespace (soft = reversible; ?dropAllNamespaceData=true for hard delete)
curl -s -X DELETE 'http://localhost:17060/v1/namespaces/HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'
```

---

## Config CRUD

### Read

```bash
# All configs of type in namespace
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'

# Specific config by name
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration/suv?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'

# Filter by tenant property
curl -s 'http://localhost:17060/v1/configs/HiredscoreProxyTenantMappingConfiguration;WdTenantName=acme?namespace=HIREDSCORE-INGRESS' \
  -H 'authentication: ID 123'
```

### Create

> **`references`** field is required (use `{}`). **`Content-Type: application/json`** is required on all mutating calls (POST, DELETE) — CPS returns `415 Unsupported Media Type` without it.
>
> **ServiceSNI format:** In production/preprod (Venice mesh), use **hostname only** (no `https://`). On **SUV**, Galahad may require the **full URI** (`https://hostname`) — see [Troubleshooting: SUV absolute URI](#suv-servicesni-absolute-uri).

```bash
# Environment default — SUV config (no WdTenantName)
# Note: SUV requires https:// prefix on ServiceSNI (see SUV ServiceSNI Absolute URI section)
curl -s -X POST 'http://localhost:17060/v1/configs?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "references": {},
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS",
    "properties": {
      "ApplicationDisplayName": "HiredScore",
      "WdEnvironmentName": "suv",
      "ServiceSNI": "https://envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"
    }
  }]'

# Tenant-specific override (misalignment: WD tenant in different region than HS tenant)
curl -s -X POST 'http://localhost:17060/v1/configs?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "references": {},
    "name": "wd5-impl-acme",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS",
    "properties": {
      "ApplicationDisplayName": "HiredScore",
      "WdEnvironmentName": "wd5-impl",
      "WdTenantName": "acme",
      "ServiceSNI": "envoy-ingress-proxy-shared-network.eu-central-1.awswd"
    }
  }]'
```

### Delete

CPS delete uses **`DELETE /v1/configs`** with the config details in the **request body** (JSON array). Do **not** put the config name in the URL path.

```bash
# Delete a specific config by name, type, and namespace
curl -s -X DELETE 'http://localhost:17060/v1/configs' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS"
  }]'
```

> **Common mistake:** `DELETE /v1/configs/{type}/{name}?namespace=...` returns `415 Unsupported Media Type`. The correct endpoint is `DELETE /v1/configs` with the body. See [Confluence: How to Delete Configuration Record(s) from CPS](https://confluence.workday.com/pages/viewpage.action?pageId=4224687297).

---

## Via SUV Hostname (no tunnel)

Use `/cps-core/v1/` prefix when calling CPS through the SUV gateway hostname instead of the local tunnel:

```bash
curl --location 'https://<suv-id>.workdaysuv.com/cps-core/v1/configs?namespace=IMPL' \
  --header 'Content-Type: application/json' \
  --header 'x-tenant: super' \
  --header 'authentication: ID 123' \
  --data '[{
    "references": {},
    "name": "super-suv-DMUPCGLOBO",
    "type": "PlanningInstanceConfiguration",
    "namespace": "suv-ADAPTIVE-PLANNING",
    "properties": {
      "PlanningTenant": "super-suv",
      "OrigWdEnv": "suv",
      "DisplayName": "Globo Sales Planning",
      "OrigWdTenant": "super"
    }
  }]'
```

---

## WMU: createOrUpdateConfiguration

```bash
./wmu.sh createOrUpdateConfiguration createCdn.properties
```

`createCdn.properties`:
```properties
NAME=<whatever name you want>
PROFILE_NAME=Content Delivery Network
SECRET=<optional property>
REGION=<optional property>
ENDPOINT=<optional, auto-derived from environment>
```

---

## CPS Schema YAML (SANA-style, analogous to HiredScore)

```yaml
---
definition-id: "SanaAgentTenantConfiguration"
kind: "Configuration"
property-definitions:
  - definition-id: "ApplicationDisplayName"
    is-sensitive: false
  - definition-id: "WdEnvironmentName"
    is-sensitive: false
  - definition-id: "WdTenantName"
    is-sensitive: false
  - definition-id: "ServiceSNI"
    is-sensitive: false
  - definition-id: "ServiceURL"
    is-sensitive: false
  - definition-id: "ServiceScimPath"
    is-sensitive: false
  - definition-id: "ServicePublicUiUrl"
    is-sensitive: false
```

---

## CPSEgressEndpointSelectionDelegate (Galahad)

```java
CPSEgressEndpointSelectionDelegate delegate = new CPSEgressEndpointSelectionDelegate(
    configPathPattern: "/v1/config/hired-score-config/{env}/{tenant}/namespace/HIREDSCORE-INGRESS",
    sniFieldName: "serviceSNI",
    allowHeaderOverride: true,
    cacheRefreshTTL: Duration.ofHours(24)
);
```

---

## SUV ServiceSNI Absolute URI

On a SUV, Galahad may treat a hostname-only `ServiceSNI` as a **relative path** instead of a hostname, producing an error like:

```
Cannot determine request scheme and target endpoint as HttpMethod(GET) request to
/envoy-ingress-proxy-shared-network.dev.us-west-2.awswd/ping doesn't have an absolute URI
```

**Fix:** Set `ServiceSNI` to the full URI with scheme:

```bash
# Delete existing config
curl -s -X DELETE 'http://localhost:17060/v1/configs' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS"
  }]'

# Recreate with absolute URI
curl -s -X POST 'http://localhost:17060/v1/configs?namespace=HIREDSCORE-INGRESS' \
  -H 'Content-Type: application/json' \
  -H 'authentication: ID 123' \
  -d '[{
    "references": {},
    "name": "suv",
    "type": "HiredscoreProxyTenantMappingConfiguration",
    "namespace": "HIREDSCORE-INGRESS",
    "properties": {
      "ApplicationDisplayName": "HiredScore",
      "WdEnvironmentName": "suv",
      "ServiceSNI": "https://envoy-ingress-proxy-shared-network.dev.us-west-2.awswd"
    }
  }]'
```

**Why this differs from prod:** In production/preprod, Galahad routes through the Venice mesh which handles scheme and TLS from the SNI hostname. On a SUV there is no full Venice mesh, so Galahad needs the complete URI to build the request.
