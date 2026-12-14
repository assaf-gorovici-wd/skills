# Issue Classification Rules

## Severity matrix

Severity is assigned based on the **worst matching criterion** — if an issue matches both Medium and High, assign High.

### Critical

All of the following warrant immediate action:

| Criterion | Threshold |
|-----------|-----------|
| Error rate | >= 50% of tasks failing for a client on any service |
| Total failures | > 100 in the scan window |
| Complete outage | All tasks for a client are failing (0% success) |
| Multiple services | 3+ services (hs_export, squid, hs_workflows, ats_actions) failing for same client |
| Data loss risk | Errors in hs_workflows suggesting entities not being persisted |

### High

| Criterion | Threshold |
|-----------|-----------|
| Error rate | 20–49% |
| Total failures | 50–100 in the scan window |
| Multi-entity | Persistent failures across 2+ entity types (req + application, etc.) |
| Cascading | hs_export failures causing downstream squid/workflow failures |
| Duration | Persistent errors spanning > 6 hours |

### Medium

| Criterion | Threshold |
|-----------|-----------|
| Error rate | 5–19% |
| Total failures | 10–50 in the scan window |
| Single entity | Persistent failures on one entity type only |
| Intermittent | Errors recurring but not continuous (gaps of > 1h between bursts) |

### Low

| Criterion | Threshold |
|-----------|-----------|
| Error rate | < 5% |
| Total failures | < 10 in the scan window |
| Sporadic | Isolated burst, < 30 min window, no recurrence |
| Known transient | Matches known transient patterns (see below) |

## Issue categories

### Connector Error

Source system API failures. Identify by:

- HTTP status codes in error messages (401, 403, 404, 429, 500, 502, 503)
- Timeout exceptions (`TimeoutError`, `ConnectTimeoutError`, `ReadTimeout`)
- Connection errors (`ConnectionError`, `ConnectionRefusedError`)
- Auth failures (`AuthenticationError`, `InvalidCredentials`, `ConnectorWrongQueryFormatException`)
- SOAP faults (`SoapFault`, `WSDLError`)
- Common in `hs_export` workers

### Adaptation Error

Squid parsing/normalization failures. Identify by:

- `KeyError`, `TypeError`, `AttributeError` in squid worker logs
- `ValidationError` during entity conversion
- `AdaptationError`, `ParsingError` exception types
- Missing field references in adaptation config paths
- `$multi_adapter` failures (e.g. `single_entity_as_dict` issues)
- Common in `squid` workers

### Workflow Error

hs_workflows processing failures. Identify by:

- Business logic exceptions in workflow execution
- State machine transition errors
- Downstream service call failures (from within workflows)
- `WorkflowExecutionError`, `WorkflowStepError`
- Common in `hs_workflows` workers

### Infrastructure

Platform-level issues. Identify by:

- `OOMKilled` events in K8s
- Pod restart/crash loop events
- `ConnectionRefusedError` to Redis, RabbitMQ, or MongoDB
- `MongoServerSelectionTimeoutError`, `ServerSelectionTimeoutError`
- `redis.exceptions.ConnectionError`
- `amqp.exceptions.ConnectionForced`
- Memory or CPU resource exhaustion
- Cross-service — can appear in any worker

### Data Quality

Bad data from source systems. Identify by:

- `UnicodeDecodeError`, `UnicodeEncodeError`
- `JSONDecodeError` on source payloads
- Null/None where required fields expected
- Schema validation failures on raw entity data
- Unexpected data types or formats
- Usually in `hs_export` or `squid` workers

### Rate Limit

API throttling. Identify by:

- HTTP 429 status codes
- `RateLimitError`, `ThrottlingException`
- "Too Many Requests" in error messages
- Backoff/retry patterns in logs
- Specific to `hs_export` workers

### Configuration

Missing or invalid configs. Identify by:

- `ConfigNotFoundError`, `ConfigurationError`
- Adaptation config resolution failures
- Missing account settings
- Feature flag issues
- Usually surfaced during worker startup or first task for an account

### Unknown

Cannot categorize from available log data. Apply when:

- Error message is truncated and unrecognizable
- Exception type is generic (`Exception`, `RuntimeError`) without clear context
- Log content is too vague to classify

## Sporadic vs persistent detection

### Sporadic indicators

An issue is **sporadic** when ALL of:

1. **Low occurrence count** — fewer than 5% of total tasks in the window
2. **Short time span** — all errors within a 30-minute window
3. **Few affected tasks** — 1–2 unique task executions
4. **No recurrence** — single burst, then healthy operation resumed
5. **Matches known transient patterns** (optional — strengthens classification)

### Persistent indicators

An issue is **persistent** when ANY of:

1. **High occurrence count** — 5% or more of total tasks in the window
2. **Long time span** — errors spread across more than 2 hours
3. **Multiple affected tasks** — 3+ unique task executions with same error
4. **Recurring pattern** — multiple bursts separated by healthy intervals
5. **Still active** — errors seen within last 30 minutes of the scan window

### Known transient patterns

These errors are commonly transient and self-resolving:

| Pattern | Typical cause |
|---------|---------------|
| Single `ConnectionError` followed by success | Network blip |
| `MongoServerSelectionTimeoutError` (1–2 occurrences) | MongoDB primary election |
| HTTP 503 from source system (single occurrence) | Source system maintenance window |
| `CeleryBeatError` on startup | Worker restart race condition |
| `RedisConnectionError` (isolated) | Redis failover |

These are **not** transient even if low count:

| Pattern | Why it's not transient |
|---------|----------------------|
| `ConnectorWrongQueryFormatException` | Config/credential issue — won't self-resolve |
| `AuthenticationError` | Credential rotation needed — won't self-resolve |
| `OOMKilled` event | Resource limits need adjustment |
| Repeated `KeyError` in adaptation | Adaptation config or source schema changed |

## Investigation decision tree

```
Is severity Critical or High?
├── Yes → INVESTIGATE (immediate action required)
└── No → Is it persistent?
    ├── Yes → Is severity Medium?
    │   ├── Yes → INVESTIGATE (user may create tracking ticket on demand)
    │   └── No (Low) → Has this pattern appeared in previous shifts?
    │       ├── Yes → INVESTIGATE (recurring low-grade issue)
    │       └── No → MONITOR (note in report, no ticket)
    └── No (sporadic) → Is severity Medium?
        ├── Yes → MONITOR (note in report, revisit if recurs)
        └── No (Low) → NO ACTION (awareness only)
```

Output values for the "Investigate?" column:

| Value | Meaning |
|-------|---------|
| **Yes** | High priority for the shift; user may create an HSDLV ticket on demand |
| **Monitor** | Note in report, flag for next shift to check recurrence |
| **No** | Awareness only, no action needed |

Jira tickets are **not** created automatically. See [jira-tickets.md](jira-tickets.md) for fingerprint, dedup search, and on-demand creation (`projectKey` **HSDLV**, board **15094**).
