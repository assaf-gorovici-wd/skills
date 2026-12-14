# Product context routes

Read this file for every `/hs-sdlc-autopilot <TICKET>` run. Routes connect a business-language Jira ticket to a product-context repository. Context repositories are read-only maps; their pointers identify the code repositories that a design may affect.

## Routing rules

1. Require an absolute, existing `$HSCODE` directory. Never infer repository locations from the invocation directory.
2. Match Jira metadata first: team/component/labels, parent initiative, and ownership fields. Use summary/description language only when metadata is absent or inconclusive.
3. Prefer the route with the most specific matching evidence. When more than one route remains credible, choose the strongest match without asking and record every candidate plus the rationale in `decisions.md`.
4. Stop as a missing prerequisite when no route is credible. Do not fall back to a broad `$HSCODE` search.
5. Resolve the checkout listed by the route and verify its `origin` URL after normalizing SSH/HTTPS GitHub forms and an optional `.git` suffix. Stop on a missing checkout or remote mismatch.
6. Never clone, fetch, pull, switch, commit, or write in a context repository. Read its agent guidance and follow relevant relative pointers only.
7. A pointed-to code repository must already exist below `$HSCODE` and its remote must match the pointer or repository identity. Stop and list every missing/ambiguous clone before drafting.

Record the selected route, matching Jira evidence, verified context remote, context commit, entrypoints read, and resolved code repositories in the design's Source and evidence section.

## Data Platform

Use this route for tickets owned by the Data team in the Platform group or whose business outcome belongs to Data Platform systems such as ingestion/sync, pipeline orchestration, purging/retention, or data access.

| Property | Value |
|---|---|
| Route id | `data-platform` |
| Checkout | `$HSCODE/data-platform-context` |
| Expected origin | `git@github.com:HiredScore/platform-data-context` |
| First entrypoint | `CLAUDE.md` |
| Product planning context | `projects/` and the group-level pointers named by `CLAUDE.md` |
| Technical context | Relevant files below `systems/owned/` |
| Code repositories | Follow the relative repository paths in the selected system document; do not preload every owned system |

Examples:

- Purging/retention work starts from `systems/owned/purging.md`, which may point to `purging_service` and `purging-api-service` as separate affected repositories.
- Ingestion/sync work starts from the relevant document below `systems/owned/pipeline/` and follows only the services named for that flow.

The context repository does not decide which code repository is primary. The internal `create-technical-design` action chooses exactly one primary based on ownership of the user-visible entrypoint or coordinating behavior, lists all secondary repositories, and documents the decision.
