# Dev Env POST Body Examples

## Basic environment (master branch)

All services run from the master branch.

```json
{
  "name": "example-1-master",
  "email": "<your-email>",
  "services": [
    { "name": "screenit" },
    { "name": "dataAccessService" },
    { "name": "appApi" }
  ]
}
```

## Work on a service branch

`screenit` and `hrmHub` run from `DEV-11111-no-bugs`. `dataAccessService` is not deployed (falls back to QA).

```json
{
  "name": "service-example-2-branch",
  "email": "<your-email>",
  "services": [
    {
      "name": "screenit",
      "containers": [
        { "name": "nginx",    "image": { "repository": "screenit-nginx",  "tag": "DEV-11111-no-bugs" } },
        { "name": "screenit", "image": { "repository": "screenit-server", "tag": "DEV-11111-no-bugs" } }
      ],
      "initContainers": [
        { "name": "hrmHub", "image": { "repository": "hrm-hub-nginx", "tag": "DEV-11111-no-bugs" } }
      ]
    }
  ]
}
```

## Work with account settings branch

`screenit` uses `hsAccountSettings` from the `DEV-11111-no-bugs` branch.

```json
{
  "name": "service-example-3-account-settings-branch",
  "email": "<your-email>",
  "services": [
    {
      "name": "screenit",
      "initContainers": [
        { "name": "hsAccountSettings", "image": { "repository": "hs-account-settings", "tag": "DEV-11111-no-bugs" } }
      ]
    }
  ]
}
```

## Work with typeahead service

```json
{
  "name": "typeahead-service-dev-env-example",
  "email": "<your-email>",
  "baseEnv": "production-qa",
  "branch": "master",
  "ttl": "4h",
  "services": [
    {
      "name": "typeahead",
      "containers": [
        { "name": "typeahead", "image": { "repository": "k8s/typeahead", "tag": "<master/branch-name/commit-sha>" } }
      ]
    }
  ]
}
```

## Work with intel service

```json
{
  "name": "intel-service-example",
  "email": "<your-email>",
  "services": [
    {
      "name": "screenit",
      "containers": [
        { "name": "nginx",    "image": { "repository": "screenit-nginx",  "tag": "3bc934faebb025db406fa79a96117c7815420d48" } },
        { "name": "screenit", "image": { "repository": "screenit-server", "tag": "3bc934faebb025db406fa79a96117c7815420d48" } }
      ]
    },
    {
      "name": "intelService",
      "containers": [
        { "name": "intelService", "image": { "repository": "intel-service-server", "tag": "master" } },
        { "name": "nginx",        "image": { "repository": "intel-service-nginx",  "tag": "master" } }
      ]
    }
  ]
}
```

## Immutable tags (commit SHA)

Using a commit SHA prevents redeployment from pulling newer images.

```json
{
  "name": "service-example-4-immutable",
  "email": "<your-email>",
  "services": [
    {
      "name": "dataAccessService",
      "containers": [
        { "name": "dataAccessService", "image": { "repository": "data-access-service-tekton", "tag": "f944ab7283609256d176c511ccc66a5903e2f330" } }
      ]
    }
  ]
}
```

## Setting replica count

`dataAccessService` deployed from master with 2 replicas.

```json
{
  "name": "service-example-5-replicacount",
  "email": "<your-email>",
  "services": [
    { "name": "dataAccessService", "replicaCount": 2 }
  ]
}
```

## Setting environment variables

`screenit` deployed with a custom env var on the backend container.

```json
{
  "name": "service-example-6-env",
  "email": "<your-email>",
  "services": [
    {
      "name": "screenit",
      "containers": [
        { "name": "screenit", "env": { "FORCE_SKIP_CDN": "false" } }
      ]
    }
  ]
}
```

## Custom TTL (30 minutes)

```json
{
  "name": "service-example-7-ttl",
  "email": "<your-email>",
  "ttl": "30m",
  "services": [
    { "name": "screenit" }
  ]
}
```

## In-env message broker (RabbitMQ)

```json
{
  "name": "service-example-8-message-broker",
  "email": "<your-email>",
  "services": [
    { "name": "rpaWorker" }
  ],
  "messageBrokers": [
    { "name": "rabbitmq" }
  ]
}
```

## RPA with OpenTelemetry

```json
{
  "name": "service-example-otel",
  "email": "<your-email>",
  "baseEnv": "production-qa",
  "branch": "master",
  "ttl": "8h",
  "services": [
    {
      "name": "rpaWorker",
      "replicaCount": 2,
      "containers": [
        {
          "name": "rpaWorker",
          "image": { "repository": "rpa-worker", "tag": "<my-tag>" },
          "env": {
            "OTEL_PROTOCOL": "1",
            "OTEL_SERVICE_NAME": "rpa",
            "OTEL_EXPORTER_OTLP_PROTOCOL": "grpc",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "groundcover-sensor-alligator.groundcover-sensor.svc.cluster.local:4317",
            "OTEL_RESOURCE_ATTRIBUTES": "service.namespace=rpa-otel-test",
            "OTEL_EXPORTER_OTLP_INSECURE": "True",
            "OTEL_INSTRUMENTATION_ACTIVE": "1",
            "OTEL_CELERY_INSTRUMENT": "1",
            "OTEL_BACKEND_INSTRUMENTATION_ACTIVE": "1",
            "OTEL_REDIS_CLIENT_INSTRUMENT": "1",
            "OTEL_HTTP_REQUESTS_CLIENT_INSTRUMENT": "1",
            "OTEL_PYMONGO_CLIENT_INSTRUMENT": "1",
            "HIREDSCORE_ENVIRONMENT": "production_qa"
          }
        }
      ]
    }
  ]
}
```

## In-env database (PostgreSQL)

```json
{
  "name": "service-example-9-database",
  "email": "<your-email>",
  "services": [
    { "name": "outreachWorker" }
  ],
  "databases": [
    { "name": "postgresql" }
  ]
}
```

## MongoDB with external access

No `kubectl port-forward` needed. The API response includes a `mongodbUrl` connection string.

```json
{
  "name": "service-example-10-external-mongodb",
  "email": "<your-email>",
  "services": [
    { "name": "screenit" }
  ],
  "databases": [
    { "name": "mongodb", "externalAccess": true }
  ]
}
```

Response:
```json
{
  "mongodbUrl": "mongodb://dev-env:<password>@mongodb-<env-name>.dev-env.omcomcom.com:27017/"
}
```

## Enabling metrics

```json
{
  "name": "my-metrics-env",
  "email": "you@workday.com",
  "baseEnv": "production-qa",
  "branch": "master",
  "ttl": "1d",
  "services": [
    {
      "name": "accountSettings",
      "metrics": true,
      "containers": [
        { "name": "accountSettings", "image": { "repository": "account-settings-service", "tag": "HSDEV-39184-my-branch" } }
      ]
    }
  ]
}
```
