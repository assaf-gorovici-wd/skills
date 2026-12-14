# Pharos Metrics ingestion — required `wd_*` labels & push testing

Source: [AWS metrics onboarding](https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/) and [Metrics APIs — sample code](https://pharos.inday.io/docs/metrics/code_snippet/).

## Required Workday labels (Prometheus labels on every series)

The AWS onboarding doc states these labels **must** be provided by the service team (on series sent to Pharos):

| Label | Purpose (typical) |
|-------|-------------------|
| `wd_owner` | Owning team / org id (service ownership). |
| `wd_service` | Logical service name. |
| `wd_dc_physical` | Physical datacenter / region (e.g. `us-west-2`). |
| `wd_env_physical` | Physical environment (e.g. `nprd`, `prd`). |
| `wd_logical_type` | Logical environment classification. |
| `wd_platform` | Platform dimension (e.g. WPC). |
| `wd_dc_provider` | Cloud / provider (e.g. `aws`). |

The same page’s **example YAML** also shows **`wd_logical`** (e.g. `impl`) alongside the above — use the **current** published Pharos examples for your environment; label sets can evolve.

**Do not** bake dynamic values into **metric names**; use labels with controlled cardinality (see [best practices](https://pharos.inday.io/docs/metrics/best-practices/)).

## How to attach labels

Use Prometheus **`global.external_labels`** so every scraped series carries the required `wd_*` dimensions before **`remote_write`** to Pharos.

Pharos documents a longer **`write_relabel_configs`** chain (prefix handling, drops, etc.) on the AWS page — copy the **live** YAML from that doc for production; the minimal example below is for **smoke-testing** push with all required tags present.

## Auth

Ingestion from AWS via Venice typically requires a **Bearer token** (JWT) from the **Pharos Authentication Gateway**: **`POST`** to **`/token`** with **`grant_type=client_credentials`**, **`client_id` / `client_secret`**, and a **scope** that includes **`appData:`** for **`env`**, **`app`**, and **`cluster`**. The JSON response’s **`id_token`** is the JWT to pass in **`Authorization`**. See **Metrics APIs — Sample Code** for `get_jwt_token` and any extra headers (e.g. **`X-Pharos-Service-Select`**). Replace `REPLACE_WITH_JWT` below.

**Deep dive** (example `curl`, Auth Gateway hosts by tier, Venice reachability, service accounts, Confluence links): [pharos-auth-gateway-jwt.md](pharos-auth-gateway-jwt.md). **Main skill:** [SKILL.md §3.6](../SKILL.md).

Headers often include:

- `X-Scope-OrgID: default` (as in Pharos examples)
- `Authorization: Bearer <JWT>`

TLS: Pharos examples may reference **Alpaca ENG certs** (`tls_config.ca_file`) for certain paths — follow the onboarding page for your mesh.

**Note:** The API JWT is **not** the Grafana browser session; use Okta/SSO for Explore/UI ([SKILL.md §3.5](../SKILL.md)).

## Minimal Prometheus `prometheus.yml` (smoke test)

Use an ingestion URL that matches your **tier** and **network path** (see main `SKILL.md` and [metrics_apis](https://pharos.inday.io/docs/metrics/metrics_apis/)). Example host for Eng over Venice/VPCE:

`https://api-ingestion.dev.wdpharos.io/api/v1/push`

```yaml
global:
  scrape_interval: 15s
  external_labels:
    wd_owner: '<your-team-or-id>'
    wd_service: '<your-service-name>'
    wd_dc_physical: 'us-west-2'
    wd_env_physical: 'nprd'
    wd_logical_type: '<value-from-your-onboarding>'
    wd_platform: '<value-from-your-onboarding>'
    wd_dc_provider: 'aws'

scrape_configs:
  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']

remote_write:
  - url: 'https://api-ingestion.dev.wdpharos.io/api/v1/push'
    headers:
      X-Scope-OrgID: default
      Authorization: 'Bearer REPLACE_WITH_JWT'
    queue_config:
      max_samples_per_send: 10000
      capacity: 30000
```

Run Prometheus with this config (paths and secrets via env/secrets manager in real deployments). Check **Status → Remote write** in the Prometheus UI for success / retries.

## `curl` examples

### Quick one-liners (Auth JWT and ingestion)

Use the JSON response field **`id_token`** as **`Authorization: Bearer …`**. The **`scope`** query string (especially **`appData:env=…,app=…,cluster=…`**) must match your **onboarding** and [Metrics APIs — sample code](https://pharos.inday.io/docs/metrics/code_snippet/) — wrong scope often yields **403**.

| Tier | Auth Gateway `POST …/token` | Ingestion `POST …/api/v1/push` |
|------|------------------------------|--------------------------------|
| **Eng** (typical with `api-ingestion.dev.wdpharos.io`) | `https://eng-us.auth.wdpharos.io` | `https://api-ingestion.dev.wdpharos.io/api/v1/push` |
| **Cust** | `https://prod-us.auth.wdpharos.io` | `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push` |
| **Dev (Goku)** (some tier-3 flows) | `https://dev-auth-pharos.goku.wdpharos.io` | Same ingestion URL as Eng when pushing to dev ingestion |

**1) Get JWT (`id_token`) — one-liner**

Eng (illustrative `appData` — confirm for your client):

```bash
curl -sS -X POST 'https://eng-us.auth.wdpharos.io/token?scope=openid%20createnew%20RSAKey%20appData:env=eng,app=grafana,cluster=us-w-2' \
  -F "client_id=$CLIENT_ID" -F "client_secret=$CLIENT_SECRET" -F "grant_type=client_credentials" | jq -r '.id_token'
```

Cust:

```bash
curl -sS -X POST 'https://prod-us.auth.wdpharos.io/token?scope=openid%20createnew%20RSAKey%20appData:env=prod,app=grafana,cluster=us-west-2' \
  -F "client_id=$CLIENT_ID" -F "client_secret=$CLIENT_SECRET" -F "grant_type=client_credentials" | jq -r '.id_token'
```

**2) Push Snappy remote-write — pipe from generator**

Path is from repo root (`skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py`). Requires `pip install python-snappy`.

Eng:

```bash
export JWT='REPLACE_WITH_id_token'

python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py | curl -sS -X POST \
  'https://api-ingestion.dev.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @- \
  -w "\nHTTP %{http_code}\n"
```

Cust:

```bash
export JWT='REPLACE_WITH_id_token'

python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py | curl -sS -X POST \
  'https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @- \
  -w "\nHTTP %{http_code}\n"
```

**3) Push from a file** (e.g. `generate_remote_write_body.py > /tmp/pharos-rw.snappy`) — use **`--data-binary @/path`**; **`@`** reads the file as the POST body.

Eng:

```bash
export JWT='REPLACE_WITH_id_token'

curl -sS -X POST 'https://api-ingestion.dev.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @/tmp/pharos-rw.snappy \
  -w "\nHTTP %{http_code}\n"
```

Cust:

```bash
export JWT='REPLACE_WITH_id_token'

curl -sS -X POST 'https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @/tmp/pharos-rw.snappy \
  -w "\nHTTP %{http_code}\n"
```

**Script helper:** `python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py --examples` prints **Cust**-oriented commented snippets aligned with the constants in that file.

---

### A) Instant query (works with plain `curl`)

Use the **metrics API** base URL for your environment (Eng example below). Paths follow Prometheus HTTP API under `/prometheus/api/v1/…`. Replace `JWT` with a token from the Pharos Auth flow ([sample code](https://pharos.inday.io/docs/metrics/code_snippet/)).

**Network path:** From an **AWS VPC** without corporate VPN, you must reach `metrics.dev.wdpharos.io` (or your tier’s metrics host) via **Venice** — **Route 53 private `wdpharos.io` + VPC endpoint + Venice linkage** to the **Metrics APIs** destination (not only **Ingestion**). See [SKILL.md §4.4](../SKILL.md) and [venice-linkage-destinations.md](venice-linkage-destinations.md). If queries hang or fail while push works, you are often missing the **Metrics APIs** linkage or `A` record for the **query** hostname.

```bash
export JWT='REPLACE_WITH_JWT'

curl -sS -G 'https://metrics.dev.wdpharos.io/prometheus/api/v1/query' \
  --data-urlencode 'query=up{wd_owner="my-team",wd_service="my-service"}' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default"
```

**Query the metric from [`generate_remote_write_body.py`](../scripts/generate_remote_write_body.py)** (defaults: `pharos_curl_push_test`, `job=curl_remote_write`, `wd_owner=example-team`, `wd_service=example-service`, etc.). Use the **same metrics API host** as your push tier (Eng example below; Cust uses `https://metrics.produs.us.wdpharos.io`).

```bash
export JWT='REPLACE_WITH_JWT'

curl -sS -G 'https://metrics.dev.wdpharos.io/prometheus/api/v1/query' \
  --data-urlencode 'query=pharos_curl_push_test{job="curl_remote_write",wd_owner="example-team",wd_service="example-service"}' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" | jq .
```

If you changed labels in the script, update the selector. Broader match:

```bash
curl -sS -G 'https://metrics.dev.wdpharos.io/prometheus/api/v1/query' \
  --data-urlencode 'query=pharos_curl_push_test{wd_owner="example-team"}' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" | jq .
```

Use **`range_query`** for a time window: `…/prometheus/api/v1/query_range` with `query`, `start`, `end`, `step` (see [Prometheus HTTP API](https://prometheus.io/docs/prometheus/latest/querying/api/)).

### B) Ingestion `/api/v1/push` — what `curl` can and cannot do

The ingestion endpoint expects **Prometheus remote write** (Snappy-compressed **protobuf**), not Prometheus text exposition format. You normally send data with **Prometheus `remote_write`**, Grafana Agent, or another RW client — not a hand-written `curl` body.

You can still use **`curl` to validate** TLS, routing (Venice/DNS), and **Bearer** auth — expect **`400` / `415` / `4xx`** when the body is empty or not valid remote-write (that is OK for a smoke test):

```bash
export JWT='REPLACE_WITH_JWT'

curl -sS -o /dev/null -w "HTTP %{http_code}\n" -X POST \
  'https://api-ingestion.dev.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary ''
```

- **`200`–`204`** with an empty body would be unusual; a **client error** response means you reached the distributor and should next test with a real **`remote_write`** client.
- Match **host URL** to your tier (Cust vs Eng, etc.; see [metrics_apis](https://pharos.inday.io/docs/metrics/metrics_apis/)).

### C) Full Snappy remote-write body + `curl` (valid protobuf)

Ingestion expects **Snappy-compressed** `WriteRequest` protobuf (same as Prometheus `remote_write`). A minimal generator lives in the skill repo:

[`scripts/generate_remote_write_body.py`](../scripts/generate_remote_write_body.py)

It emits one gauge sample for `pharos_curl_push_test` with **required `wd_*` labels** (edit defaults in the script). Dependency: **`snappy`** compression (`pip install python-snappy`).

**Pipe binary body into `curl` (stdin):**

```bash
export JWT='REPLACE_WITH_JWT'

pip install python-snappy   # once

python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py | curl -sS -X POST \
  'https://api-ingestion.dev.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @-
```

**Or write to a file then POST (easier to inspect size):**

```bash
python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py > /tmp/pharos-rw.snappy

curl -sS -X POST 'https://api-ingestion.dev.wdpharos.io/api/v1/push' \
  -H "Authorization: Bearer ${JWT}" \
  -H "X-Scope-OrgID: default" \
  -H "Content-Type: application/x-protobuf" \
  -H "X-Prometheus-Remote-Write-Version: 0.1.0" \
  --data-binary @/tmp/pharos-rw.snappy \
  -w "\nHTTP %{http_code}\n"
```

Expect **`204` or `200`** on success (depending on gateway). If you get **`403`**, fix JWT/auth; if **`4xx` on payload**, compare with Pharos relabel rules (some stacks may reject unknown metric names until allowlisted).

**Debug uncompressed protobuf (not for production `curl`):**

```bash
python3 skills/platform-cloud/pharos-metrics/scripts/generate_remote_write_body.py --raw-protobuf | xxd | head
```

## Full `remote_write` (relabel rules from Pharos)

For the **complete** `write_relabel_configs` block (keep/drop/labelmap rules), use the YAML **as published** on [AWS metrics onboarding](https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/) — do not duplicate here, or it may drift.
