---
name: pharos-metrics
description: >-
  Pharos metrics and synthetic monitoring — PPS (Ping Service) and Mimir-based metrics architecture,
  ingestion format and naming best practices, API surfaces, Pharos Authentication Gateway (OAuth
  client credentials to /token, JWT for remote_write and Metrics APIs), and AWS onboarding via Venice
  (ingress, VPC endpoint, Route 53, linkage destinations to Pharos services). Use when the user
  mentions Pharos, Pharos Metrics, wdpharos.io, PPS, Ping Service, synthetic monitoring, metrics
  ingestion, Mimir, Pharos Auth, JWT, or Venice linkage to Pharos.
---

# Pharos Metrics & synthetic monitoring

Knowledge base for **Pharos** observability: **Pharos Ping Service (PPS)** architecture, **Pharos Metrics** (Mimir) APIs and data rules, and **AWS → Pharos** connectivity through **Venice** (ingress, DNS, **network linkages**). Deep tables for linkage destinations live in [references/venice-linkage-destinations.md](references/venice-linkage-destinations.md).

**Related skill:** create and operate **Venice linkages** with the **`venice-linkage`** skill (tokens, OPA, Terraform/Terragrunt). This skill adds **which Pharos service name** to use as the linkage destination and the **wdpharos.io** DNS pattern.

## Canonical documentation

| Topic | URL |
|-------|-----|
| PPS architecture | https://pharos.inday.io/docs/synthetic_monitoring/pps-architecture/ |
| Metrics best practices | https://pharos.inday.io/docs/metrics/best-practices/ |
| Metrics APIs | https://pharos.inday.io/docs/metrics/metrics_apis/ |
| Metrics APIs — sample code (JWT, clients) | https://pharos.inday.io/docs/metrics/code_snippet/ |
| AWS metrics onboarding | https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/ |

See also [references/official-docs.md](references/official-docs.md), [references/pharos-auth-gateway-jwt.md](references/pharos-auth-gateway-jwt.md) (Auth Gateway `/token`, `appData`, Confluence links), and [references/dovah-metrics-to-pharos-one-pager.md](references/dovah-metrics-to-pharos-one-pager.md) (Dovah sidecar metrics → Pharos: architecture, VMAgent remote_write, Kubernetes scrape CRDs, Venice networking, onboarding steps).

---

## 1. Prerequisites

| Requirement | Why it matters |
|-------------|----------------|
| **Venice API access** | List services/ingresses and create **linkages**; token from WD Vault / IAM per **`venice-linkage`**. |
| **Correct Venice mesh** | **Dev** (`dev.api.venice.inday.io`) vs **Cust** (`cust.api.venice.inday.io`) vs **FedRAMP** hosts — linkages only work **inside the same mesh**. |
| **Venice ingress(es)** | One ingress per Pharos endpoint you need (e.g. ingestion vs metrics APIs). Capture **`vpce`** from ingress output for the consumer VPC endpoint. |
| **VPC endpoint in AWS** | Service name = **`vpce`** from ingress; security groups allow workloads → endpoint; note the **first** DNS name (`vpce-…vpce.amazonaws.com`). |
| **Route 53 private zone `wdpharos.io`** | Attached to the VPC that sends metrics or calls APIs. **A records** point to the VPC endpoint DNS (record names depend on which API — see Metrics APIs doc). |
| **Pharos Metrics Acceptable Use Policy** | Non-compliant metric usage can be rejected; required reading on the best-practices page. |
| **AWS tier awareness** | Which URLs are reachable from VPN vs AWS (Venice/VPCE) vs AZ depends on **account tier**; see the **Metrics APIs** doc tables. |
| **Pharos Auth Gateway credentials** | For programmatic **`remote_write`** / Metrics APIs: **`client_id` / `client_secret`** (OAuth client credentials to **`/token`**) from onboarding — see [§3.6](#36-pharos-authentication-gateway--jwt-for-apis-not-grafana-sso). |

---

## 2. Architecture

### 2.1 Pharos Ping Service (PPS)

Black-box / synthetic monitoring built on Kubernetes operators and Prometheus ecosystem.

| Area | Detail |
|------|--------|
| **Environments** | **dev**, **eng**, **prod** (e.g. us-west-2; prod may be multi-region for HA). |
| **Deployment units** | **prometheus-operator**; **ping-service-operator** (custom operator for ping configs and target discovery). |
| **Runtime CRDs** | **Prometheus**; **blackbox-exporter** (created by operators). |
| **Target discovery** | **EnvDaaS** (GraphQL / EnvDB) — PPS discovers targets via a **Venice linkage** to EnvDaaS (critical dependency for OMS, PRISM, Candidate Experience tenants). **CPS** REST API available for future use. **REST API** discovery used for Adaptive Planning (e.g. Planning Operations Service in Phoenix). |
| **Pipelines** | **CI** (DPOE Kube-Jenkins) — images; **CD** (ArgoCD in Pharos stack) — Helm deploys; **Self-service** (Tekton) — sync ping-as-code from service teams. |

### 2.2 Pharos Metrics (platform)

| Area | Detail |
|------|--------|
| **Storage** | **Grafana Mimir** (Cortex successor); **~18 months** retention then purge. |
| **APIs** | **Ingestion** (push to TSDB); **Authentication** (JWT for other APIs); **Query** (PromQL); **Ruler** (recording/alerting rules); **Alertmanager** (routes, receivers, silences); **Events**; **Grafana** (dashboards). |
| **Ingestion path** | Active path suffix **`/api/v1/push`** on the ingestion DNS for your tier. Older **`/ingestion/metrics`** paths are **deprecated**. |
| **Common endpoint** | Non-ingestion APIs share a base DNS; paths such as **`/query`**, **`/ruler`**, **`/alertmanager`**, **`/grafana`** route to services. |
| **Governance** | GitOps-oriented alerting pipeline is planned; prefer **`observability-artifacts`** repo for alert definitions when available. |

---

## 3. Format & protocol (metrics)

### 3.1 Naming & labels

- A **time series** = metric **name** + **labels** (`__name__` is the metric name).
- **Do not** put dynamic values (tenant IDs, hostnames, env names) **inside metric or label names** — use **labels** with controlled cardinality.
- **Minimize cardinality**; only label dimensions you need for alerts/dashboards.
- Third-party exporters with bad names: use **metric_relabel_configs** (after scrape, before ingest) to move name fragments into labels (see best-practices doc).

### 3.2 Query guardrails (read path)

Pharos enforces limits (examples from docs — confirm current values on site): max chunk size, max samples per sub-query/query, max **query** range (e.g. **90 days**), shorter limits for **label/series** APIs (e.g. **30 days**). Over-limit queries fail with rate-limited errors. Design **focused** Grafana dashboards aligned with Grafana dashboard best practices.

### 3.3 Ingestion & APIs by origin

Which **URL** works depends on **Pharos Eng vs Cust**, **IL4**, and whether traffic is **VPN**, **AWS (Venice/VPCE)**, **Scylla**, or **AZ** — use the **Metrics APIs** page tables. Examples:

- **Eng — ingestion (Venice/VPCE):** `https://api-ingestion.dev.wdpharos.io/api/v1/push`
- **Cust — ingestion:** `https://metrics-ingestion.produs.us.wdpharos.io/api/v1/push`
- **Eng — query APIs:** `https://metrics.dev.wdpharos.io` (and path suffixes for query/ruler/alertmanager/grafana)

### 3.4 Required `wd_*` labels & testing push

Pharos **requires** standard Workday **Prometheus labels** on ingested series (not a separate HTTP “tag” header). The onboarding doc lists at least:

| Label | Role |
|-------|------|
| `wd_owner` | Owning team / id (same idea as “WD Owner” in governance docs; **Prometheus name uses underscores**). |
| `wd_service` | Service name. |
| `wd_dc_physical` | Region / physical DC (e.g. `us-west-2`). |
| `wd_env_physical` | Physical env (e.g. `nprd`). |
| `wd_logical_type` | Logical env type. |
| `wd_platform` | Platform dimension. |
| `wd_dc_provider` | Cloud provider (e.g. `aws`). |

The AWS onboarding YAML example may also include **`wd_logical`** (e.g. `impl`) — match whatever the **current** Pharos page shows for your path.

**Practical test:** attach all required labels via **`global.external_labels`**, then **`remote_write`** to `/api/v1/push` with `X-Scope-OrgID: default` and **`Authorization: Bearer <JWT>`** from the Pharos Auth flow — **Metrics APIs — Sample Code** (see [§3.6](#36-pharos-authentication-gateway--jwt-for-apis-not-grafana-sso) and [references/pharos-auth-gateway-jwt.md](references/pharos-auth-gateway-jwt.md) for Auth Gateway **`/token`** and **`id_token`**).

- Full detail, auth notes, and a **minimal `prometheus.yml`**: [references/ingestion-labels-and-push.md](references/ingestion-labels-and-push.md)
- Copy-paste template: [references/prometheus-smoke-example.yml](references/prometheus-smoke-example.yml)

**`curl`:** **Quick one-liners** — Auth Gateway **`id_token`**, **Eng & Cust** ingestion push (pipe or **`--data-binary @/tmp/pharos-rw.snappy`**) — [references/ingestion-labels-and-push.md](references/ingestion-labels-and-push.md#quick-one-liners-auth-jwt-and-ingestion). More examples: instant query (including **`pharos_curl_push_test`** after the generator push), ingestion smoke `POST`, and **Snappy `remote_write`** details in [references/ingestion-labels-and-push.md](references/ingestion-labels-and-push.md#curl-examples).

**Quick local run (Docker):** mount the edited template as `/etc/prometheus/prometheus.yml`, expose `9090`, then open **Status → Remote write** in the Prometheus UI to confirm the shard is healthy (after VPC/Venice/JWT are valid for your environment).

```bash
# Edit references/prometheus-smoke-example.yml (or a copy) with real wd_* values and JWT, then:
docker run --rm -p 9090:9090 \
  -v "/absolute/path/to/prometheus-smoke-example.yml:/etc/prometheus/prometheus.yml:ro" \
  prom/prometheus:v2.52.0 \
  --config.file=/etc/prometheus/prometheus.yml
```

For production, use the full **`write_relabel_configs`** block from the [AWS metrics onboarding](https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/) page (label hygiene rules; do not rely only on the minimal smoke template).

### 3.5 Grafana — open the metrics UI (dashboards / Explore)

Dashboards run in **Grafana**, on the **same Metrics APIs** base host as PromQL query (not the ingestion host). The Grafana HTTP API is documented under paths like `/grafana/api/...` on that host; the **browser UI** is usually reached under **`/grafana/`** or after redirect to **`/grafana/login`**.

#### Which hostname? (Eng has two)

The [Metrics APIs](https://pharos.inday.io/docs/metrics/metrics_apis/) doc splits **Eng** by **how you reach** the endpoint (VPN vs AWS/VPCE vs **AZ**). Using the **wrong** host for your network often yields **404**, timeouts, or empty responses — not always a clear error.

| Your path (Eng) | Metrics API base to try for Grafana / Explore |
|-----------------|-----------------------------------------------|
| **VPN**, or **AWS (Venice/VPCE)**, or **Scylla** | `https://metrics.dev.wdpharos.io` |
| **AZ** (Availability Zone / “AZ reachable” only) | `https://metrics-apis.dev.wdpharos.io` |

Examples (adjust after you confirm which row applies):

- `https://metrics.dev.wdpharos.io/grafana/login` or `…/grafana/`
- `https://metrics-apis.dev.wdpharos.io/grafana/login` or `…/grafana/`

**Cust** commonly uses `https://metrics.produs.us.wdpharos.io` (see the same doc for `metrics-apis.produs…` and tier columns).

#### If you see **404** on `/grafana/`

1. **Switch host** — try the **other** Eng hostname (`metrics.dev` vs `metrics-apis.dev`) to match VPN/AWS vs AZ per the table above.  
2. **Try** `/grafana/login` (trailing slash vs no slash).  
3. **Network** — same as Query: **VPN**, **Venice + Metrics APIs linkage**, or AZ-only path; see [§4.4](#44-ingestion-vs-query-api--do-not-skip-the-metrics-apis-linkage).  
4. **SSO** — first load may **302** to an IdP; a bare **404** can still mean wrong host/path. Ask your team for the **bookmark** they use for Pharos Grafana.  
5. **Doc:** [Finding Your Metrics](https://pharos.inday.io/docs/discovery/grafana/find_metrics/) · [Creating Grafana dashboards via UI](https://pharos.inday.io/docs/metrics/creating-dashboards-via-ui/).

#### Login / credentials (e.g. `https://grafana.dev.wdpharos.io/login`)

Pharos Grafana is **not** a standalone username/password you register in Grafana. Access is tied to **corporate identity** and **namespace permissions**:

| Topic | Detail |
|-------|--------|
| **How to sign in** | Use **SSO / Okta** (Workday). Pharos documents logging in via the **Pharos Okta tile**, then **Settings** (burger menu) to see allowed **AD security groups** — see [Namespace onboarding](https://pharos.inday.io/docs/onboarding/namespace_onboarding/). |
| **Don’t use** | A random “Grafana-only” password, or the **JWT** from metrics API `curl` / Auth Gateway — that token is for **APIs**, not the browser session. |
| **AD vs LDAP** | **Eng / Cust** use **AD groups** (`ad_groups` in `ownerships.yaml`). **IL4** uses **LDAP** groups; Pharos notes that **LDAP groups are not linked to Grafana outside IL4** — if you only have LDAP membership, Eng Grafana may not behave as you expect. |
| **Namespace / folders** | Dashboard folders and **edit** rights come from [namespace onboarding](https://pharos.inday.io/docs/onboarding/namespace_onboarding/) (`ownerships.yaml` in **metrics-ownership**). Your account must be in the **ad_groups** (or IL4 **ldap_groups**) listed for your namespace. With **no** groups, the namespace can exist but **nobody** (except admins) can manage artifacts. |
| **After org changes** | **Grafana syncs team membership only at login** — if your group was just added, **log out and log in again** (doc: same onboarding page). |

If login **fails** or **works but you cannot edit**: confirm Okta/AD access, ask your team **which AD group** owns the namespace in **metrics-ownership**, and escalate via your org’s **Pharos / metrics** support path (often the **MIA** team). For the exact Okta tile name and password policy (MFA, etc.), follow internal Workday identity guidance.

- **Ad-hoc metrics:** **Explore** → **Mimir/Prometheus** data source (doc may say **“Cortex”** in the UI) → PromQL (e.g. `pharos_curl_push_test{wd_owner="example-team"}`).
- **Build / manage dashboards:** [via UI](https://pharos.inday.io/docs/metrics/creating-dashboards-via-ui/) · [via API](https://pharos.inday.io/docs/metrics/creating-dashboards-via-api/) · [via POP](https://pharos.inday.io/docs/metrics/creating-dashboards-via-pipeline/).

Confirm columns for your account in [Metrics APIs](https://pharos.inday.io/docs/metrics/metrics_apis/) (Eng vs Cust, IL4, etc.).

### 3.6 Pharos Authentication Gateway — JWT for APIs (not Grafana SSO)

**Metrics ingestion** and **Metrics APIs** (PromQL, ruler, alertmanager) expect **`Authorization: Bearer <JWT>`** (plus **`X-Scope-OrgID: default`** in Pharos examples). That JWT comes from the **Pharos Authentication Gateway** OAuth **`/token`** endpoint using **`grant_type=client_credentials`** and a **`client_id` / `client_secret`** issued during onboarding — **not** from Grafana’s browser login.

| Topic | Detail |
|-------|--------|
| **Official sample code** | [Metrics APIs — sample code](https://pharos.inday.io/docs/metrics/code_snippet/) — `get_jwt_token`-style flows, scopes, headers such as **`X-Pharos-Service-Select`** where documented. |
| **Token issuance** | **`POST`** to **`https://<Authentication Gateway URL>/token`** with **client credentials**; scope includes **`appData:`** for **`env`**, **`app`** (e.g. grafana vs alertmanager — names vary), and **`cluster`**. Response JSON includes **`id_token`** — use that string as the Bearer JWT. |
| **Example dev host** | DPOE docs cite `https://dev-auth-pharos.goku.wdpharos.io` for development; **Eng/Cust** use SNIs such as **`eng-us.auth.wdpharos.io`**, **`prod-us.auth.wdpharos.io`** — see Venice matrix in Confluence. |
| **Grafana UI** | SSO via Okta is separate; **do not** paste the API JWT into the Grafana login form ([§3.5](#35-grafana--open-the-metrics-ui-dashboards--explore)). |

**Confluence (Workday internal):** [Pharos Authentication Gateway Developer Guide](https://confluence.workday.com/pages/viewpage.action?pageId=1798726174) — hub/spoke model, **`curl`** examples, user vs **service account** API keys, **[DPOE-8678](https://jira2.workday.com/browse/DPOE-8678)**-style onboarding for keys; [Auth Gateway JWT Token Supported Application Parameters](https://confluence.workday.com/pages/viewpage.action?pageId=3047355139) — `env` / `app` parameters.

**From AWS:** reachability to the Auth Gateway host uses the same class of **Venice ingress → VPC endpoint → Route 53 → linkage** as other `wdpharos.io` / Pharos services; account **tier** and **SEC** rules may apply per DPOE.

**Full detail** (example `curl`, troubleshooting 403, host table, internal doc pointers): [references/pharos-auth-gateway-jwt.md](references/pharos-auth-gateway-jwt.md).

---

## 4. AWS → Pharos: Venice networking (focus)

**Recommended path** from AWS (without Scylla) to Pharos: **Venice** (see AWS onboarding doc).

### 4.1 Order of operations

1. **Create Venice ingress(es)** for each Pharos endpoint you need (**ingestion** and **metrics/query APIs** are different DNS names and usually **different** Pharos Venice service destinations — see §4.4). Follow the **Venice ingress** documentation on Pharos / Venice onboarding.
2. **Create a VPC endpoint** in your VPC using the **`vpce`** service name from the ingress output. Allow traffic from your workloads in the endpoint security group.
3. **Route 53:** private hosted zone **`wdpharos.io`** on that VPC. Create **A records** for the hostnames you need; target = **VPC endpoint DNS** (first DNS name from the endpoint). Record names must match the **Pharos Metrics APIs** list for your scenario.
4. **Venice linkage:** between **your ingress** (source) and the **Pharos Venice service** (**destination** = **Ingress Service Name** from the tables below — same as `name` on the Pharos service object). Follow **`venice-linkage`** for OPA and Terraform steps.

### 4.4 Ingestion vs Query API — do not skip the Metrics APIs linkage

**Pushing** metrics and **querying** (PromQL, `curl` to `/prometheus/api/v1/query`, Grafana data source) use **different public hostnames**:

| Traffic | Example host (Eng) | Typical Venice destination row |
|--------|---------------------|--------------------------------|
| **Remote write** | `api-ingestion.dev.wdpharos.io` | **Ingestion** in [references/venice-linkage-destinations.md](references/venice-linkage-destinations.md) |
| **Query / ruler / alertmanager** | `metrics.dev.wdpharos.io` | **Metrics APIs** (not Ingestion) |

If you only completed Venice + linkage for **ingestion**, **push can work** while **`curl`/queries to `metrics.dev.wdpharos.io` fail** from the same VPC (timeouts, TLS, or connection refused) until you also:

- Create **ingress + VPCE + Route 53 `A` record** for the **query** hostname (e.g. `metrics.dev.wdpharos.io`), and  
- Create a **Venice linkage** whose **destination** is the **Metrics APIs** **Ingress Service Name** for your mesh (e.g. Dev: `pharos-dev-metrics-apis-…` — see table).

**Auth (JWT)** for the Query API is separate from mesh path: you still need a valid **Bearer** token from the Pharos Auth flow ([§3.6](#36-pharos-authentication-gateway--jwt-for-apis-not-grafana-sso)); Venice only fixes **network reachability** from AWS to `wdpharos.io`.

**Verify the Metrics APIs service (Dev) before opening OPA:**

```bash
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=metrics.dev.wdpharos.io" | jq '.name, .sni'
```

### 4.2 Linkage destinations (Pharos service names)

Use the **Ingress Service Name** column as the linkage **destination** when creating the linkage in the mesh that matches your account (Dev / Cust / FedRAMP).

Full tables (Dev, CUST, FedRAMP staging & prod) and **curl** verification helpers:

```text
references/venice-linkage-destinations.md
```

**Quick verification (Dev example):**

```bash
curl -s -H "Content-Type: application/json" -H "Authorization: Bearer $VENICE_BEARER_TOKEN" \
  "https://dev.api.venice.inday.io/v1/services?sni=api-ingestion.dev.wdpharos.io" | jq '.name, .id'
```

### 4.3 Protocol summary

| Purpose | Protocol / pattern |
|--------|---------------------|
| **Metrics push** | HTTPS POST to **`/api/v1/push`** on the ingestion URL for your tier (e.g. remote-write style from Prometheus agents). |
| **Query / rules / alerts** | HTTPS to the **metrics APIs** base URL + **`/query`**, **`/ruler`**, **`/alertmanager`**, etc., per Mimir-style APIs. |
| **Mesh** | **mTLS / Venice** between your registered ingress and Pharos services; **no linkage** → no path from your ingress to Pharos APIs. |

---

## 5. Checklist

- [ ] Read **Acceptable Use Policy** + **best practices** before emitting high-cardinality metrics.
- [ ] Set all **required `wd_*` labels** (`wd_owner`, `wd_service`, etc.) on pushed series — see [§3.4](#34-required-wd_-labels--testing-push).
- [ ] Pick **ingestion vs metrics API** URLs for your **tier** and **network path** (VPN vs AWS).
- [ ] **For AWS → Pharos:** **Ingress** → **VPCE** → **R53 `wdpharos.io`** → **Venice linkage** to the correct **Pharos service name** — separately for **ingestion** and for **query/metrics APIs** if you need both push and query from that VPC ([§4.4](#44-ingestion-vs-query-api--do-not-skip-the-metrics-apis-linkage)).
- [ ] Obtain a **JWT** via **Pharos Authentication Gateway** **`/token`** (client credentials, correct **`appData`**) for **`remote_write`** and Metrics APIs; see [§3.6](#36-pharos-authentication-gateway--jwt-for-apis-not-grafana-sso) and [references/pharos-auth-gateway-jwt.md](references/pharos-auth-gateway-jwt.md).
- [ ] Confirm **SNI** and destination **name** with **`curl …/v1/services?sni=…`** before opening OPA / PRs.
