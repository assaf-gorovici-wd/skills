# Pharos — official documentation (canonical)

Use these pages as the source of truth; IDs and URLs may change over time.

| Topic | URL |
|-------|-----|
| Pharos Ping Service (PPS) architecture | https://pharos.inday.io/docs/synthetic_monitoring/pps-architecture/ |
| Metrics data and query best practices | https://pharos.inday.io/docs/metrics/best-practices/ |
| Metrics APIs (endpoints, tiers, Mimir) | https://pharos.inday.io/docs/metrics/metrics_apis/ |
| Onboarding metrics from AWS (Venice, Route 53, `wd_*` labels, `remote_write`) | https://pharos.inday.io/docs/onboarding/metrics/aws_metrics/ |
| Metrics APIs — sample code (Auth JWT, clients) | https://pharos.inday.io/docs/metrics/code_snippet/ |
| Creating Grafana dashboards (UI) | https://pharos.inday.io/docs/metrics/creating-dashboards-via-ui/ |
| Namespace onboarding (AD groups, Grafana folders, `ownerships.yaml`) | https://pharos.inday.io/docs/onboarding/namespace_onboarding/ |

### Workday Confluence (internal)

| Topic | URL |
|-------|-----|
| Pharos Authentication Gateway Developer Guide (`/token`, JWT workflow, Venice matrix, onboarding) | https://confluence.workday.com/pages/viewpage.action?pageId=1798726174 |
| Auth Gateway JWT Token Supported Application Parameters (`env`, `app`, etc.) | https://confluence.workday.com/pages/viewpage.action?pageId=3047355139 |

Skill-side examples: [ingestion-labels-and-push.md](ingestion-labels-and-push.md), [pharos-auth-gateway-jwt.md](pharos-auth-gateway-jwt.md) (JWT from Auth Gateway), [prometheus-smoke-example.yml](prometheus-smoke-example.yml), [generate_remote_write_body.py](../scripts/generate_remote_write_body.py) (Snappy `WriteRequest` for `curl`).
