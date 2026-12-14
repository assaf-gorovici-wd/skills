# Pharos Authentication Gateway — JWT for Metrics APIs

This reference complements [ingestion-labels-and-push.md](ingestion-labels-and-push.md). It describes how to obtain the **Bearer JWT** used for **metrics ingestion** (`/api/v1/push`) and **Metrics APIs** (PromQL query, ruler, alertmanager, etc.), and how that differs from **Grafana browser SSO**.

---

## 1. Official Pharos documentation (primary)

| Topic | URL |
|-------|-----|
| Metrics APIs — sample code (JWT helpers, clients, headers such as `X-Pharos-Service-Select` where applicable) | https://pharos.inday.io/docs/metrics/code_snippet/ |
| Metrics APIs (endpoints by tier, VPN vs AWS vs AZ) | https://pharos.inday.io/docs/metrics/metrics_apis/ |
| AWS metrics onboarding (`remote_write`, labels, TLS notes) | https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/ |

Use the **live** sample code on the Pharos site as the source of truth for function names (e.g. `get_jwt_token`), scopes, and any **Pharos-specific** headers beyond `Authorization` and `X-Scope-OrgID`.

---

## 2. JWT vs Grafana login (do not confuse)

| Mechanism | Use |
|-----------|-----|
| **JWT from Pharos Authentication Gateway** (OAuth **client credentials** to **`/token`**) | **Programmatic** calls: `remote_write` to ingestion, `curl`/Prometheus HTTP API to **metrics** hosts, automation, agents. |
| **Okta / SSO session** to Pharos Grafana | **Human** browser access to Explore/dashboards. The API JWT is **not** a substitute for Grafana login. |

The main skill’s Grafana section ([SKILL.md §3.5](../SKILL.md)) states: do not use the metrics API JWT as a “Grafana password.”

---

## 3. Authentication Gateway role (hub model)

**Pharos Authentication Gateway** centralizes Workday **Okta MFA** for Pharos applications and issues **identity JWTs** for REST calls. Pharos applications register as **OAuth clients**; users or **service accounts** use **client credentials** to obtain tokens for specific **applications** and **environments**.

Internal DPOE guide (Confluence): [Pharos Authentication Gateway Developer Guide](https://confluence.workday.com/pages/viewpage.action?pageId=1798726174) — architecture, JWT workflow diagrams, onboarding, **Venice integration matrix** for Auth Gateway SNIs.

**OAuth-related endpoints** (pattern from the same guide — replace `<Authentication Gateway URL>` with the host for your tier):

| Endpoint | Typical path | Purpose |
|----------|--------------|---------|
| **Login** | `https://<Authentication Gateway URL>/login` | Interactive / OAuth login flows |
| **Token** | `https://<Authentication Gateway URL>/token` | Issue tokens (including **client_credentials** for API JWT) |
| **Resource** | `https://<Authentication Gateway URL>/resource` | Resource server integration |

---

## 4. Obtaining a JWT — client credentials to `/token`

### 4.1 HTTP shape

- **Method:** `POST` to **`/token`** on the Auth Gateway host for your environment.
- **Grant type:** `grant_type=client_credentials` (typical for automation and service accounts).
- **Credentials:** `client_id` and `client_secret` (API key pair issued during onboarding — see §6).
- **Scope:** Pharos documents a **scope** string that includes OpenID-related scopes and an **`appData:`** segment encoding **environment**, **target application**, and **cluster** (exact format is in the DPOE guide examples and may evolve).

Example **query-string scope pattern** (illustrative — **confirm current** scope string on Pharos sample code / DPOE guide):

```text
scope=openid%20createnew%20RSAKey%20appData:env=<env>,app=<app>,cluster=<cluster>
```

### 4.2 `appData` dimensions (why you need different tokens)

From the Developer Guide, the **same user/service account** may need **different JWTs** when any of these change:

| Dimension | Meaning (typical) |
|-----------|-------------------|
| **`env`** | e.g. `prod` vs `eng` — token is scoped to an environment. |
| **`app`** | Target Pharos application (e.g. **Grafana** vs **alertmanager** / **ruler** — exact **`app`** values are owned by service teams; wrong app → wrong audience). |
| **`cluster`** | Region / cluster (e.g. `us-w-2`, `eu-w-1`) when multi-cluster applies. |

Detailed parameter semantics: [Auth Gateway JWT Token Supported Application Parameters](https://confluence.workday.com/pages/viewpage.action?pageId=3047355139) (DPOE).

### 4.3 Response

The token response includes an **`id_token`** field carrying the **JWT** to send as:

```http
Authorization: Bearer <id_token_value>
```

Often paired with (per Pharos examples):

```http
X-Scope-OrgID: default
```

### 4.4 Example `curl` (template — use real credentials and scope)

**Do not commit real `client_id` / `client_secret`.** Replace placeholders and the Auth Gateway **host** with the value for your tier (§5).

Dev-style host shown in DPOE documentation: `https://dev-auth-pharos.goku.wdpharos.io`

```bash
# Illustrative only — scope and host must match your onboarding.
curl -sS -X POST \
  'https://dev-auth-pharos.goku.wdpharos.io/token?scope=openid%20createnew%20RSAKey%20appData:env=eng,app=grafana,cluster=us-w-2' \
  -F "client_id=<YOUR_CLIENT_ID>" \
  -F "client_secret=<YOUR_CLIENT_SECRET>" \
  -F "grant_type=client_credentials"
```

Parse JSON for **`id_token`** (e.g. `jq -r '.id_token'`) and export as `JWT` for [ingestion-labels-and-push.md](ingestion-labels-and-push.md) examples.

**Cust (`prod-us.auth.wdpharos.io`)** and **Eng** one-liner token + ingestion **`curl`** (pipe and file body): [ingestion-labels-and-push.md — Quick one-liners](ingestion-labels-and-push.md#quick-one-liners-auth-jwt-and-ingestion).

---

## 5. Auth Gateway hostnames and Venice (from DPOE guide)

The Developer Guide includes a **Venice integration matrix**. Examples called out there (verify **current** SNIs and reachability for your account tier):

| Context | Example SNI / host (from DPOE doc) | Notes |
|---------|-----------------------------------|--------|
| **Development** | `dev-auth-pharos.goku.wdpharos.io` | Tier 3 dev accounts; Goku apps in dev, SWH Query API in dev, etc. |
| **Engineering** | `eng-us.auth.wdpharos.io` | Venice ENG; tier 3 dev accounts. |
| **Cust production** | `prod-us.auth.wdpharos.io` | Venice CUST; tier 1 accounts; Pharos Metrics CUST/ENG integrations listed in matrix. |

**Reachability:** Production Auth Gateway in Venice CUST may be restricted by **account tier**; the guide notes **SEC approval** for certain cross-tier access patterns. From AWS, you need **Venice ingress + VPC endpoint + Route 53** for the **Auth Gateway** SNI you use, plus a **linkage** to the Auth Gateway Venice service — same class of networking as metrics ingestion/query (see main [SKILL.md §4](../SKILL.md)).

---

## 6. User vs service account credentials

| Audience | How credentials are obtained (high level) |
|----------|-------------------------------------------|
| **People** | Interactive Pharos / Okta flows; detailed REST steps in internal user guides linked from the Developer Guide. |
| **Service accounts / automation** | **API key** (`client_id` + `client_secret`) via onboarding. The Developer Guide references Goku / Auth Gateway process — historically **[DPOE-8678](https://jira2.workday.com/browse/DPOE-8678)** for requesting API keys; follow current DPOE runbooks. |

The Confluence page also references an internal **“API Token for Pharos Metrics Apps - User Guide”** (Google Doc) for step-by-step REST acquisition of the JWT — use that for UI-adjacent flows if your team maintains access.

---

## 7. JWT contents and authorization

Decoded JWTs include **AD groups** (`groups` claim in examples) used for authorization. **403** or access denied often means:

- Missing **AD group** membership for the target app/namespace, or  
- Wrong **`app` / `env` / `cluster`** in **`appData`** for the call you are making.

Re-issue the token after group changes or use an account that has the required groups (see Developer Guide troubleshooting themes).

---

## 8. Related Confluence pages (Workday internal)

| Page | Page ID | Purpose |
|------|---------|---------|
| [Pharos Authentication Gateway Developer Guide](https://confluence.workday.com/pages/viewpage.action?pageId=1798726174) | 1798726174 | Hub/spoke model, JWT workflow, **`/token`** examples, onboarding, Venice matrix. |
| [Auth Gateway JWT Token Supported Application Parameters](https://confluence.workday.com/pages/viewpage.action?pageId=3047355139) | 3047355139 | `env`, `app`, and related JWT parameters. |

---

## 9. Checklist (JWT for metrics)

- [ ] Use **Metrics APIs sample code** + **AWS onboarding** for headers, TLS, and any relabel rules.  
- [ ] Obtain **`client_id` / `client_secret`** through the correct onboarding (human or service account).  
- [ ] Request **`/token`** with **`grant_type=client_credentials`** and correct **`appData`** (`env`, `app`, `cluster`).  
- [ ] Use **`id_token`** as **`Authorization: Bearer`** for ingestion and query; add **`X-Scope-OrgID: default`** per Pharos examples.  
- [ ] Ensure **network path** (VPN vs **Venice + DNS + linkage**) to the **Auth Gateway** host for your tier if calling from AWS.  
- [ ] Do not use this JWT for **Grafana browser** login.
