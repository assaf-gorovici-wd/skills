#!/usr/bin/env python3
"""
Clone HSAccountSettings configuration from one account to another.

Usage:
    python clone_account_settings.py \\
        --source wdsaleshstalentgms02 \\
        --target gmstalent01 \\
        [--dry-run] \\
        [--environments all_environments preprod production] \\
        [--preserve-keys extra_key another_key] \\
        [--base-path /path/to/HSAccountSettings]

Identity fields (preserved from target, never overwritten):
    _id, account_hash, company_name, route, id_prefix, bi_active,
    cell_id, wd_tenants, workday_data_center_name

Covers all configuration areas:
  - account_settings/<env>/<id>/                       (YAML merge, identity keys preserved)
  - adaptation_config/<env>/<type>/<id>/               (verbatim copy)
  - account_statuses/<id>.yaml                         (verbatim copy)
  - analytics_bucket_to_phase_id_mapping/<id>_*.yaml   (SKIPPED — tenant-specific)
  - binary_account_statuses/<id>.pickle                (verbatim copy)
  - saml/<id>/                                         (verbatim copy)
  - integration_config/**/<id>/                        (verbatim copy)
  - gitops integration_chart/account_values/**/<id>.yaml  (verbatim copy, with --gitops-path)
  - gitops argocd/<cell>/<id>.yaml and bg/             (verbatim copy, with --gitops-path)
"""

import argparse
import difflib
import re
import subprocess
import sys
from pathlib import Path

import yaml

# Accumulates (secret_path, file_path) for every _sm value rewritten during the run.
_secrets_to_create: list[tuple[str, str]] = []

# Additional verbatim string substitutions applied to every file: [(from, to), ...]
_extra_substitutions: list[tuple[str, str]] = []


# Fields that uniquely identify an account — always kept from target.
DEFAULT_IDENTITY_KEYS = {
    "_id",
    "account_hash",
    "company_name",
    "route",
    "id_prefix",
    "bi_active",
    "cell_id",
    "wd_tenants",
    "workday_data_center_name",
}

# Fields that are account-specific URLs/values that should only be copied if
# the target already has them (i.e. the target's value wins; if target lacks the
# key entirely, it is not propagated from source).
SKIP_IF_NOT_IN_TARGET_KEYS = {"external_job_site_url"}

ANSI_GREEN = "\033[92m"
ANSI_RED = "\033[91m"
ANSI_YELLOW = "\033[93m"
ANSI_CYAN = "\033[96m"
ANSI_RESET = "\033[0m"
ANSI_BOLD = "\033[1m"


def _color(text, code):
    if sys.stdout.isatty():
        return f"{code}{text}{ANSI_RESET}"
    return text


def _apply_extra_substitutions(text: str) -> str:
    """Apply all verbatim string substitutions from _extra_substitutions."""
    for frm, to in _extra_substitutions:
        text = text.replace(frm, to)
    return text


def _rewrite_sm_in_text(
    text: str, source_id: str, target_id: str, file_label: str
) -> str:
    """Replace source_id with target_id inside any *_sm value in YAML or JSON text.
    Registers every rewritten secret path into _secrets_to_create."""
    # YAML:  key_sm: some/path/source_id/...
    # JSON:  "key_sm": "some/path/source_id/..."
    pattern = re.compile(
        r'(?P<yaml>\w+_sm):\s*(?P<yval>[^\n"]+)'
        r'|"(?P<jkey>\w+_sm)":\s*"(?P<jval>[^"]+)"'
    )

    def replacer(m):
        if m.group("yaml"):
            key, val = m.group("yaml"), m.group("yval").rstrip()
            if source_id in val:
                new_val = val.replace(source_id, target_id)
                _secrets_to_create.append((new_val.strip(), file_label))
                return f"{key}: {new_val}"
        else:
            key, val = m.group("jkey"), m.group("jval")
            if source_id in val:
                new_val = val.replace(source_id, target_id)
                _secrets_to_create.append((new_val.strip(), file_label))
                return f'"{key}": "{new_val}"'
        return m.group(0)

    return pattern.sub(replacer, text)


def _rewrite_sm_in_dict(
    d: dict, source_id: str, target_id: str, file_label: str
) -> None:
    """Recursively rewrite *_sm values in a dict in-place, registering secrets."""
    for k, v in d.items():
        if isinstance(v, dict):
            _rewrite_sm_in_dict(v, source_id, target_id, file_label)
        elif k.endswith("_sm") and isinstance(v, str) and source_id in v:
            new_val = v.replace(source_id, target_id)
            _secrets_to_create.append((new_val, file_label))
            d[k] = new_val


def deep_merge(
    source: dict, target: dict, identity_keys: set, source_account_id: str
) -> dict:
    """
    Merge source into target:
    - Start from source values.
    - Identity keys: always taken from target if present there; omitted entirely if
      the key is only in source (they are account-specific, not configuration).
    - SKIP_IF_NOT_IN_TARGET_KEYS: only copied from source when target already has them.
    - All other keys: source wins; recurse into nested dicts.
    - Keys only in target: always kept.
    """
    result = {}
    all_keys = set(source.keys()) | set(target.keys())

    for key in all_keys:
        in_source = key in source
        in_target = key in target

        if key in identity_keys:
            # Identity keys: use target value if set; omit if only in source.
            if in_target:
                result[key] = target[key]
            # if only in source: skip — it belongs to the source account identity
            continue

        if key in SKIP_IF_NOT_IN_TARGET_KEYS:
            # Account-specific URLs etc: keep target value; skip if target lacks it.
            if in_target:
                result[key] = target[key]
            continue

        if not in_source:
            # Key only in target — keep it
            result[key] = target[key]
            continue

        if not in_target:
            result[key] = source[key]
            continue

        # Key in both — decide by type
        src_val = source[key]
        tgt_val = target[key]

        if isinstance(src_val, dict) and isinstance(tgt_val, dict):
            result[key] = deep_merge(src_val, tgt_val, identity_keys, source_account_id)
        else:
            # Source wins for non-identity configuration
            result[key] = src_val

    return result


def yaml_dump(data: dict) -> str:
    return yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=True)


def print_diff(label: str, old_text: str, new_text: str):
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    diff = list(
        difflib.unified_diff(
            old_lines, new_lines, fromfile="target (before)", tofile="target (after)"
        )
    )
    if not diff:
        return
    print(_color(f"\n  Diff for {label}:", ANSI_CYAN))
    for line in diff:
        if line.startswith("+") and not line.startswith("+++"):
            print("  " + _color(line.rstrip(), ANSI_GREEN))
        elif line.startswith("-") and not line.startswith("---"):
            print("  " + _color(line.rstrip(), ANSI_RED))
        else:
            print("  " + line.rstrip())


def process_config_yml(
    src_path: Path,
    tgt_path: Path,
    source_account_id: str,
    target_account_id: str,
    identity_keys: set,
    dry_run: bool,
):
    with open(src_path) as f:
        src_data = yaml.safe_load(f) or {}

    tgt_data = {}
    tgt_original_text = ""
    if tgt_path.exists():
        with open(tgt_path) as f:
            tgt_original_text = f.read()
        tgt_data = yaml.safe_load(tgt_original_text) or {}

    merged = deep_merge(src_data, tgt_data, identity_keys, source_account_id)

    label = str(
        tgt_path.relative_to(tgt_path.parents[4])
    )  # relative to HSAccountSettings root
    _rewrite_sm_in_dict(merged, source_account_id, target_account_id, file_label=label)
    new_text = _apply_extra_substitutions(yaml_dump(merged))

    if tgt_path.exists() and yaml_dump(tgt_data) == new_text:
        print(f"  {_color('=', ANSI_YELLOW)} {label}  (no change)")
        return

    if tgt_path.exists():
        print(f"  {_color('~', ANSI_YELLOW)} {label}  (modified)")
        print_diff(label, tgt_original_text, new_text)
    else:
        print(f"  {_color('+', ANSI_GREEN)} {label}  (new file)")
        print_diff(label, "", new_text)

    if not dry_run:
        tgt_path.parent.mkdir(parents=True, exist_ok=True)
        with open(tgt_path, "w") as f:
            f.write(new_text)


def process_plain_file(
    src_path: Path,
    tgt_path: Path,
    dry_run: bool,
    source_account_id: str = "",
    target_account_id: str = "",
):
    # Binary files (e.g. .pickle): copy without diff, no _sm substitution
    if src_path.suffix == ".pickle":
        src_bytes = src_path.read_bytes()
        label = str(tgt_path.relative_to(tgt_path.parents[4]))
        if tgt_path.exists() and tgt_path.read_bytes() == src_bytes:
            print(f"  {_color('=', ANSI_YELLOW)} {label}  (no change)")
            return
        status = "modified" if tgt_path.exists() else "new file"
        print(
            f"  {_color('~' if tgt_path.exists() else '+', ANSI_YELLOW)} {label}  ({status}, binary)"
        )
        if not dry_run:
            tgt_path.parent.mkdir(parents=True, exist_ok=True)
            tgt_path.write_bytes(src_bytes)
        return

    src_text = src_path.read_text(encoding="utf-8")
    label = str(tgt_path.relative_to(tgt_path.parents[4]))

    # Rewrite _sm keys first so they can be registered in the secrets list —
    # the blanket replace below would otherwise strip the source ID that
    # _rewrite_sm_in_text matches on, leaving the secrets report empty.
    if source_account_id and target_account_id:
        src_text = _rewrite_sm_in_text(
            src_text, source_account_id, target_account_id, label
        )
        src_text = src_text.replace(source_account_id, target_account_id)
    src_text = _apply_extra_substitutions(src_text)

    if tgt_path.exists():
        tgt_text = tgt_path.read_text(encoding="utf-8")
        if src_text == tgt_text:
            print(f"  {_color('=', ANSI_YELLOW)} {label}  (no change)")
            return
        print(f"  {_color('~', ANSI_YELLOW)} {label}  (modified)")
        print_diff(label, tgt_text, src_text)
    else:
        print(f"  {_color('+', ANSI_GREEN)} {label}  (new file)")
        print_diff(label, "", src_text)

    if not dry_run:
        tgt_path.parent.mkdir(parents=True, exist_ok=True)
        tgt_path.write_text(src_text, encoding="utf-8")


def clone_account_settings(
    source_id: str,
    target_id: str,
    base_path: Path,
    environments: list[str],
    identity_keys: set,
    dry_run: bool,
):
    """Clone account_settings/<env>/<account_id>/ tree."""
    account_settings_root = base_path / "account_settings"

    for env in environments:
        src_dir = account_settings_root / env / source_id
        tgt_dir = account_settings_root / env / target_id

        if not src_dir.exists():
            print(
                _color(
                    f"\n[SKIP] account_settings/{env}/{source_id} — not found",
                    ANSI_YELLOW,
                )
            )
            continue

        print(_color(f"\n[account_settings/{env}]", ANSI_BOLD))

        for src_path in sorted(src_dir.rglob("*")):
            if not src_path.is_file():
                continue

            rel = src_path.relative_to(src_dir)
            tgt_path = tgt_dir / rel

            if src_path.name == "config.yml":
                process_config_yml(
                    src_path, tgt_path, source_id, target_id, identity_keys, dry_run
                )
            else:
                process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)


def clone_adaptation_config(
    source_id: str,
    target_id: str,
    base_path: Path,
    environments: list[str],
    dry_run: bool,
):
    """Clone adaptation_config/<env>/<type>/workday/<account_id>/ trees.

    adaptation_config files are pure field-mapping rules with no account-identity
    keys, so they are copied verbatim (plain file copy, no YAML merge needed).
    """
    adaptation_root = base_path / "adaptation_config"
    if not adaptation_root.exists():
        return

    found_any = False
    for env in environments:
        env_dir = adaptation_root / env
        if not env_dir.exists():
            continue

        # Walk type/workday/<account_id> under this environment
        for src_dir in sorted(env_dir.glob(f"*/workday/{source_id}")):
            found_any = True
            # src_dir is e.g. adaptation_config/production/ats/workday/wdsaleshstalentgms02
            tgt_dir = src_dir.parent.parent / "workday" / target_id
            rel_section = src_dir.relative_to(adaptation_root)
            print(
                _color(f"\n[adaptation_config/{rel_section.parent.parent}]", ANSI_BOLD)
            )

            for src_path in sorted(src_dir.rglob("*")):
                if not src_path.is_file():
                    continue
                rel = src_path.relative_to(src_dir)
                tgt_path = tgt_dir / rel
                process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)

    if not found_any:
        print(
            _color(
                f"\n[SKIP] adaptation_config — no entries for {source_id} in requested environments",
                ANSI_YELLOW,
            )
        )


def clone_flat_file_dirs(
    source_id: str, target_id: str, base_path: Path, dry_run: bool
):
    """Clone directories whose account files are identified by account_id in the filename or as a top-level dir.

    Covers:
      account_statuses/<id>.yaml
      analytics_bucket_to_phase_id_mapping/<id>_analytics_bucket_to_phase_id_mapping.yaml
      binary_account_statuses/<id>.pickle
      saml/<id>/
      integration_config/**/<id>/
    """
    # Flat single-file mappings: (folder, source_filename_template, target_filename_template)
    flat_files = [
        ("account_statuses", f"{source_id}.yaml", f"{target_id}.yaml"),
        # analytics_bucket_to_phase_id_mapping is tenant-specific — not cloned
        ("binary_account_statuses", f"{source_id}.pickle", f"{target_id}.pickle"),
    ]
    for folder, src_name, tgt_name in flat_files:
        src_path = base_path / folder / src_name
        tgt_path = base_path / folder / tgt_name
        if src_path.exists():
            print(_color(f"\n[{folder}]", ANSI_BOLD))
            process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)

    # Directory trees identified by account_id as a top-level folder
    dir_trees = [
        ("saml", base_path / "saml" / source_id, base_path / "saml" / target_id),
    ]
    for label, src_dir, tgt_dir in dir_trees:
        if not src_dir.exists():
            continue
        print(_color(f"\n[{label}]", ANSI_BOLD))
        for src_path in sorted(src_dir.rglob("*")):
            if not src_path.is_file():
                continue
            rel = src_path.relative_to(src_dir)
            tgt_path = tgt_dir / rel
            process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)

    # Nested trees: integration_config/<env>/<type>/workday/<id>/
    integration_root = base_path / "integration_config"
    if integration_root.exists():
        src_dirs = sorted(integration_root.rglob(f"*/{source_id}"))
        if src_dirs:
            print(_color("\n[integration_config]", ANSI_BOLD))
            for src_dir in src_dirs:
                tgt_dir = src_dir.parent / target_id
                for src_path in sorted(src_dir.rglob("*")):
                    if not src_path.is_file():
                        continue
                    rel = src_path.relative_to(src_dir)
                    tgt_path = tgt_dir / rel
                    process_plain_file(
                        src_path, tgt_path, dry_run, source_id, target_id
                    )


def clone_gitops_integration(
    source_id: str,
    target_id: str,
    gitops_path: Path,
    source_cell: str,
    target_cell: str,
    dry_run: bool,
):
    """Clone integration gitops files from source cell to target cell.

    Covers:
      argocd/<cell>/<id>.yaml
      argocd/<cell>/bg/<id>.yaml        (created only if bg/ exists on source cell)
      integration_chart/account_values/production/<id>.yaml
      integration_chart/account_values/production-bg/<id>.yaml
    """
    print(_color(f"\n[gitops integration]  {source_cell} → {target_cell}", ANSI_BOLD))

    argocd_root = gitops_path / "argocd"
    values_root = gitops_path / "integration_chart" / "account_values"

    # argocd/<cell>/<id>.yaml  and  argocd/<cell>/bg/<id>.yaml
    for subdir in [Path(""), Path("bg")]:
        src_path = argocd_root / source_cell / subdir / f"{source_id}.yaml"
        tgt_path = argocd_root / target_cell / subdir / f"{target_id}.yaml"
        if src_path.exists():
            process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)
            # Also substitute the cell name in the file content
            # (handled via _extra_substitutions which already contains source_cell→target_cell
            #  if the caller set it up, but we do it explicitly here too)

    # integration_chart/account_values/{production,production-bg}/<id>.yaml
    for env_dir in ["production", "production-bg"]:
        src_path = values_root / env_dir / f"{source_id}.yaml"
        tgt_path = values_root / env_dir / f"{target_id}.yaml"
        if src_path.exists():
            process_plain_file(src_path, tgt_path, dry_run, source_id, target_id)


def _git_pull(repo_path: Path) -> bool:
    """Run git pull in repo_path. Returns True on success."""
    try:
        result = subprocess.run(
            ["git", "pull"],
            cwd=repo_path,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            print(_color(f"  git pull succeeded in {repo_path}", ANSI_GREEN))
            return True
        print(_color(f"  git pull failed: {result.stderr.strip()}", ANSI_RED))
        return False
    except FileNotFoundError:
        print(_color("  git not found on PATH", ANSI_RED))
        return False


def validate_accounts_exist(source_id: str, target_id: str, base_path: Path) -> None:
    """Verify source and target folders exist under account_settings/all_environments.

    If a folder is missing, attempts git pull first. If still missing after pull,
    prints a clear error with guidance and exits.
    """
    all_env = base_path / "account_settings" / "all_environments"

    for account_id, role in [(source_id, "source"), (target_id, "target")]:
        folder = all_env / account_id
        if folder.exists():
            print(_color(f"  [{role}] {account_id} — found", ANSI_GREEN))
            continue

        # Not found — try a git pull and recheck
        print(
            _color(
                f"  [{role}] {account_id} — not found in account_settings/all_environments, pulling…",
                ANSI_YELLOW,
            )
        )
        _git_pull(base_path)

        if folder.exists():
            print(_color(f"  [{role}] {account_id} — found after pull", ANSI_GREEN))
            continue

        # Still missing — give actionable guidance and abort
        if role == "source":
            print(
                _color(
                    f"\nERROR: source account '{source_id}' does not exist in "
                    f"account_settings/all_environments/ (even after git pull).\n"
                    "Check the source account ID and try again.",
                    ANSI_RED,
                )
            )
        else:
            print(
                _color(
                    f"\nERROR: target account '{target_id}' does not exist in "
                    f"account_settings/all_environments/ (even after git pull).\n"
                    "The target account must be created first. You can:\n"
                    "  1. Create a demo account via the Jira board and wait for provisioning, or\n"
                    "  2. Manually create the folder and a minimal config.yml before cloning.",
                    ANSI_RED,
                )
            )
        sys.exit(1)


def clone_account(
    source_id: str,
    target_id: str,
    base_path: Path,
    environments: list[str],
    identity_keys: set,
    dry_run: bool,
    gitops_path: Path | None = None,
    source_cell: str = "",
    target_cell: str = "",
):
    global _secrets_to_create
    _secrets_to_create = []  # reset for this run

    clone_account_settings(
        source_id, target_id, base_path, environments, identity_keys, dry_run
    )
    clone_adaptation_config(source_id, target_id, base_path, environments, dry_run)
    clone_flat_file_dirs(source_id, target_id, base_path, dry_run)

    if gitops_path and source_cell and target_cell:
        clone_gitops_integration(
            source_id, target_id, gitops_path, source_cell, target_cell, dry_run
        )

    if _secrets_to_create:
        label = (
            "DRY RUN — secrets that WOULD need to be created"
            if dry_run
            else "ACTION REQUIRED — upload these secrets to AWS Secrets Manager"
        )
        print(_color(f"\n{'=' * 70}", ANSI_BOLD))
        print(_color(f"  {label}:", ANSI_BOLD))
        print(_color(f"{'=' * 70}", ANSI_BOLD))
        seen = set()
        for secret_path, file_label in _secrets_to_create:
            if secret_path not in seen:
                seen.add(secret_path)
                print(f"  {_color(secret_path, ANSI_CYAN)}")
                print(f"    (referenced in {file_label})")
        print(_color(f"{'=' * 70}\n", ANSI_BOLD))


def main():
    parser = argparse.ArgumentParser(
        description="Clone HSAccountSettings from one account to another.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--source", required=True, help="Source account ID")
    parser.add_argument("--target", required=True, help="Target account ID")
    parser.add_argument(
        "--environments",
        nargs="+",
        default=["all_environments", "preprod", "production"],
        metavar="ENV",
        help="Environments to sync (default: all_environments preprod production)",
    )
    parser.add_argument(
        "--preserve-keys",
        nargs="*",
        default=[],
        metavar="KEY",
        help="Additional keys to preserve from target (merged with built-in identity keys)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned changes without writing anything",
    )
    parser.add_argument(
        "--base-path",
        default=None,
        help="Path to HSAccountSettings root (defaults to the parent of this script's directory)",
    )
    parser.add_argument(
        "--substitute",
        nargs=2,
        action="append",
        metavar=("FROM", "TO"),
        default=[],
        help="Extra verbatim substitutions applied to every file (repeatable): --substitute FROM TO",
    )
    parser.add_argument(
        "--gitops-path",
        default=None,
        help="Path to the integration gitops repo root (e.g. /path/to/gitops_master/integration)",
    )
    parser.add_argument(
        "--source-cell",
        default="",
        help="ArgoCD cell of the source account (e.g. production-0001)",
    )
    parser.add_argument(
        "--target-cell",
        default="",
        help="ArgoCD cell of the target account (e.g. production-0003)",
    )
    args = parser.parse_args()

    base_path = Path(args.base_path) if args.base_path else Path(__file__).parent.parent
    if not (base_path / "account_settings").exists():
        print(
            _color(
                f"ERROR: account_settings directory not found under {base_path}",
                ANSI_RED,
            )
        )
        sys.exit(1)

    print(_color("\nValidating accounts…", ANSI_BOLD))
    validate_accounts_exist(args.source, args.target, base_path)

    identity_keys = DEFAULT_IDENTITY_KEYS | set(args.preserve_keys)

    global _extra_substitutions
    _extra_substitutions = [(frm, to) for frm, to in args.substitute]

    mode = (
        _color("DRY RUN — no files will be written", ANSI_YELLOW)
        if args.dry_run
        else "LIVE"
    )
    print(_color(f"\nCloning: {args.source} → {args.target}  [{mode}]", ANSI_BOLD))
    print(f"Environments : {', '.join(args.environments)}")
    print(f"Identity keys: {', '.join(sorted(identity_keys))}")
    if _extra_substitutions:
        print(
            f"Substitutions: {', '.join(f'{f} → {t}' for f, t in _extra_substitutions)}"
        )
    gitops_path = Path(args.gitops_path) if args.gitops_path else None
    if gitops_path:
        print(
            f"Gitops path  : {gitops_path}  ({args.source_cell} → {args.target_cell})"
        )
    print(f"Base path    : {base_path}\n")

    # Auto-add cell substitution to _extra_substitutions so all gitops file content is updated
    if (
        args.source_cell
        and args.target_cell
        and (args.source_cell, args.target_cell) not in _extra_substitutions
    ):
        _extra_substitutions.append((args.source_cell, args.target_cell))

    clone_account(
        source_id=args.source,
        target_id=args.target,
        base_path=base_path,
        environments=args.environments,
        identity_keys=identity_keys,
        dry_run=args.dry_run,
        gitops_path=gitops_path,
        source_cell=args.source_cell,
        target_cell=args.target_cell,
    )

    if args.dry_run:
        print(
            _color(
                "\n[DRY RUN complete] Re-run without --dry-run to apply changes.",
                ANSI_YELLOW,
            )
        )
    else:
        print(_color("\n[Done] Changes applied.", ANSI_GREEN))


if __name__ == "__main__":
    main()
