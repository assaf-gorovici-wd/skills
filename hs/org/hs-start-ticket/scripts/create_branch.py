#!/usr/bin/env python3
"""Create a feature branch or isolated worktree for an SDLC ticket.

Usage:
    python scripts/create_branch.py <ticket-id> <ticket-title> [--worktree PATH]

Without --worktree, preserve the standalone flow: switch to main/master, pull,
and create or reset the ticket branch. With --worktree, leave the base clone
untouched and create a new branch and linked worktree from the existing
origin/main or origin/master ref. Worktree mode never fetches or pulls.

Exits 0 and prints the branch name on success.
Exits 1 with an error message on failure.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

MAX_TITLE_WORDS = 4


def slugify(title: str, max_words: int = MAX_TITLE_WORDS) -> str:
    """Lowercase, strip non-alphanumeric, join with dashes, cap at max_words."""
    words = re.sub(r"[^a-z0-9\s]", "", title.lower()).split()
    return "-".join(words[:max_words])


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("ticket_id")
    parser.add_argument("ticket_title", nargs="+")
    parser.add_argument("--worktree", type=Path)
    return parser.parse_args()


def remote_base() -> str | None:
    for base in ("main", "master"):
        result = run(
            [
                "git",
                "show-ref",
                "--verify",
                "--quiet",
                f"refs/remotes/origin/{base}",
            ],
            check=False,
        )
        if result.returncode == 0:
            return base
    return None


def ref_exists(ref: str) -> bool:
    return (
        run(["git", "show-ref", "--verify", "--quiet", ref], check=False).returncode
        == 0
    )


def create_isolated_worktree(branch: str, worktree: Path) -> None:
    if worktree.exists():
        print(
            f"Error: worktree path already exists: {worktree}\n"
            "Recovery: inspect `git worktree list`; if the path is not registered "
            "and was left by an interrupted attempt, remove it and retry.",
            file=sys.stderr,
        )
        sys.exit(1)

    if ref_exists(f"refs/heads/{branch}") or ref_exists(
        f"refs/remotes/origin/{branch}"
    ):
        print(f"Error: branch already exists: {branch}", file=sys.stderr)
        sys.exit(1)

    base = remote_base()
    if base is None:
        print(
            "Error: could not find origin/main or origin/master; "
            "worktree mode does not fetch remotes.",
            file=sys.stderr,
        )
        sys.exit(1)

    worktree.parent.mkdir(parents=True, exist_ok=True)
    result = run(
        [
            "git",
            "worktree",
            "add",
            "-b",
            branch,
            str(worktree),
            f"origin/{base}",
        ],
        check=False,
    )
    if result.returncode != 0:
        recovery_message = ""
        if worktree.exists():
            recovery_message = (
                f"\nPreserved worktree path after failure: {worktree}. "
                "Inspect `git worktree list`; if the path is not registered and "
                "was left by this attempt, remove it before retrying."
            )
        print(
            f"Error: could not create worktree {worktree!s}:\n"
            f"{result.stderr}{recovery_message}",
            file=sys.stderr,
        )
        sys.exit(1)


def create_in_current_checkout(branch: str) -> None:
    remote_branches = run(["git", "branch", "-r"], check=False).stdout
    base = "main" if "origin/main" in remote_branches else "master"

    result = run(["git", "switch", base], check=False)
    if result.returncode != 0:
        print(f"Error: could not switch to {base}:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    result = run(["git", "pull", "--rebase"], check=False)
    if result.returncode != 0:
        print(f"Error: git pull --rebase failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    result = run(["git", "switch", "-C", branch], check=False)
    if result.returncode != 0:
        print(
            f"Error: could not create branch {branch!r}:\n{result.stderr}",
            file=sys.stderr,
        )
        sys.exit(1)


def main() -> None:
    args = parse_args()
    ticket_id = args.ticket_id.upper()
    slug = slugify(" ".join(args.ticket_title))
    if not slug:
        print("Error: ticket title produced an empty slug.", file=sys.stderr)
        sys.exit(1)
    branch = f"{ticket_id}-{slug}"

    if args.worktree is not None:
        create_isolated_worktree(branch, args.worktree.resolve())
    else:
        create_in_current_checkout(branch)

    print(branch)


if __name__ == "__main__":
    main()
