# Scan environments and regions

## Default scope (full shift scan)

Unless the user narrows scope, scan **all four** Groundcover backends in this order:

| Order | `X-Backend-Id` | Environment | Region |
|-------|----------------|-------------|--------|
| 1 | `prod-us-east-1` | production | us |
| 2 | `preprod-us-east-1` | preprod | us |
| 3 | `prod-eu-central-1` | production | eu |
| 4 | `preprod-eu-central-1` | preprod | eu |

Each backend is a **separate** Groundcover query pass. Issues from different backends are **not** merged into one row — the same account can appear twice (e.g. `boston` in US preprod and EU production) with different `region` / `env` and separate fingerprints.

## Narrowing scope (optional)

Use **AskQuestion** only when the user wants a subset:

| Option | Backends to scan |
|--------|------------------|
| **All (default)** | All four rows above |
| **Production only** | `prod-us-east-1`, `prod-eu-central-1` |
| **Preprod only** | `preprod-us-east-1`, `preprod-eu-central-1` |
| **US only** | `prod-us-east-1`, `preprod-us-east-1` |
| **EU only** | `prod-eu-central-1`, `preprod-eu-central-1` |
| **Single backend** | One of the four IDs (user picks) |

If the user does not specify, run **All** without asking.

## Backend switching

For each backend in the scan list:

1. Switch Groundcover `X-Backend-Id` to the target backend (use workspace backend-switch scripts; never hand-edit `~/.cursor/mcp.json`), verify connectivity, run queries, then continue to the next backend (release the backend lock only after **all** backends in scope are done).
2. Tag every issue row with:
   - `backend`: e.g. `prod-us-east-1`
   - `env`: `production` or `preprod` (from table)
   - `region`: `us` or `eu` (from table)
3. Record which backends completed in the canvas header (e.g. `Backends: prod-us-east-1, preprod-us-east-1, prod-eu-central-1, preprod-eu-central-1`).

## Namespace patterns

Integration namespaces encode **environment** in the suffix, not region (region comes from which backend you queried):

| Pattern | `env` |
|---------|-------|
| `integration-{account}-production` | production |
| `integration-{account}-production-bg` | production |
| `integration-{account}-preprod` | preprod |
| `integration-{account}-preprod-bg` | preprod |

**Account extraction:** segment between `integration-` and `-production` / `-preprod` (strip `-bg` if present).

## Merged report rules

- **Sort** combined issues: severity (Critical → Low), then `env` (production before preprod), then `region` (us before eu), then error count descending.
- **Summary stats** on the canvas: totals across **all** scanned backends; optional per-backend counts in handoff notes.
- **Healthy accounts:** note per backend if useful (“no errors in EU preprod for any account”).

## Time window

Same `period` (e.g. `PT24H`) applies to **every** backend in the scan list.
