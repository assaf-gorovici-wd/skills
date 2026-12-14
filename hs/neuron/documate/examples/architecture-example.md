# Example: ARCHITECTURE.md — Application Service (Condensed)

This shows the key structural patterns of a well-written ARCHITECTURE.md.
Sourced from `application_service/ARCHITECTURE.md`.

---

# ARCHITECTURE.md — Application Service

> Last reviewed: 2026-02-14
> Owner: Brain team / @HiredScore/HSDataScience

## System Overview

`application_service` is a Python/Flask web service that enriches candidate data
(job applications, CRM candidates, and employees) with derived features such as
skills extraction, experience normalization, company matching, distance calculations,
and profession classification. It serves as the enrichment layer between raw ATS/HCM
data and downstream scoring/grading services.

The service uses a **DAG-based enrichment pipeline** where enrichers are organized as
a directed acyclic graph, executed in topological order with multithreaded parallelism.

## Component Diagram

```mermaid
graph TB
    subgraph clients [Callers]
        Brain[Brain / Grading]
        OtherSvc[Other Internal Services]
    end

    subgraph appService [application_service - Flask/Gunicorn]
        Controllers[Controllers]
        AppProcessor[ApplicationProcessor]
        DAG[MultithreadingTopologicalGraph]
    end

    subgraph enrichers [Enrichers]
        SamuraiJSON[SamuraiJsonEnricher]
        DistEnricher[Distance Enrichers]
        CompanyEnricher[Company Enrichers]
    end

    subgraph external [External Services]
        MongoDB[(MongoDB)]
        DynamoDB[(DynamoDB)]
        SkillsSvc[Skills Service]
    end

    Brain --> Controllers
    Controllers --> AppProcessor
    AppProcessor --> DAG
    DAG --> SamuraiJSON
    DAG --> DistEnricher
    DAG --> CompanyEnricher
    SamuraiJSON --> MongoDB
    CompanyEnricher --> SkillsSvc
```

## Package Layering

Dependency flows **top-down only** — lower layers must not import from higher layers.

```
application_service/          (Flask controllers — HTTP layer)
    |
    v
application_processor/        (Core enrichment logic)
    hs_application_processor/
        application_processor.py        (Orchestrator)
        application_processor_factory.py (Wiring / DI)
        topology/                        (DAG execution engine)
        enrichers/                       (Enricher implementations)
        enricher_cache_manager/          (DynamoDB cache)
    |
    v
application_service_client/   (HTTP client for other services)
```

**Rules:**
- Controllers import from `hs_application_processor` but never vice versa.
- `topology/` is a generic execution engine; enricher-specific logic stays in `enrichers/`.
- `application_service_client/` has no dependency on service internals.

## Key Runtime Components

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Web server | Flask + Gunicorn | HTTP API serving |
| Enrichment engine | Custom DAG + threading | Topological execution with 3 consumer threads |
| Primary data store | MongoDB | Shared data via `hs_gimme` facade |
| Cache (enrichers) | DynamoDB | Checksum-based enricher result caching |
| Observability | REPORTER (StatsD), OpenTelemetry | Metrics, distributed tracing |

## Where to Change What

| Domain | Directory / File |
|--------|-----------------|
| HTTP routes | `application_service/application_service/controllers/` |
| Enricher wiring | `application_processor/hs_application_processor/application_processor_factory.py` |
| DAG engine | `application_processor/hs_application_processor/topology/` |
| Individual enrichers | `application_processor/hs_application_processor/enrichers/` |
| Tests | `tests/application_service/`, `tests/application_processor/` |
| CI | `.circleci/config.yml` |
| Docker | `Dockerfile` |
| Dependencies | `pyproject.toml` |
