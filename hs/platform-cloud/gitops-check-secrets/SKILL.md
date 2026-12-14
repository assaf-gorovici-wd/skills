---
name: gitops-check-secrets
scope: platform-cloud
description: Validates AWS Secrets Manager secrets referenced in GitOps service values files. Checks that every secret exists across all regions, is not empty, and has a consistent format (txt or json). Use when verifying secrets in a gitops repo, auditing secret health, or before deploying a service that uses AWS Secrets Manager.
---

# GitOps Check Secrets

Validates that all AWS Secrets Manager secrets referenced in a service's `values.yaml` files exist, are non-empty, and share a consistent format across environments.

Run this **from inside the gitops repo**, within the service directory that contains per-environment folders with `values.yaml` files.

---

## Prerequisites

| Tool | Purpose |
|------|---------|
| `yq` (mikefarah) | Parse YAML values files |
| `jq` | Parse JSON responses |
| `aws` CLI | Fetch secrets from AWS Secrets Manager |

AWS profiles must be configured for each target account (`default`, `preprod`, `production`, `dev`).

---

## Step 1 — Locate the Service

Identify the service directory inside the gitops repo. It should contain:

```
<service>/
├── helm/
├── <env-1>/values.yaml
├── <env-2>/values.yaml
└── ...
```

The script scans all `*/values.yaml` files (excluding `helm/`) for `extensions.aws.secretManager.secrets[].data[].remoteRef.key` entries.

---

## Step 2 — Run the Script

Run the script from the gitops repo root, passing the service directory as an argument. Output goes to **stdout** by default:

```bash
~/.cursor/skills/gitops-check-secrets/scripts/check-secrets.sh ./services/<service>
```

To save the report to a file:

```bash
~/.cursor/skills/gitops-check-secrets/scripts/check-secrets.sh ./services/<service> -o SECRETS.md
```

For a preview without making AWS calls:

```bash
~/.cursor/skills/gitops-check-secrets/scripts/check-secrets.sh ./services/<service> --dry-run
```

---

## Step 3 — Read the Report

The report (stdout or file via `-o`) contains:

- **Health Dashboard** — totals for checked, missing, and auth-error secrets.
- **Per-secret table** — one section per secret name showing every environment:

| Column | Meaning |
|--------|---------|
| Status | `Exists` / `Not exists` / `Auth error` |
| MD5 | First 8 chars of the secret value hash (compare across envs) |
| Len | Character length of the secret value |
| FMT | `json`, `txt`, or `binary` |

---

## Step 4 — Validate Results

After reviewing `SECRETS.md`, check for these issues:

### 4a — Missing secrets

Any row showing **Not exists** means the secret has not been created in that region/account. Create it before deploying.

### 4b — Empty or binary secrets

Rows with `binary` format or `0` length may indicate placeholder or misconfigured secrets.

### 4c — Format mismatch

Compare the **FMT** column across environments for the same secret. All environments should use the same format (`json` or `txt`). A mismatch often indicates a secret was created manually with inconsistent content.

### 4d — Value drift

Compare the **MD5** column across environments for the same secret. Different hashes may be expected (per-env credentials) or may signal unintended drift.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `Auth error` for all secrets in an env | AWS profile not configured or expired | Run `aws sts get-caller-identity --profile <profile>` to verify |
| Script finds 0 secrets | Wrong working directory or no `values.yaml` files | Ensure you run from the service folder containing env subdirectories |
| `yq` errors | Wrong yq version installed | Install mikefarah/yq (`brew install yq`), not the Python yq |

---

## AWS Profile Mapping

The script maps environment folder names to AWS profiles:

| Folder pattern | Profile |
|----------------|---------|
| `services-*` | `default` |
| `preprod-0*` | `preprod` |
| `production-0*` | `production` |
| `dev-*` | `dev-dplane` |
| everything else | `default` |
