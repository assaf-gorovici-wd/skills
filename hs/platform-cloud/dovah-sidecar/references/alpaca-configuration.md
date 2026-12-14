# Alpaca Authentication Configuration & JWT API

> **Sources**: [Dovah Sidecar Docs](https://dovah.workday.build/), [Working With Dovah Sidecar (Confluence)](https://confluence.workday.com/pages/viewpage.action?pageId=1898492039)

---

## Authorized Services (Inbound Allowlist)

```properties
dovah.sidecar.alpaca.authorized.services=HIREDSCORE,OTS
```

Defines the **allowlist of service identities** (uber actors) authorized to make Alpaca-authenticated requests to this service. When an inbound request carries an Alpaca JWT, the sidecar validates the token and checks that the token's **subject** is in this list. Unlisted callers are rejected.

| Authorized Service | Description |
|---|---|
| `HIREDSCORE` | HiredScore's own service identity — allows HiredScore services to authenticate with each other |
| `OTS` | Workday OTS (One Tenant Service) — allows OTS to make authenticated requests to HiredScore services |

---

## Alpaca Publisher Properties

The publisher manages outbound certificate lifecycle — fetching, publishing, and rotating the sidecar's Alpaca certificates.

```properties
# Include full certificate chain (not just leaf cert) in in-memory keystore.
dovah.sidecar.alpaca.publisher.in-memory-keystore.include-full-chain=true

# How often the sidecar re-reads secrets from AWS Secrets Manager.
# HiredScore default: 4h. WD upstream default: 1d.
# Use 'd' for days, 'h' for hours.
dovah.sidecar.alpaca.publisher.rotation.duration=4h

# AWS region where Alpaca certificate secrets are stored.
dovah.sidecar.alpaca.publisher.region=us-west-2

# ARN of the keystore secret (private key + certificate chain).
# Used to sign outbound JWT tokens and present identity to other services.
dovah.sidecar.alpaca.publisher.service.secret.key=arn:aws:secretsmanager:us-west-2:<account>:secret:<env>/<tenant>/<service>/alpaca/keystore-<suffix>

# ARN of the truststore secret (trusted root CA certificates).
# Used to validate inbound Alpaca JWT tokens.
dovah.sidecar.alpaca.publisher.root.certs.secret.key=arn:aws:secretsmanager:us-west-2:<account>:secret:<env>/<tenant>/<service>/alpaca/truststore-<suffix>
```

### ARN Path Pattern

```
arn:aws:secretsmanager:<region>:<account>:secret:<env>/<tenant>/<service>/alpaca/keystore-<suffix>
arn:aws:secretsmanager:<region>:<account>:secret:<env>/<tenant>/<service>/alpaca/truststore-<suffix>
```

| Segment | Values |
|---------|--------|
| `<env>` | `dev`, `staging`, `prod` |
| `<tenant>` | tenant ID (e.g. `0000`) |
| `<service>` | service name (e.g. `brain`) |
| `<suffix>` | random suffix assigned when the secret is created — **never changes** |

> **The ARN suffix is fixed for the lifetime of the secret.** Only the secret's value (cert content) changes on renewal. See [publisher-rotation.md](publisher-rotation.md) for full details.

### Dev Environment Example ARNs

Account `703671905811`, `brain` service, tenant `0000`:

```properties
dovah.sidecar.alpaca.publisher.service.secret.key=arn:aws:secretsmanager:us-west-2:703671905811:secret:dev/0000/brain/alpaca/keystore-1n5f4R
dovah.sidecar.alpaca.publisher.root.certs.secret.key=arn:aws:secretsmanager:us-west-2:703671905811:secret:dev/0000/brain/alpaca/truststore-VbTuFa
```

---

## JVM Heap Configuration

```properties
wd.min.heap=768m
wd.max.heap=768m
```

Setting `min` and `max` to the same value is a production best practice:
- Avoids GC pauses from heap resizing
- Provides predictable memory usage for container resource limits
- Eliminates startup latency from gradual heap expansion

---

## Alpaca JWT API

The sidecar exposes a local REST API on **port 50010** for creating and validating Alpaca JWT tokens.

### Create a JWT

```bash
curl -v -X POST "http://localhost:50010/alpaca/HiredScore/jwt/create" \
  -H "accept: */*" \
  -H "host: localhost:50010" \
  -H "content-type: application/json" \
  --data-binary '{"subject":"hiredscore","includeFullChain":true}' > /tmp/test.jwt

export JWT_TOKEN=$(cat /tmp/test.jwt | awk -F'"payload":"' '{print $2}' | awk -F'"' '{print $1}')
echo $JWT_TOKEN
```

The response JSON contains a `payload` field with the JWT string.

| Parameter | Value | Description |
|-----------|-------|-------------|
| `subject` | `hiredscore` | Alpaca entity name — must match the target service's allowlist |
| `includeFullChain` | `true` | Include the full certificate chain in the JWT's `x5c` header |

### Decode and Inspect a JWT

```bash
JWT=$(curl -s -X POST "http://localhost:50010/alpaca/HiredScore/jwt/create" \
  -H "content-type: application/json" \
  -d '{"subject":"hiredscore","includeFullChain":true}' | jq -r .payload)

echo $JWT | cut -d'.' -f2 | base64 -d 2>/dev/null | jq .
```

**Example JWT payload:**

```json
{
  "iss": "CN=publisher.svc.wd,UID=hiredscore:hiredscore-brain-preprod-cells-us-east-1,...",
  "sub": "hiredscore",
  "tenant": "HiredScore",
  "sys_acct_typ": "ES",
  "tokenType": "Identity"
}
```

| Field | Description |
|-------|-------------|
| `iss` | Issuer — includes the Alpaca entity name in the `UID` component (`UID=hiredscore:...`) |
| `sub` | Subject — the service identity (`hiredscore`). Target services check this against their allowlist |
| `tenant` | The WD tenant name |
| `tokenType` | Always `Identity` for service-to-service authentication |

### Using the JWT

Pass the JWT in the `authentication` header (no `Bearer` prefix):

```bash
curl -k "https://cps-core.svt.virtual.awswd/v1/namespaces" \
  -H "authentication: $JWT_TOKEN"
```

| Context | Header Format |
|---------|---------------|
| **Production / Preprod** (Alpaca) | `authentication: <Alpaca x5C JWT>` |
| **SUV testing** | `authentication: ID 123` |

> HiredScore uses a single Alpaca entity (`hiredscore`) for all services — the "Entity Per Team" strategy with the Brain team's keystore/truststore. The CPS allowlist entry is `hiredscore` (extracted from `UID=hiredscore:...` in the JWT's `iss` field).
