#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "requests",
# ]
# ///
"""Mark Jenkins jobs as deprecated (set description banner if empty) and disable
them, on one or more Jenkins servers.

Defaults to a dry run; pass --apply to actually mutate description/enabled state.

Usage:
    uv run --no-project --with requests python jenkins_deprecate_job.py \
        --job "send_grades" --job "readapt_entities" \
        --server eu-preprod --server eu-production [--apply]
"""

from __future__ import annotations

import argparse
import os
from urllib.parse import quote

from jenkins_client import JENKINS_SERVERS, JenkinsClient

JENKINS_USERNAME = os.environ.get(
    "HIREDSCORE_JENKINS_USERNAME", "valeriy.soloviov@hiredscore.com"
)

DEFAULT_MESSAGE = "\U0001f6a8 Deprecated Job – Please do not use"

MIGRATION_MESSAGE = (
    "We are working on migration from the Jenkins to ops-workflows, you can use "
    "the job but please disable it. We will check if it's in use before shutdown"
)

BANNER_TEMPLATE = (
    '<div style="\n'
    "    background-color: red;\n"
    "    color: white;\n"
    "    font-weight: bold;\n"
    "    padding: 10px;\n"
    "    text-align: center;\n"
    "    font-size: 16px;\n"
    '">\n'
    "    {message} \n"
    "</div>"
)


def deprecated_banner(
    message: str,
    link: str | None = None,
    links: list[tuple[str, str]] | None = None,
) -> str:
    banner = BANNER_TEMPLATE.format(message=message)
    if links:
        anchors = " | ".join(
            f'<a href="{url}" style="color: white;">{label}</a>' for label, url in links
        )
        return banner.replace(
            "</div>",
            f"    <div>View the Argo Workflow: {anchors}</div>\n</div>",
        )
    if not link:
        return banner
    return banner.replace(
        "</div>",
        f'    <div><a href="{link}" style="color: white;">View the Argo Workflow</a></div>\n</div>',
    )


def get_description(client: JenkinsClient, job_name: str) -> str | None:
    encoded = quote(job_name, safe="")
    data = client._get(f"/job/{encoded}/api/json", params={"tree": "description"})
    if not isinstance(data, dict):
        return None
    return data.get("description") or ""


def set_description(
    client: JenkinsClient,
    job_name: str,
    message: str,
    link: str | None = None,
    links: list[tuple[str, str]] | None = None,
) -> tuple[bool, str]:
    encoded = quote(job_name, safe="")
    try:
        resp = client._post(
            f"/job/{encoded}/description",
            data={"description": deprecated_banner(message, link, links)},
        )
        if resp.status_code in (200, 204, 302):
            return True, "description set"
        return False, f"description POST failed: HTTP {resp.status_code}"
    except Exception as exc:  # noqa: BLE001
        return False, f"description POST error: {exc}"


def process_job(
    job_name: str,
    server_id: str,
    apply: bool,
    link: str | None = None,
    message: str = DEFAULT_MESSAGE,
    links: list[tuple[str, str]] | None = None,
    force_description: bool = False,
) -> dict:
    cfg = JENKINS_SERVERS[server_id]
    client = JenkinsClient.from_config(cfg, username=JENKINS_USERNAME)
    result = {
        "job": job_name,
        "server": server_id,
        "description_before": "",
        "description_action": "",
        "disable_action": "",
    }

    description = get_description(client, job_name)
    if description is None:
        result["description_action"] = "job not reachable / not found"
        result["disable_action"] = "skipped"
        return result

    result["description_before"] = description.strip()
    needs_description = not description.strip() or force_description

    if not apply:
        if not description.strip():
            result["description_action"] = "would set banner"
        elif force_description:
            result["description_action"] = "would overwrite banner"
        else:
            result["description_action"] = "already set, would skip"
        result["disable_action"] = "would disable (dry-run)"
        return result

    if needs_description:
        ok, msg = set_description(client, job_name, message, link, links)
        result["description_action"] = msg
    else:
        result["description_action"] = "already set, skipped"

    ok, msg = client.disable_job(job_name)
    result["disable_action"] = msg
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--job", action="append", required=True, help="Job name (repeatable)"
    )
    ap.add_argument(
        "--server",
        action="append",
        choices=sorted(JENKINS_SERVERS),
        default=None,
        help="Server id (repeatable). Default: eu-preprod, eu-production",
    )
    ap.add_argument(
        "--apply",
        action="store_true",
        help="Actually perform the description/disable writes (default: dry-run preview only)",
    )
    ap.add_argument(
        "--link",
        default=None,
        help="Optional URL (e.g. the replacement Argo Workflow) embedded as a link in the banner",
    )
    ap.add_argument(
        "--links",
        action="append",
        default=None,
        metavar="LABEL|URL",
        help=(
            "Repeatable labeled Argo Workflow link (e.g. 'production-0002|https://...'). "
            "Renders a linked list in the banner; overrides --link when set."
        ),
    )
    ap.add_argument(
        "--force-description",
        action="store_true",
        help="Overwrite an existing non-empty description instead of skipping it",
    )
    ap.add_argument(
        "--message",
        default=MIGRATION_MESSAGE,
        help="Text shown inside the red banner",
    )
    args = ap.parse_args()

    servers = args.server or ["eu-preprod", "eu-production"]

    links: list[tuple[str, str]] | None = None
    if args.links:
        links = []
        for entry in args.links:
            label, _, url = entry.partition("|")
            if not url:
                ap.error(f"--links entry must be 'LABEL|URL', got: {entry!r}")
            links.append((label, url))

    print(
        f"{'JOB':<35} {'SERVER':<15} {'DESCRIPTION (before)':<25} {'ACTION':<30} {'DISABLE'}"
    )
    for job in args.job:
        for server_id in servers:
            r = process_job(
                job,
                server_id,
                args.apply,
                args.link,
                args.message,
                links=links,
                force_description=args.force_description,
            )
            before = (
                (r["description_before"][:22] + "...")
                if len(r["description_before"]) > 25
                else r["description_before"]
            )
            print(
                f"{r['job']:<35} {r['server']:<15} {before or '(empty)':<25} "
                f"{r['description_action']:<30} {r['disable_action']}"
            )


if __name__ == "__main__":
    main()
