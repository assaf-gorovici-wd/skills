from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "create_branch.py"


def run(
    *args: str,
    cwd: Path,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*args],
        cwd=cwd,
        check=check,
        capture_output=True,
        text=True,
        env=env,
    )


def git(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run("git", *args, cwd=cwd, check=check)


def make_clone(tmp_path: Path) -> Path:
    remote = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    clone = tmp_path / "service"

    git("init", "--bare", str(remote), cwd=tmp_path)
    git("init", "-b", "main", str(seed), cwd=tmp_path)
    git("config", "user.email", "test@example.com", cwd=seed)
    git("config", "user.name", "Test User", cwd=seed)
    git("config", "commit.gpgsign", "false", cwd=seed)
    (seed / "README.md").write_text("seed\n", encoding="utf-8")
    git("add", "README.md", cwd=seed)
    git("commit", "-m", "seed", cwd=seed)
    git("remote", "add", "origin", str(remote), cwd=seed)
    git("push", "-u", "origin", "main", cwd=seed)
    git("symbolic-ref", "HEAD", "refs/heads/main", cwd=remote)
    git("clone", str(remote), str(clone), cwd=tmp_path)
    return clone


def invoke(
    clone: Path,
    worktree: Path,
    *title: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return run(
        sys.executable,
        str(SCRIPT),
        "HSDEV-123",
        *title,
        "--worktree",
        str(worktree),
        cwd=clone,
        check=False,
        env=env,
    )


def test_without_worktree_preserves_legacy_checkout_flow(tmp_path: Path):
    clone = make_clone(tmp_path)

    result = run(
        sys.executable,
        str(SCRIPT),
        "HSDEV-456",
        "Keep",
        "Legacy",
        "Flow",
        cwd=clone,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "HSDEV-456-keep-legacy-flow"
    assert git("branch", "--show-current", cwd=clone).stdout.strip() == (
        "HSDEV-456-keep-legacy-flow"
    )


def test_worktree_mode_creates_deterministic_branch_without_switching_clone(
    tmp_path: Path,
):
    clone = make_clone(tmp_path)
    worktree = tmp_path / "worktrees" / "service"

    result = invoke(clone, worktree, "Add", "Safe!", "Purge", "Flow", "Now")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "HSDEV-123-add-safe-purge-flow"
    assert git("branch", "--show-current", cwd=clone).stdout.strip() == "main"
    assert git("branch", "--show-current", cwd=worktree).stdout.strip() == (
        "HSDEV-123-add-safe-purge-flow"
    )


def test_worktree_mode_fails_when_branch_already_exists(tmp_path: Path):
    clone = make_clone(tmp_path)
    first = tmp_path / "worktrees" / "first"
    second = tmp_path / "worktrees" / "second"
    assert invoke(clone, first, "Add", "Purge", "Flow").returncode == 0

    result = invoke(clone, second, "Add", "Purge", "Flow")

    assert result.returncode == 1
    assert "branch already exists" in result.stderr.lower()
    assert not second.exists()


def test_worktree_mode_fails_when_destination_exists(tmp_path: Path):
    clone = make_clone(tmp_path)
    worktree = tmp_path / "worktrees" / "service"
    worktree.mkdir(parents=True)

    result = invoke(clone, worktree, "Add", "Purge", "Flow")

    assert result.returncode == 1
    assert "worktree path already exists" in result.stderr.lower()
    assert "git worktree list" in result.stderr
    assert (
        git(
            "show-ref",
            "--verify",
            "--quiet",
            "refs/heads/HSDEV-123-add-purge-flow",
            cwd=clone,
            check=False,
        ).returncode
        != 0
    )


def test_worktree_mode_fails_without_remote_base(tmp_path: Path):
    repository = tmp_path / "service"
    git("init", "-b", "main", str(repository), cwd=tmp_path)
    git("config", "user.email", "test@example.com", cwd=repository)
    git("config", "user.name", "Test User", cwd=repository)
    git("config", "commit.gpgsign", "false", cwd=repository)
    (repository / "README.md").write_text("seed\n", encoding="utf-8")
    git("add", "README.md", cwd=repository)
    git("commit", "-m", "seed", cwd=repository)

    result = invoke(repository, tmp_path / "worktree", "Add", "Purge", "Flow")

    assert result.returncode == 1
    assert "origin/main or origin/master" in result.stderr


def test_worktree_mode_rejects_empty_slug(tmp_path: Path):
    clone = make_clone(tmp_path)

    result = invoke(clone, tmp_path / "worktree", "!!!")

    assert result.returncode == 1
    assert "empty slug" in result.stderr.lower()


def test_worktree_mode_preserves_target_left_by_failed_git_add(tmp_path: Path):
    clone = make_clone(tmp_path)
    worktree = tmp_path / "worktrees" / "service"
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    real_git = shutil.which("git")
    assert real_git is not None
    git_wrapper = fake_bin / "git"
    git_wrapper.write_text(
        f"""#!/bin/sh
if [ "$1" = "worktree" ] && [ "$2" = "add" ]; then
  mkdir -p "$5"
  echo "sentinel" > "$5/sentinel.txt"
  echo "simulated worktree failure" >&2
  exit 1
fi
exec "{real_git}" "$@"
""",
        encoding="utf-8",
    )
    git_wrapper.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"

    result = invoke(clone, worktree, "Add", "Purge", "Flow", env=env)

    assert result.returncode == 1
    assert (worktree / "sentinel.txt").read_text(encoding="utf-8") == "sentinel\n"
    assert "git worktree list" in result.stderr
