---
name: hs-generate-endpoints
description: Generate a PDF listing all client-specific URL endpoints (Integration Endpoints, SSO Entity ID/SP/ACS/Logout, and optionally HM<>TA) for both Staging and Production, saved by default to ~/Downloads/<client-name>-url-endpoints.pdf. Takes a client name as input. Use when onboarding a new client and you need to hand off SSO/integration directions, or whenever asked to generate, create, or export a client's URL endpoints as a PDF.
---

## Invocation format

```
/hs-generate-endpoints <client_name>
```

- `<client_name>` — required. The client's account name (used as both `account_id` and `account_actual_name`, e.g. `neurocrine`).

## When to use

Use this skill when:
- Onboarding a new client and you need a document of all their URL endpoints (integration events, SSO, HM<>TA) instead of manually copying URLs into onboarding directions.
- Asked to regenerate or export a client's endpoints PDF.

## What it does

1. Asks the user: **"Does `<client_name>` have HM<>TA integration enabled?"** (yes/no). Determines whether the HM<>TA row is included — do not assume; always ask.
2. Runs the generator script (see **How to run**).
3. Reports the saved PDF path back to the user.

The PDF title uses the client's full company name (e.g. "Neurocrine Biosciences, Inc." for `neurocrine`), not the account slug — see **Company name** below.

The PDF has two top-level sections, **Staging (impl)** and **Production**, each split into subsections rendered as tables:
- **Integration Endpoints** — Integration events endpoint
- **SSO Endpoints** — Entity ID, SP (Entity ID's base URL, without the `saml_sp/...` suffix), Acs, Logout
- **HM<>TA Endpoints** — Hm<>ta (only if requested in step 1)

### Company name

The title is read from `company_name` in `HSAccountSettings/account_settings/all_environments/<client_name>/config.yml` (no live API equivalent was found). Falls back to the raw `client_name` if the file, the local clone, or the field itself is missing — e.g. for self-service clients or when `HSAccountSettings` isn't cloned locally. This lookup only affects the title; it never blocks PDF generation.

### Footer

Every page has a footer matching HiredScore's standard Workday-branded document footer: the Workday logo (bottom-left, `assets/wday_logo_TM_primary-RGB.png`) and "Workday Confidential" (centered, gray). No page number.

### Styling

All body text (title, section/subsection headers, table content) renders in `#0f2e66` navy blue. The footer's "Workday Confidential" stays gray, independent of this.

### Cell vs. legacy URL pattern

Which URL pattern applies is **not static** — it depends on the client's live `cell_id`:
- `cell_id` present and not `'0000'` → **cell** pattern, per-client subdomain (e.g. `https://neurocrine.integration-api.preprod.hiredscore.com/...`)
- `cell_id` absent or `'0000'` → **legacy** pattern, shared domain (e.g. `https://integrationapi-preprod.hiredscore.com/...`)

`cell_id` is fetched live per environment from the account-settings service (`account-settings-<env>.omcomcom.com/account-settings/account_cell/<client_name>`) — a plain unauthenticated HTTP call, no local repo clones or credentials needed. This works uniformly for both PS-onboarded and self-service clients since it's a live, database-backed service rather than git-committed config. If the client isn't found (empty response) or the service is unreachable, the script errors out clearly rather than guessing — generating a wrong URL pattern in a client-facing document is worse than failing loudly.

**Known limitation**: the rare `route` override (a client's URL subdomain differing from its account name — confirmed in only ~3 of 617 known accounts) is not resolved; `account_actual_name` always equals `client_name`.

"Staging (impl)" in the PDF label maps to the `preprod` environment.

### Output path collisions

If the target output path already exists, the script never overwrites it — it appends a sequence number before the extension (`neurocrine-url-endpoints.pdf` → `neurocrine-url-endpoints (1).pdf` → `(2).pdf`, ...), matching standard OS download-conflict naming. Applies to both the default `~/Downloads` path and an explicit `-o/--output`.

## How to run

```bash
uv pip install -r skills/ps-tic/hs-generate-endpoints/requirements.txt  # first time only

python3 ~/.claude/skills/hs-generate-endpoints/scripts/generate_endpoints_pdf.py <client_name> [--hmta] [-o OUTPUT_PATH]
```

- Pass `--hmta` only after the user confirmed HM<>TA integration is enabled for this client.
- `-o/--output` overrides the default `~/Downloads/<client_name>-url-endpoints.pdf`.
- Requires network access to `account-settings-preprod.omcomcom.com` / `account-settings-production.omcomcom.com` (internal HiredScore network).

## Troubleshooting

**"No module named 'fpdf'"** — run `uv pip install -r skills/ps-tic/hs-generate-endpoints/requirements.txt` (or the `pip install` fallback).

**"Error: Could not reach account-settings service..."** — check network/VPN access to the internal `omcomcom.com` domain.

**"Error: No cell_id found for client..."** — the client name doesn't exist in that environment's account-settings, or the environment hasn't been provisioned yet. Verify spelling and onboarding status before retrying.

## Requirements

- Python 3.10+
- `fpdf2` (see `requirements.txt`)
- Network access to the internal `account-settings-{preprod,production}.omcomcom.com` service
