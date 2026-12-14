---
name: env-tests
description: Run and understand environment tests for the gen-ai project. Use when the user asks to run env tests, smoke tests, or test against a live environment (dev, staging, prod).
---

End-to-end smoke tests that hit live deployed environments. They send real HTTP requests and wait for webhook callbacks to validate the full pipeline per service feature.

## Setup (one-time)

```bash
source app/.venv/bin/activate
cp environment_tests/.env.example environment_tests/.env
# Fill in HMAC secrets for the environments you want to test
```

Requires StrongDM login and per-environment HMAC secrets in `environment_tests/.env`.

## Running (from repo root, with venv activated)

```bash
# Test a single environment (all features)
python environment_tests/scripts/run_env_test.py --env dev

# Test specific features only
python environment_tests/scripts/run_env_test.py --env dev --features contextual_qa,contextual_refine

# Test multiple environments
python environment_tests/scripts/run_env_test.py --envs dev,dev2,dev3

# Optional payload overrides (single or multi-env)
python environment_tests/scripts/run_env_test.py --env dev --user-type employee
python environment_tests/scripts/run_env_test.py --env dev --company-id 3029
python environment_tests/scripts/run_env_test.py --env dev --features contextual_qa --audience-ids 63836,12345
python environment_tests/scripts/run_env_test.py --env dev --use-brand

# List available environments / features
python environment_tests/scripts/run_env_test.py --list-environments
python environment_tests/scripts/run_env_test.py --list-features
```

## Environments

- **Local**: `local` (20s timeout)
- **Dev**: `dev`, `dev2`, `dev3` (20s timeout)
- **Test**: `test`, `svt-test`, `automation-test` (20s timeout). For `automation-test`, set HMAC via `AUTOMATION_TEST_HMAC_SECRET`
- **Staging**: `lts-stg`, `paradox-stg`, `eu-stg`, `mchire-stg`, `fedex-stg`, `lowes-stg`
- **Production**: `paradox-prod`, `eu-prod`, `regis-prod`, `delta-prod`, `mchire-prod`, `fedex-prod`, `lowes-prod`, `advantage-prod`, `aramark-prod`, `darden-prod`, `lockheed-prod`, `sodexo-prod`, `impl-prod`, `perf-prod`

HTML reports are auto-generated to `environment_tests/reports/` and opened in the browser.

## Payload overrides (CLI)

| Flag | Default | Effect |
|------|---------|--------|
| `--user-type` | `candidate` | Sets `user_type` on the process-message payload (`employee` or `candidate`). |
| `--company-id` | (unset) | Overrides the company id embedded in the request payload (`init_data`); does not change the named environment’s static config in `settings.py`. |
| `--audience-ids` | (empty) | Comma-separated ints for contextual Q&A top-level `audience_ids` (e.g. `63836,12345`). |
| `--use-brand` | off | When set, `init_data.brand` includes the synthetic E.T Brand fixture; otherwise `init_data.brand` is `{}`. |

**Brand + contextual QA:** use the command below (documented with notes in `environment_tests/README.md`, section *Contextual QA: brand-related payloads*).

```bash
python environment_tests/scripts/run_env_test.py --envs test --features contextual_qa --audience-ids 54567 --company-id 696 --use-brand
```

## Adding a New Feature

1. Add a subclass of `GenAIFeature` under `environment_tests/core/features/` (see existing features for patterns).
2. Register it in `environment_tests/core/features/all_features.py`.
