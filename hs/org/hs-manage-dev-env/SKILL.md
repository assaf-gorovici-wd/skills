---
name: hs-manage-dev-env
description: Create, redeploy, and delete HiredScore development environments via the Dev Env API (FastAPI + ArgoCD). Use when the user wants to spin up a dev env, deploy a service branch, configure databases or message brokers, authenticate to an env, or troubleshoot dev env issues.
---

## Tracking

<!-- hs-claude-telemetry:start -->
<!-- hs-claude-telemetry:end -->

# Dev Env Manager

Dev Env is a FastAPI-based API that creates isolated development environments backed by ArgoCD. Each environment is an Argo Application; services not deployed in the env fall back to their QA counterparts.

**Key constraint:** You must trigger a build first (`[build]` in your commit message) and wait for Argo Workflows to finish before deploying an env with your change.

**Links:**
- Swagger UI — `https://dev-env.omcomcom.com/docs`
- GitHub: [HiredScore/dev-env](https://github.com/HiredScore/dev-env) | [HiredScore/gitops/tree/master/dev-env](https://github.com/HiredScore/gitops/tree/master/dev-env)

---

## Workflow

Always use the scripts in `scripts/` — do not construct raw `curl` or `httpx` calls manually.

### 1. Gather requirements from the user

Ask for:
- **Env name** — lowercase, hyphens, 2–24 chars (e.g. `my-feature`)
- **Notification** — email address (`you@workday.com`) **or** Slack channel/username (`slack_channel_id`); exactly one required
- **Services** — which services and which branch/tag to deploy (omitted services fall back to QA)
- **Databases** — `mongodb`, `postgresql`, `opensearch`, `redisMaster` (optional)
- **Message brokers** — `rabbitmq` (optional)
- **TTL** — default `4h`; accepts `30m`, `8h`, `1d`, etc.
- **Base env** — default `production-qa`

### 2. Build the JSON body

Construct the body according to the schema below, referencing [references/examples.md](references/examples.md) for the right patterns. Write it to a temp file (e.g. `/tmp/env.json`).

### 3. Run the script

```bash
# Create
uv run python scripts/create_env.py --file /tmp/env.json

# Redeploy
uv run python scripts/restart_env.py --name <env-name>

# Delete
uv run python scripts/delete_env.py --name <env-name>
```

Show the output to the user. If creation succeeds, share the `appUrl` and any `mongodbUrl` from the response.

---

## Full POST Body Schema

```json
{
  "name": "<env-name>",
  "email": "<your-email>",
  "slack_channel_id": "<channel-or-username>",
  "baseEnv": "production-qa",
  "branch": "master",
  "ttl": "4h",
  "services": [
    {
      "name": "<service-name>",
      "replicaCount": 1,
      "metrics": false,
      "containers": [
        {
          "name": "<container-name>",
          "image": { "repository": "<repo>", "tag": "<tag>" },
          "env": { "<var-name>": "<var-value>" }
        }
      ],
      "initContainers": [
        {
          "name": "<init-container-name>",
          "image": { "repository": "<repo>", "tag": "<tag>" },
          "env": { "<var-name>": "<var-value>" }
        }
      ]
    }
  ],
  "nonHttpServices": [],
  "messageBrokers": [
    { "name": "<name>" }
  ],
  "databases": [
    {
      "name": "<name>",
      "externalAccess": false,
      "persistence": { "size": "8Gi", "storageClass": "gp3" }
    }
  ]
}
```

**Field notes:**
- `email` and `slack_channel_id` are mutually exclusive — provide exactly one
- `services` = HTTP services (alias for `httpServices`); `nonHttpServices` for non-HTTP
- `replicaCount` — integer, 1–10
- `appUrl` and `mongodbUrl` appear in the **response only**, never in the request body
- `ttl` pattern: `^[0-9]{1,2}[dhm]$` (e.g. `4h`, `30m`, `1d`)

---

## Supported Resources

**Services (HTTP — use `services`):**
`accountSettings`, `apiHub`, `applicationService`, `appApi`, `calamari`, `companyDbApi`, `configurationApiFactory`, `dataAccessService`, `intelService`, `outreachWorker`, `pipelineDispatcherWorker`, `pipelineMongoSyncWorker`, `pipelinePostgresWorker`, `professionsNdService`, `professionsService`, `recommendationsApi`, `reqService`, `rpaWorker`, `screenit` (with sub-containers `hrmHub`), `skillsService`, `structuredFileParser`, `teamit`, `teamsApiService`, `teamsBotApp`, `teamsTemplate`, `typeahead`

**Databases:** `mongodb` (supports `externalAccess: true`), `opensearch`, `postgresql`, `redisMaster`

**Message brokers:** `rabbitmq`

**Services with Ingress** (no port-forward needed): `screenit`, `teamit`, `configurationApiFactory`

### Special: `purgingService`

`purgingService` has hard constraints — the script will error if they are not met:
- `baseEnv` must be `production-qa`
- All four databases required: `mongodb`, `postgresql`, `opensearch`, `redisMaster`
- Message broker required: `rabbitmq`

---

## Authentication

**Screenit** — URL returned in `appUrl` (`<env-name>.dev-env.omcomcom.com`).

**Production QA** (`baseEnv: production-qa`) — use `hsbot /login` with URL Override in JB cave.

**Preprod / Production** — the `dev-env.omcomcom.com` domain differs from `hiredscore.com`, so the regular hsbot cookie won't work. Get a JB cave link from a dedicated instance:

```bash
# Preprod
curl --location 'https://employee-login-preprod-dev.omcomcom.com/token' \
  --header 'Content-Type: application/json' \
  --data-raw '{"email": "<your-email>"}'

# Production
curl --location 'https://employee-login-dev.omcomcom.com/token' \
  --header 'Content-Type: application/json' \
  --data-raw '{"email": "<your-email>"}'
```

Use the returned URL with the URL Override, same as Production QA.

---

## Accessing Internal Services (Port-Forward)

Only `screenit`, `teamit`, and `configurationApiFactory` have an Ingress. All other services require `kubectl port-forward`.

**Setup (one-time):**
1. Request access in Apono: `services qa → clusters → edit`
2. `brew install kubectx kubens`
3. `aws-login` → choose `onelogin-k8s-admin-for-apono (Account 749425658711)`
4. `kubectx arn:aws:eks:us-east-1:749425658711:cluster/services-qa`
5. `kubens <dev-env-name>`
6. `kubectl get service` — list available services

**Port-forward:**
```bash
kubectl port-forward service/<service-name> 8001:<service-port>
# jobs -l          — list active port-forwards
# kill %<index>    — stop a port-forward
```

**RabbitMQ:**
```bash
kubectl port-forward service/rabbitmq 15672:15672
# http://localhost:15672/ — credentials in its k8s secret
```

**MongoDB:**
```bash
kubectl port-forward service/mongodb 27017:27017
# mongodb://localhost:27017/ — credentials in its k8s secret
# Tip: use externalAccess: true to skip port-forward entirely
```

---

## Troubleshooting

See [references/troubleshooting.md](references/troubleshooting.md) for the full error reference.

| Error | Fix |
|-------|-----|
| `imageTag: '<tag>' does not exist` | Trigger a build (`[build]` in commit) and wait for it to finish |
| `repository does not exist` | Check the repository name in the image registry |
| `Value error, duplicate container name` | Each `containers`/`initContainers` entry must have a unique name |
| `400 Bad Request` from ArgoCD | An env with that name already exists — delete it first or choose a different name |
| `JSON decode error` | Request body is not valid JSON |
| `Extra inputs are not permitted` | Request body has fields not in the schema |
| `Either 'email' or 'slack_channel_id' must be provided` | Add one of the two notification fields |
| `Only one of 'email' or 'slack_channel_id' should be provided` | Remove one — they are mutually exclusive |

**To add a new service:** open an OPS ticket.
