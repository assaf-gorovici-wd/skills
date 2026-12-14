---
name: integration-internal-apis-access-test
description: Reproduce the egress-proxy-request-tester experiment that validates a HiredScore hs_export worker can reach a Workday internal API (REST, SOAP, WQL, or Graph API) through the egress proxy using internal Alpaca JWT auth, minted from the pod-local dovah sidecar. Covers both remote dispatch (send the task to a deployed worker in dev/preprod/production and read results from Groundcover by task id) and the local dev flow (run the hs_export worker on the egress-proxy-request-tester branch, port-forward the super2 dovah sidecar, dispatch locally, read the worker terminal). Use when the user wants to test internal Workday API access, test the egress-proxy-request-tester task, validate Alpaca auth for Workday APIs, or check egress connectivity from a pod without kubectl exec.
---

# Integration — Internal Workday API Access Test

Reproduce the `egress-proxy-request-tester` experiment: send an `hs_export` (ATS / Workday) Celery task that mints an **Alpaca JWT** from the pod-local **dovah sidecar** and performs a single HTTP request to a **Workday internal API** through the **egress proxy**, logging the full request/response. This validates egress connectivity + internal auth from a deployed pod **without** needing `kubectl exec` / `port-forward` on that pod.

## When to Use

- User wants to test reaching a Workday internal API (REST / SOAP / WQL / Graph API) via the egress proxy with Alpaca auth
- User asks to run / reproduce the `egress-proxy-request-tester` task
- User wants to validate Alpaca JWT auth for Workday APIs or egress connectivity from a pod

## What the task does

- Mints an Alpaca JWT from the dovah sidecar (defaults to `localhost:50010`)
- Builds `{proxy_url}/{api_path}` and sends the request with headers:
  - `Authorization: ID <jwt>`
  - `wd-tenant: <wd_tenant>` (required by the proxy for tenant → Galahad/Bors mapping)
  - `x-suv-gateway-url: <suv_host>` (SUV dev flow only — **bare host, no scheme**)
- Logs two lines you grep for: `Egress proxy test: sending request` and `Egress proxy test: received response` (with `status_code`, `response_headers`, `response_body`).

The task lives on the **`egress-proxy-request-tester`** branch of the `integration` repo:
- Task impl: `tasks_worker/hs_export/workday/egress_proxy_tester.py`
- Registration: `tasks_worker/hs_export/default_tasks/workday/ats/default_tasks.py`
- Client method: `HSExportClient.send_egress_proxy_request_test` in `tasks_client/hs_integration_tasks_client/hs_export_client.py`
- Dispatch script: `agent_tools/agent_egress_proxy_request_tester.py`

The worker that runs the task **must be on this branch**, otherwise the task name is not registered.

---

## Environment Connectivity & Endpoints

Traffic is routed through an internal NLB (Network Load Balancer). Target the egress proxy endpoint that matches the **target Workday environment + region** (source: [One-Service Integration: Hiredscore Egress to Workday](https://confluence.workday.com/pages/viewpage.action?spaceKey=HSINFRA&title=One-Service+Integration%3A+Hiredscore+Egress+to+Workday)):

| Environment | Region | Egress Proxy NLB Endpoint |
|-------------|--------|---------------------------|
| **Dev** | US (us-west-2) | `https://egress-proxy.us-west-2.dev.omcomcom.com` |
| **Preprod** | US (East) | `https://egress-proxy.us-east-1.preprod.omcomcom.com` |
| **Preprod** | EU (Central) | `https://egress-proxy.eu-central-1.preprod.omcomcom.com` |
| **Production** | US (East) | `https://egress-proxy.us-east-1.production.omcomcom.com` |
| **Production** | EU (Central) | `https://egress-proxy.eu-central-1.production.omcomcom.com` |

> **Practical note:** from a **preprod pod** the reachable host is the `envoy-egress-proxy.*` variant (e.g. `https://envoy-egress-proxy.us-east-1.preprod.omcomcom.com/`). The table lists the canonical NLB endpoints; if a request times out (`ConnectTimeout`) to `egress-proxy.*.preprod`, try the `envoy-egress-proxy.*` host.

**Supported data centers** — the egress path can reach tenants in Public Cloud (Scylla, e.g. `wd-scylla-s0027`…`s0127`) and Private Cloud (DUB, ASH, PDX, AMS, etc.).

---

## Client Configuration (Hiredscore side)

**`PROXY_GATEWAY_URL`** — Pods sending requests to Workday should have the egress proxy endpoint defined as an environment variable. From **OneChart 0.6.12+** the pod env var is `PROXY_GATEWAY_URL=https://egress-proxy...omcomcom.com`. The tester falls back to this env var when `proxy_url` is not passed in `params`.

**Required HTTP headers** (the tester sets these automatically from `params`):

| Header | Required | Purpose |
|--------|----------|---------|
| `wd-tenant` | Yes | Workday Tenant ID — the proxy uses it for internal mapping between the tenant and Galahad/Bors |
| `Authorization` | Yes | Alpaca Auth/AuthZ token, format `Authorization: ID <token>` |
| `x-suv-gateway-url` | Dev SUV flow only | Target SUV host for the proxy — **bare host, no scheme** |

**Constraints (One-Service):**
- **Connection TTL is 15 seconds** — keep requests responsive (the tester's default `timeout_sec` is 30; lower it if you want to match the proxy TTL).
- **No client stickiness** and **no `Mcp-Session-Id`** support.

**Reference requests (cURL)** — equivalent to what the task performs:

```bash
# Standard egress (tenant in the path)
curl -X POST \
  -H "wd-tenant: [TARGET_TENANT_ID]" \
  -H "Authorization: ID [ALPACA_TOKEN]" \
  -d '{"example_payload": "data"}' \
  https://egress-proxy.eu-central-1.production.omcomcom.com/hrrecruiting/v1/{tenant}/parsedJobReq/{wid}

# Dev SUV flow (adds x-suv-gateway-url with a bare host)
curl -H "wd-tenant: super" \
  -H "x-suv-gateway-url: i-xxxxxxx.prd.workdaysuv.com" \
  https://egress-proxy.us-west-2.dev.omcomcom.com/app_info/health
```

---

## Choose the Mode

| Mode | When | Where results are read |
|------|------|------------------------|
| **Remote dispatch** | Target is a **deployed** worker in `dev` / `preprod` / `production` | Groundcover MCP, filtered by task id |
| **Local dev** | Run everything on your machine against the `super2` dev account | Local worker terminal |

---

## Mode A — Remote dispatch (dev / preprod / production)

### A1. Preflight

1. **Fresh AWS creds** for the target env's profile:

```bash
aws sts get-caller-identity --profile {aws_profile}
```

If this fails with `ExpiredToken` / `SSOTokenLoadError`, refresh first (e.g. `aws sso login --profile {aws_profile}`) before doing anything else.

2. **Integration venv exists:**

```bash
ls /Users/<you>/hiredscore/git/integration/.venv/bin/python
```

If missing, create it (`cd <integration_repo> && make install`).

### A2. Deploy the branch to the target worker

The deployed `hs_export ats workday` worker for the target **account** in the target **env** must be running the `egress-proxy-request-tester` branch. **Prompt the user to deploy it** and wait for confirmation the pod is up on that branch before dispatching.

> ⚠️ **If the target env is `production`, warn the user explicitly** that they are about to deploy a test branch and send a live egress request in production, and get confirmation before proceeding.

### A3. Edit and run the dispatch script

Edit `agent_tools/agent_egress_proxy_request_tester.py` (see the template in **Dispatch script** below) with `environment` = target env, the target `account_id`, and the request params. Then run it from the integration repo root:

```bash
AWS_PROFILE={aws_profile} HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT={target_env} HIREDSCORE_ENVIRONMENT={target_env} \
  HIREDSCORE_CELL={cell} \
  .venv/bin/python agent_tools/agent_egress_proxy_request_tester.py
```

The script prints a **task id** (Celery correlation id) — capture it.

> Note: direct dispatch to a **dev** cluster broker from a laptop typically fails (`403 ACCESS_REFUSED` — dev RabbitMQ creds aren't resolvable locally). For `dev`, prefer **Mode B**. Remote dispatch is reliable for `preprod` / `production`.

### A4. Read results from Groundcover (by task id)

Use the **Groundcover MCP** to search worker logs filtered by the task id. **Follow the `groundcover-mcp-backend` skill first** (confirm/lock the correct backend — e.g. `prod-us-east-1` for preprod/production clusters — before any query).

- Easiest: search the **task id as free text** across logs over a **wide enough time window** (the log line lands a bit after dispatch), in the **correct backend** (locked above). No need to know the exact `src_cluster`/namespace up front — free-text on the task id narrows it down.
- Look for the line **`Egress proxy test: received response`** — it carries `status_code`, `response_headers`, and `response_body`.
- A `Task Failed` with `Egress proxy test: request failed` (or a dovah `RemoteDisconnected`) means the request never left the pod — check egress proxy URL and dovah.

Release the Groundcover backend lock when done.

---

## Mode B — Local dev (super2 account)

Run the worker locally on the branch, dispatch to the local broker, and mint tokens through the **port-forwarded super2 dovah sidecar**.

### B1. Preflight

- Fresh AWS creds: `aws sts get-caller-identity --profile dev-dplane`
- Integration venv: `ls <integration_repo>/.venv/bin/python`
- Local infra running: RabbitMQ (`localhost:5672`), Redis (`localhost:6379`). (See `integration-activate-workers` for details.)
- The integration repo is checked out on the **`egress-proxy-request-tester`** branch (`git -C <integration_repo> branch --show-current`).

### B2. Verify the super2 pod + dovah container, then port-forward

Find the current pod (the name rotates) and confirm it is `3/3 Running` (the dovah sidecar is one of the containers):

```bash
kubectl --context arn:aws:eks:us-west-2:703671905811:cluster/dev-0002 \
  -n integration-super2-dev get pods | grep hs-export-ats-workday-default
```

Confirm the dovah container exists in the pod:

```bash
kubectl --context arn:aws:eks:us-west-2:703671905811:cluster/dev-0002 \
  -n integration-super2-dev get pod <pod> -o jsonpath='{.spec.containers[*].name}'
```

Port-forward dovah to `localhost:50010` (run in the **background** — set `block_until_ms: 0`; wait for `Forwarding from 127.0.0.1:50010`):

```bash
kubectl --context arn:aws:eks:us-west-2:703671905811:cluster/dev-0002 \
  -n integration-super2-dev port-forward pod/<pod> 50010:50010
```

> The port-forward dies when the pod rotates or AWS creds expire. If token minting fails with `RemoteDisconnected` / `Connection aborted`, re-check the pod name and restart the port-forward.

### B3. Start the local hs_export worker (same branch)

Run as a **long-lived background shell** (`block_until_ms: 0`) — do **not** wrap in `nohup ... &` inside a detached shell (that gets killed). Wait for `Connected to amqp://...` and the registered task `super2_hs_export_worker.workday_api.egress_proxy_request_tester`:

```bash
AWS_PROFILE=dev-dplane HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT=dev HIREDSCORE_ENVIRONMENT=local \
  HIREDSCORE_CELL=0002 \
  .venv/bin/python hs_export_worker.py super2 ats workday
```

### B4. Dispatch locally

Set `environment = 'local'` and `account_id = 'super2'` in the dispatch script (see template), then run:

```bash
AWS_PROFILE=dev-dplane HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT=dev HIREDSCORE_ENVIRONMENT=local \
  HIREDSCORE_CELL=0002 \
  .venv/bin/python agent_tools/agent_egress_proxy_request_tester.py
```

### B5. Read results from the local worker terminal

Read the worker's terminal output and grep for `Egress proxy test:`. The `Egress proxy test: received response` line carries `status_code`, `response_headers` (e.g. `proxy-cluster-id`, `proxy-target-service-url` confirm SUV routing), and `response_body`.

---

## Dispatch script

`agent_tools/agent_egress_proxy_request_tester.py` — edit the target/env block and `params`, then run it. Everything in `params` is dynamic.

```python
from hs_gimme.constants.ats_integration_type import AtsIntegrationType
from tasks_client.hs_integration_tasks_client.entity_types import IntegrationType
from tasks_client.hs_integration_tasks_client.hs_export_client import (
    get_hs_export_client,
)

# --- Target worker / environment ---
environment = "local"  # 'local' (Mode B) | 'preprod' | 'production' (Mode A)
account_id = "super2"  # target account (super2 for local dev)
integration_type = IntegrationType.ATS
integration_name = AtsIntegrationType.WORKDAY

# --- Egress request parameters ---
# proxy_url: egress proxy NLB for the target env (falls back to PROXY_GATEWAY_URL env var).
#   - preprod pods: https://envoy-egress-proxy.us-east-1.preprod.omcomcom.com/
#   - dev SUV flow: https://egress-proxy.us-west-2.dev.omcomcom.com
# api_path:  Workday internal API path (tenant is usually part of the path).
# wd_tenant: value for the required `wd-tenant` header.
# suv_host:  SUV gateway host (dev SUV flow only) -> `x-suv-gateway-url`. BARE host, no scheme.
params = {
    "proxy_url": "https://egress-proxy.us-west-2.dev.omcomcom.com",
    "api_path": "/ccx/service/<tenant>/Human_Resources/v33.0",
    "wd_tenant": "super",
    "suv_host": "i-0599a6c557fb1f037.prd.workdaysuv.com",  # dev SUV only; omit for real pods
    "method": "POST",  # GET | POST | ...
    # 'body': {'query': '...'},          # dict/list -> sent as JSON; str -> sent as-is (e.g. SOAP XML)
    # 'extra_headers': {'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': ''},
    # 'query_params': {'limit': 10},
    # 'alpaca_subject': 'hiredscore',    # defaults to 'hiredscore'
    # 'alpaca_tenant': 'super',          # defaults to wd_tenant
    # 'timeout_sec': 30,
    # 'verify_tls': True,
    # 'max_logged_body_chars': 5000,
}

hs_export_client = get_hs_export_client(
    environment, account_id, integration_type, integration_name
)
result = hs_export_client.send_egress_proxy_request_test(params)
print(result)  # <-- prints the task id used to find logs
```

### Request-type examples for `api_path` / `body` (tenant `super`)

| API type | `method` | `api_path` | `body` |
|----------|----------|-----------|--------|
| SOAP (public WWS) | POST | `/ccx/service/<tenant>/Human_Resources/v33.0` | SOAP XML string (Alpaca replaces WS-Security) |
| WQL | POST | `/ccx/internalapi/wqlInternal/v1/<tenant>/data` | `{'query': 'SELECT ... FROM ...'}` |
| Graph API | POST | `/graphql/v1/<tenant>` | `{'query': '...', 'variables': {...}}` |
| REST (internal) | GET | `/ccx/internalapi/hrrecruiting/v1/<tenant>/jobApplicationPackages/<id>` | — |

---

## Troubleshooting

| Symptom | Cause / fix |
|---------|-------------|
| `403 ACCESS_REFUSED` on dispatch | Dispatching to a dev broker from laptop — use Mode B (local worker) instead |
| `ConnectTimeout` to `egress-proxy.*.preprod` | Use the `envoy-egress-proxy.*` host for preprod pods |
| `RemoteDisconnected` / `Connection aborted` during mint | dovah port-forward is down or pod rotated — restart it (Mode B, B2) |
| Task name not registered | Worker isn't on the `egress-proxy-request-tester` branch |
| GraphQL `S39/S40/S41 ... inaccessible` | Workday security-domain grants needed (data source / filter / field) — not an egress/auth issue |
| `... isn't valid in WQL` (`idGraphQL`, `descriptorGraphQL`) | WQL-backed data source doesn't expose that field/filter; use real report columns |
