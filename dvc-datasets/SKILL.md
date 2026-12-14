---
name: dvc-datasets
description: Work with DVC-tracked datasets in gen-ai. Use when adding, editing, deleting or downloading files under app/evaluations/datasets/, app/scripts/fine_tuning/datasets/ or app/research/datasets/, when a script writes a dataset there, when merging rc into a branch that predates the DVC migration, or on any dvc / dvc-guard error.
---

Datasets live in DVC, not git: git holds only the `<dir>.dvc` pointers, the data is in S3 (`s3://ai-genai-dvc-data/dvc`). The full guide is the Confluence page [DVC for GenAI Datasets — Engineering Guide](https://paradoxai.atlassian.net/wiki/spaces/IE/pages/4985913370); `app/scripts/pii/README.md` covers the PII manifest and `dvc-guard`. Read the guide for anything not covered here.

## Rules (enforced by `.claude/hooks/dvc_guard_hook.py` in Claude Code and `.cursor/hooks/dvc_guard_hook.py` in Cursor)

- **Use `dvc-guard`, never raw `dvc add` / `dvc push`.** Raw DVC skips the PII check. The hook denies it.
- **Never decide that data is PII-safe.** When `dvc-guard` blocks a file as not in the manifest, stop and tell the user which files. Do not run `update_masked_csvs` (stamp) or `mask_pii_csvs` (mask) to get past it: only the user knows whether the data is synthetic or masked. The hook asks the user first.
- **Never `dvc pull --force` / `dvc checkout --force`** unless the local files in the tracked directory are backed up or the user confirms they're disposable: it deletes them.
- **Never `git add` dataset files.** Commit the `.dvc` pointer and `app/scripts/pii/pii_masked_csvs.json`, not the CSVs.
- **Run from the repo root** with `uv run --project app ...` and repo-root paths. From `app/`, `dvc-guard` fails with `.../app/app/evaluations/...`.

## Updating a dataset

```bash
uv run --project app dvc-guard add app/evaluations/datasets/<service>   # after editing files there
git add app/evaluations/datasets/<service>.dvc app/scripts/pii/pii_masked_csvs.json
git commit -m "..."
uv run --project app dvc-guard push app/evaluations/datasets/<service>.dvc   # data before git
git push
```

The git hooks back this up: `dvc-status` (pre-commit) fails a commit when a tracked dataset was edited but not re-added, and `dvc-guard-push` (pre-push) pushes the data of pushed `.dvc` files. If `dvc-status` fails and you did not edit the dataset, the local copy is stale: `uv run --project app dvc pull`.

## Common errors

| Error | Meaning / fix |
| --- | --- |
| `Can't remove the following unsaved files without confirmation` | A file in a tracked directory isn't in DVC. Ask the user before deleting it; don't `--force`. |
| `Refusing to run ... unmasked file(s) found above` | Stop and report the listed files to the user (see Rules). |
| `Token has expired and refresh failed` | AWS SSO expired: ask the user to run `aws sso login`. |
| `s3 is supported, but requires 'dvc-s3'` | The `data` extra is missing: `uv sync --extra dev --extra test --extra scripts --extra data` from `app/`. In the devcontainer, run `bash .devcontainer/uv.sh` instead (plain `uv sync` fails there with `Missing credentials`). |
| `Failed to connect to proxy URL: "http://proxy-splitter:3129"` | Devcontainer only: the egress proxy is still running an allowlist without the S3 bucket. Ask the user to restart `egress-proxy` from a host terminal (see `.devcontainer/README.md`, DVC datasets); a Rebuild Container doesn't reload it. |
| Merge conflict in a `<dir>.dvc` pointer | Check `git config merge.dvc.driver`; if unset, ask the user to run the two `git config` lines in `.gitattributes`, `dvc fetch` both sides, and retry the merge. If set, both branches edited the same file: ask the user which version wins. |
| `modify/delete` conflicts on dataset files when merging rc | The branch predates the migration: follow Flow 2 in the Confluence guide. |
