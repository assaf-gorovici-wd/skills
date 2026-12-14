---
name: integration-activate-workers
description: Start local Celery workers (hs_export, squid, hs_workflows) for the integration repo with correct environment variables and prerequisites. Use when the user wants to run integration workers locally, activate celery workers, test the export-adapt-workflow pipeline end-to-end, or debug integration tasks.
---

# Activate Integration Workers

Start the three-stage Celery worker chain locally in the `integration` repo so you can run the export-adapt-workflow pipeline end-to-end against a production ATS while writing to a local database.

## When to Use

- User asks to start / activate / bring up integration workers
- User wants to test an export or adaptation flow locally
- User needs to debug a task processing chain (hs_export -> squid -> hs_workflows)

---

## Prerequisites

Before starting workers, verify these services are running locally:

| Service | Default address | How to check |
|---------|----------------|--------------|
| RabbitMQ | `localhost:5672` | `rabbitmqctl status` or management UI at `localhost:15672` |
| MongoDB | `localhost:27017` | `mongosh --eval "db.runCommand({ping:1})"` |
| Redis | `localhost:6379` | `redis-cli ping` |

Additionally:

- **AWS CLI** configured with the chosen profile that has Secrets Manager access (`aws sts get-caller-identity --profile {aws_profile}`)
- The **integration `.venv`** must exist at the integration repo root. Check with: `ls <integration_repo>/.venv/bin/python`. If missing, create it with `cd <integration_repo> && make install` (or per the repo's setup instructions)
- The MongoDB **database** for the target account must already exist (collections are auto-created on first write, but databases are not). The database name is `{account_id}_local` (e.g. `hiredscore_wd_local`). Locally, both the applicative and raw connections use the same database (in production they use separate connections). Check with:

```bash
mongosh --quiet --eval "db.adminCommand('listDatabases').databases.map(d=>d.name).filter(n=>n.includes('{account_id}_local'))"
```

If the database doesn't exist, create it:

```bash
mongosh --quiet --eval "db.getSiblingDB('{account_id}_local').createCollection('_init')"
```

---

## Gather Parameters

Before starting, collect from the user:

| Parameter | Example | Required |
|-----------|---------|----------|
| `account_id` | `williams`, `hiredscore_wd` | Yes |
| `integration_type` | `ats`, `vms`, `crm` | Only for hs_export |
| `integration_name` | `workday`, `vndly`, `smartrecruiters` | Only for hs_export |
| `integration_environment` | `production`, `preprod` | Yes — which remote environment to connect to for ATS APIs |
| `cell` | `0001`, `0002` | Yes — cell identifier for the target environment |
| `aws_profile` | `default`, `dev-dplane`, `preprod`, `production` | Yes — AWS profile for Secrets Manager access |

---

## Environment Variables

All three workers share the same environment block:

```bash
AWS_PROFILE={aws_profile}
HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True
HIREDSCORE_INTEGRATION_ENVIRONMENT={integration_environment}
HIREDSCORE_ENVIRONMENT=local
HIREDSCORE_CELL={cell}
```

| Variable | Purpose |
|----------|---------|
| `AWS_PROFILE={aws_profile}` | AWS profile for Secrets Manager access. Must match the environment where secrets are stored (`default`, `dev-dplane`, `preprod`, or `production`) |
| `HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True` | **Critical** — enables config-resolver to resolve `_sm` suffixed keys from AWS. Without it, API credentials are `None` and connectors fail with `ConnectorWrongQueryFormatException` |
| `HIREDSCORE_INTEGRATION_ENVIRONMENT={integration_environment}` | Which remote environment to connect to for ATS APIs (e.g. `production`, `preprod`) |
| `HIREDSCORE_ENVIRONMENT=local` | Writes to local MongoDB (not production) |
| `HIREDSCORE_CELL={cell}` | Cell identifier (e.g. `0001`, `0002`) |

---

## Quorum Queues (Local)

Production RabbitMQ brokers run **quorum** queues. Older gimme declared **classic** queues by default, so a local RabbitMQ only showed classic queues (this is why quorum queues were "missing" for accounts like MSD). The behavior differs by gimme version — check which one you're on.

### On the cleaned-up gimme (quorum is automatic — preferred)

gimme master already merged the always-quorum cleanup (PR #5640, HSDEV-47108). On that gimme, worker init **unconditionally declares quorum queues** — there is nothing to configure. When on this gimme:

- **Do not** pass `queue_mode` and **do not** import `QueueMode` — the enum was removed and the argument is deprecated and ignored (it only warns if passed).
- `get_celery_client` (use `get_celery_topic_client`) and `CLIENTS_MAPPING` were also removed.

```python
app = get_celery_worker(
    ...,
    broker_type=BrokerType.INTEGRATION_BROKER,
    **get_topic_kwargs(...),
)
```

### On the older (pre-cleanup) gimme

If you're pinned to a gimme that predates the cleanup (still exposes `QueueMode`), local workers default to classic. To match production, pass `queue_mode=QueueMode.QUORUM` explicitly in all three entrypoints (`hs_export_worker.py`, `squid_worker.py`, `hs_workflows_worker.py`):

```python
from hs_gimme.hs_celery.utils import QueueMode

app = get_celery_worker(
    ...,
    broker_type=BrokerType.INTEGRATION_BROKER,
    queue_mode=QueueMode.QUORUM,
    **get_topic_kwargs(...),
)
```

### gimme bump caveat

The cleanup is a **breaking change**. Do **not** bump gimme to master until the consuming repos are cleaned up, or workers crash at import:

- `integration` — worker entrypoints still `from hs_gimme.hs_celery.utils import QueueMode` → `ImportError` (enum removed).
- `davay` — still imports `CLIENTS_MAPPING` → `ImportError`.
- `purging_service` — still imports `get_celery_client` → `ImportError`.

Once those repos drop the removed imports (and the explicit `queue_mode` argument), they can bump gimme and rely on automatic quorum queues.

### RabbitMQ 4.3+ (Homebrew) compatibility

On RabbitMQ 4.3+ (e.g. installed via Homebrew), Celery's queue declarations may require enabling a deprecated feature. Add this to `/opt/homebrew/etc/rabbitmq/rabbitmq.conf`:

```
deprecated_features.permit.transient_nonexcl_queues = true
```

then restart the broker with `brew services restart rabbitmq`.

### Verifying quorum queues

After the workers start, open the RabbitMQ management UI at `localhost:15672`, go to **Queues**, and filter by **Type = quorum** (or search for the `*_quorum` suffix). You should see the account's queues listed as quorum rather than classic.

---

## Start Workers

Open three separate terminals in the `integration` repo root. Set `block_until_ms: 0` when using the Shell tool — workers are long-running.

### Terminal 1 — hs_export_worker

```bash
AWS_PROFILE={aws_profile} HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT={integration_environment} HIREDSCORE_ENVIRONMENT=local \
  HIREDSCORE_CELL={cell} \
  .venv/bin/python hs_export_worker.py {account_id} {integration_type} {integration_name}
```

### Terminal 2 — squid_worker

```bash
AWS_PROFILE={aws_profile} HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT={integration_environment} HIREDSCORE_ENVIRONMENT=local \
  HIREDSCORE_CELL={cell} \
  .venv/bin/python squid_worker.py {account_id}
```

### Terminal 3 — hs_workflows_worker

```bash
AWS_PROFILE={aws_profile} HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True \
  HIREDSCORE_INTEGRATION_ENVIRONMENT={integration_environment} HIREDSCORE_ENVIRONMENT=local \
  HIREDSCORE_CELL={cell} \
  .venv/bin/python hs_workflows_worker.py {account_id}
```

### Verification

After each worker starts, look for Celery's `celery@... ready` log line in the terminal output. If a worker fails at startup, check:

1. **`A node named ... is already using this process mailbox`** — kill stale worker processes first
2. **`ConnectorWrongQueryFormatException`** — missing `HIREDSCORE_ACCOUNTS_SECRETS_RESOLVER=True`, or wrong `AWS_PROFILE` (secrets not found in that AWS account)
3. **`MongoDBDoesntExistException`** — the target MongoDB database doesn't exist yet; create it manually

---

## Killing Workers

Workers spawn a parent shell process and a child Celery process. Kill both:

```bash
ps aux | grep -E "(hs_export_worker|squid_worker|hs_workflows_worker)" | grep -v grep
kill <parent_pid> <child_pid>
```

---

## Important Notes

- Workers **cache configs at startup**. After changing adaptation configs in HSAccountSettings or gimme code, restart the worker.
- The squid worker resolves adaptation configs based on `HIREDSCORE_ENVIRONMENT` (not `HIREDSCORE_INTEGRATION_ENVIRONMENT`). With `HIREDSCORE_ENVIRONMENT=local`, only configs under `adaptation_config/local/...` are loaded. Account-specific configs that only exist under `adaptation_config/production/...` will not apply — copy them to the `local` path for testing.
- `gimme` should be installed as editable in the integration venv so code changes are picked up on worker restart.
