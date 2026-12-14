#!/usr/bin/env python3
"""Create or update the PR for the current branch.

Detects create vs update mode automatically. Builds the PR body
from a summary + test-plan provided via files. The caller is
responsible for including any spec / Acceptance Criteria content
in the summary file — this script does not read Jira or any
local spec file.

Usage:
    python scripts/create_pr.py \\
        --title "HSDEV-123-short-description" \\
        --summary-file /tmp/summary.txt \\
        --test-plan-file /tmp/test_plan.txt \\
        [--extra-section-file /tmp/ac_section.md]

    summary-file / test-plan-file are plain text, one bullet per line
    (without the leading dash). The script adds the markdown formatting.

    extra-section-file (optional) is appended verbatim after the test
    plan — use it for pre-formatted blocks like Acceptance Criteria
    that already contain their own headings and bullet formatting.

Exits 0 and prints the PR URL on success.
Exits 1 with an error message on failure.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def detect_mode() -> tuple[str, str | None]:
    """Return ('create', None) or ('update', base_ref)."""
    result = run(
        ["gh", "pr", "view", "--json", "baseRefName"],
        check=False,
    )
    if result.returncode == 0:
        data = json.loads(result.stdout)
        return "update", data.get("baseRefName")
    return "create", None


def build_body(
    summary_lines: list[str],
    test_plan_lines: list[str],
    extra_section: str | None = None,
) -> str:
    parts: list[str] = []

    parts.append("## Summary")
    parts.extend(f"- {line}" for line in summary_lines if line.strip())

    parts.append("\n## Test plan")
    parts.extend(f"- [ ] {line}" for line in test_plan_lines if line.strip())

    if extra_section:
        parts.append(f"\n{extra_section.strip()}")

    parts.append("\n🤖 Generated with [Claude Code](https://claude.com/claude-code)")
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", required=True, help="PR title")
    parser.add_argument(
        "--summary-file",
        required=True,
        type=Path,
        help="File with summary bullets (one per line)",
    )
    parser.add_argument(
        "--test-plan-file",
        required=True,
        type=Path,
        help="File with test-plan items (one per line)",
    )
    parser.add_argument(
        "--extra-section-file",
        type=Path,
        default=None,
        help="Optional file appended verbatim (e.g. AC block with headings)",
    )
    args = parser.parse_args()

    summary_lines = args.summary_file.read_text().splitlines()
    test_plan_lines = args.test_plan_file.read_text().splitlines()
    extra_section = (
        args.extra_section_file.read_text() if args.extra_section_file else None
    )
    body = build_body(summary_lines, test_plan_lines, extra_section)

    mode, _base_ref = detect_mode()

    if mode == "create":
        result = run(
            ["gh", "pr", "create", "--title", args.title, "--body", body],
            check=False,
        )
    else:
        result = run(
            ["gh", "pr", "edit", "--title", args.title, "--body", body],
            check=False,
        )

    if result.returncode != 0:
        print(f"Error: gh pr {mode} failed:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)

    # Print PR URL
    url_result = run(["gh", "pr", "view", "--json", "url", "--jq", ".url"], check=False)
    print(url_result.stdout.strip() or result.stdout.strip())


if __name__ == "__main__":
    main()
