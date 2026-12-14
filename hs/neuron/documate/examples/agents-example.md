# Example: AGENTS.md — Application Service

This is a condensed reference showing the structure and tone of a well-written AGENTS.md.
Sourced from `application_service/AGENTS.md`.

---

# AGENTS.md — Application Service

> Last reviewed: 2026-02-14
> Owner: Brain team / @HiredScore/HSDataScience

Short map for coding agents. Start here, follow pointers to deeper docs.

## How to Navigate Docs

| What | Where |
|------|-------|
| System architecture, diagrams, layering | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Backend runtime, config, deployment | [docs/BACKEND.md](docs/BACKEND.md) |
| Design docs and core beliefs | [docs/DESIGN.md](docs/DESIGN.md) |
| Product context and business rules | [docs/PRODUCT_SENSE.md](docs/PRODUCT_SENSE.md) |
| Error handling, retries, observability | [docs/RELIABILITY.md](docs/RELIABILITY.md) |
| Security and threat model | [docs/SECURITY.md](docs/SECURITY.md) |
| Execution plans and templates | [docs/PLANS.md](docs/PLANS.md) |

## Where to Start

| Task | Start here |
|------|-----------|
| **Fix a bug** | Identify the failing enricher or controller in `application_service/` or `application_processor/`. Run `make test`. |
| **Add a new enricher** | Subclass `BaseEnricher` in `application_processor/hs_application_processor/enrichers/`. Register it in `application_processor_factory.py`. See [enricher-dag-topology.md](docs/design-docs/enricher-dag-topology.md). |
| **Add a new endpoint** | Add a controller in `application_service/application_service/controllers/`. Register it in `app.py` via `router(app, env)`. |
| **Run tests** | `make test` from repo root. Use `make test ARGS="-k test_name"` for specific tests. |
| **Understand deployment** | [docs/BACKEND.md](docs/BACKEND.md) — Flask/Gunicorn on ECS, Docker multi-stage build. |
| **Check CI** | `.circleci/config.yml` — build, lint (yamllint + flake8), safety, pytest. |

## Golden Rules

1. **Always subclass `BaseEnricher`** — implement `_enrich()`, `_update_result()`, `prepare_data()`, `get_prerequisites()`, `_get_type()`, and `_get_logical_version()`.
2. **Define `get_prerequisites()` correctly** — this determines DAG ordering.
3. **Register new enrichers in `ApplicationProcessorFactory`** — add them to the correct group.
4. **Add the enricher type to `EnrichTypes` enum** — every enricher must have an entry.
5. **Never skip `@REPORTER.duration()`** on new processing paths — observability is mandatory.
6. **Use `never_break_func` only for non-critical paths** — it silently swallows exceptions.
7. **Handle all four entity types** — Application, CrmCandidate, Employee, and account-data flows.
8. **Respect the threading model** — enricher code must be thread-safe; `prepare_data()` deep-copies input.
9. **LRU-cached processors are per `(account_id, call_external_services)`** — changes affect all subsequent requests.
10. **Run `make test` before submitting** — CI runs yamllint, flake8, safety, and pytest.
11. **Keep docs current** — every `docs/*.md` must contain `Last reviewed:` and `Owner:` headers.
