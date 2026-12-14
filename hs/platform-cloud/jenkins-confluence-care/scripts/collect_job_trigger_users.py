#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "requests",
# ]
# ///
"""Collect unique users who triggered Jenkins job(s) across all servers.

Paginates build history via the Jenkins REST API and extracts manual trigger
identities from build causes. Supports a time window (default 12 months) or
all-time, optional email deduplication, and legacy jenkins-hs when token is set.

Usage:
    uv run --no-project --with requests --python 3.12 collect_job_trigger_users.py \\
        --job shovel_messages --months 12 --dedupe-emails
    uv run --no-project --with requests --python 3.12 collect_job_trigger_users.py \\
        --job shovel_messages --job shovel_from_env_to_env --all-time
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

JENKINS_LIB_DIR = Path.home() / "hiredscore/git/scripts/valeriy.soloviov/jenkins"
sys.path.insert(0, str(JENKINS_LIB_DIR))

from jenkins_lib.client import JenkinsClient  # noqa: E402
from jenkins_lib.servers import JENKINS_SERVERS  # noqa: E402

DEFAULT_USERNAME = os.environ.get(
    "HIREDSCORE_JENKINS_USERNAME", "valeriy.soloviov@hiredscore.com"
)
JENKINS_HS_HOST = "https://jenkins-hs.prod.omcomcom.com"
JENKINS_HS_TOKEN_ENV = "HIREDSCORE_JENKINS_HS_TOKEN"

SKIP_PATTERNS = (
    "unknown",
    "cron",
    "timer",
    "scm",
    "upstream",
    "rebuild",
    "replayed",
    "started by remote",
    "branch indexing",
)


def normalize_user(raw: str | None) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    for prefix in ("Started by user ", "Started by ", "Aborted by "):
        if s.startswith(prefix):
            s = s[len(prefix) :]
    if s.startswith("Rebuilds build #") or s.startswith("Replayed #"):
        return None
    low = s.lower()
    for pat in SKIP_PATTERNS:
        if pat in low and "@" not in s:
            return None
    if not s or s.lower() in ("n/a", "unknown"):
        return None
    return s


def extract_users_from_actions(actions: list | None) -> set[str]:
    users: set[str] = set()
    for action in actions or []:
        if not action:
            continue
        for cause in action.get("causes", []) or []:
            if not cause:
                continue
            for field in ("userId", "userName"):
                u = normalize_user(cause.get(field))
                if u:
                    users.add(u)
            desc = cause.get("shortDescription", "")
            if desc and "Started by user" in desc:
                u = normalize_user(desc)
                if u:
                    users.add(u)
    return users


def get_last_build_number(client: JenkinsClient, job_name: str) -> int | None:
    encoded = quote(job_name, safe="")
    data = client._get(f"/job/{encoded}/api/json", params={"tree": "lastBuild[number]"})
    if not data or not isinstance(data, dict):
        return None
    last_build = data.get("lastBuild")
    if not last_build:
        return None
    return last_build.get("number")


def fetch_build_users(
    client: JenkinsClient,
    job_name: str,
    cutoff_ms: int | None,
) -> tuple[int, int, set[str]]:
    encoded = quote(job_name, safe="")
    last_n = get_last_build_number(client, job_name)
    if last_n is None:
        return 0, 0, set()

    users: set[str] = set()
    total = 0
    in_window = 0
    chunk = 200

    for start in range(0, last_n, chunk):
        end = min(start + chunk, last_n)
        tree = (
            "builds[number,timestamp,actions[causes[userId,userName,shortDescription]]]"
            f"{{{start},{end}}}"
        )
        data = client._get(f"/job/{encoded}/api/json", params={"tree": tree})
        if not data or not isinstance(data, dict):
            break
        builds = data.get("builds", [])
        if not builds:
            break
        for build in builds:
            total += 1
            ts = build.get("timestamp")
            if cutoff_ms is not None and (ts is None or ts < cutoff_ms):
                continue
            in_window += 1
            users |= extract_users_from_actions(build.get("actions", []))

    return total, in_window, users


def dedupe_users(raw_users: set[str]) -> list[str]:
    emails = sorted({u for u in raw_users if "@" in u}, key=str.lower)
    names = sorted({u for u in raw_users if "@" not in u}, key=str.lower)
    extras: list[str] = []
    for name in names:
        parts = name.lower().split()
        if any(
            any(part in email.split("@")[0] for part in parts if len(part) > 2)
            for email in emails
        ):
            continue
        extras.append(name)
    return emails + extras


def iter_clients() -> list[tuple[str, JenkinsClient]]:
    clients: list[tuple[str, JenkinsClient]] = []
    for server_id, cfg in sorted(JENKINS_SERVERS.items()):
        client = JenkinsClient.from_config(cfg, username=DEFAULT_USERNAME)
        if client._token:
            clients.append((server_id, client))

    hs_token = os.environ.get(JENKINS_HS_TOKEN_ENV)
    if hs_token:
        clients.append(
            (
                "jenkins-hs",
                JenkinsClient(JENKINS_HS_HOST, DEFAULT_USERNAME, token=hs_token),
            )
        )
    return clients


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--job", action="append", required=True, help="Job name (repeatable)"
    )
    ap.add_argument(
        "--months",
        type=int,
        default=12,
        help="Lookback window in months (default: 12; ignored with --all-time)",
    )
    ap.add_argument(
        "--all-time",
        action="store_true",
        help="Include all builds regardless of age",
    )
    ap.add_argument(
        "--dedupe-emails",
        action="store_true",
        help="Print deduplicated email list (merge display names with emails)",
    )
    args = ap.parse_args()

    cutoff_ms: int | None = None
    if not args.all_time:
        cutoff = datetime.now(UTC) - timedelta(days=args.months * 30)
        cutoff_ms = int(cutoff.timestamp() * 1000)
        print(
            f"Cutoff: {cutoff.strftime('%Y-%m-%d %H:%M UTC')} ({args.months} months)\n"
        )

    all_users: set[str] = set()
    clients = iter_clients()
    if not clients:
        print("No Jenkins tokens configured.", file=sys.stderr)
        sys.exit(1)

    for server_id, client in clients:
        for job in args.job:
            if not client.job_exists(job):
                continue
            total, in_window, users = fetch_build_users(client, job, cutoff_ms)
            if total == 0 and not users:
                continue
            print(
                f"{server_id}/{job}: {total} total builds, "
                f"{in_window} in window, {len(users)} unique trigger identities"
            )
            all_users |= users

    print()
    if args.dedupe_emails:
        result = dedupe_users(all_users)
        label = "DEDUPLICATED USERS"
    else:
        result = sorted(all_users, key=str.lower)
        label = "RAW UNIQUE TRIGGER IDENTITIES"

    print(f"=== {label} ({len(result)}) ===")
    for user in result:
        print(user)


if __name__ == "__main__":
    main()
