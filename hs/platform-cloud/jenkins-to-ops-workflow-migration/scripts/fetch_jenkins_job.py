#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "requests",
# ]
# ///
"""Fetch a Jenkins job definition for a Jenkins->ops-workflow migration.

Given a Jenkins job URL (or ``--server <id> --job <name>``), this prints a JSON
document with:

- ``job_name`` / ``job_url`` / ``home_server``
- ``repo`` / ``branch`` / ``jenkinsfile_path`` / ``jenkinsfile_url``
- ``scheduler_type``: ``cron`` if the job has any TimerTrigger / parameterized
  cron trigger, else ``manual``
- ``cron_specs``: the raw cron/parameterized-cron specs
- ``parameters``: declared build parameters (name/type/default)
- ``environments``: per-server presence (probes every server in the registry
  via ``job_exists``) mapped to HiredScore environments/cells

Requires per-server ``HIREDSCORE_JENKINS_*_TOKEN`` env vars. Servers without a
token (or unreachable) are reported under ``environments[*].reachable=false``
rather than failing the whole run.

Usage:
    uv run --with requests python fetch_jenkins_job.py <job-url>
    uv run --with requests python fetch_jenkins_job.py --server jenkins-ng --job "My Job"
"""

from __future__ import annotations

import argparse
import json
import sys
from urllib.parse import unquote, urlparse

from jenkins_client import (
    JENKINS_SERVERS,
    JenkinsClient,
    extract_all_parameters,
    parse_build_triggers,
    parse_scm_config,
    server_for_host,
)


def parse_job_url(url: str) -> tuple[str, str]:
    """Return ``(host, job_name)`` from a Jenkins job URL.

    Handles nested folders (``/job/a/job/b``) by joining the segments with
    ``/``; for a top-level job this is just the job name.
    """
    parsed = urlparse(url)
    host = f"{parsed.scheme}://{parsed.netloc}"
    segments = [unquote(p) for p in parsed.path.split("/") if p and p != "job"]
    job_name = "/".join(segments) if segments else ""
    return host, job_name


def repo_slug(repo_url: str) -> tuple[str, str]:
    """Return ``(org, repo)`` from a git URL."""
    if not repo_url:
        return "", ""
    u = repo_url.strip()
    path = u.split(":", 1)[-1] if u.startswith("git@") else urlparse(u).path.lstrip("/")
    path = path.removesuffix(".git")
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        return parts[-2], parts[-1]
    return "", (parts[-1] if parts else "")


def clean_branch(branch: str) -> str:
    b = (branch or "master").strip()
    b = b.removeprefix("refs/heads/").removeprefix("*/")
    return b or "master"


def github_blob_url(repo_url: str, branch: str, path: str) -> str:
    org, repo = repo_slug(repo_url)
    if not repo or not path:
        return ""
    org = org or "HiredScore"
    return f"https://github.com/{org}/{repo}/blob/{clean_branch(branch)}/{path.lstrip('/')}"


def probe_environments(job_name: str) -> list[dict]:
    """Probe every known Jenkins server for the job and map to environments."""
    results = []
    for server_id, cfg in JENKINS_SERVERS.items():
        client = JenkinsClient.from_config(cfg)
        entry = {
            "server": server_id,
            "host": cfg.host,
            "environments": cfg.environments,
            "has_token": client.has_token(),
            "reachable": False,
            "present": False,
        }
        if client.has_token():
            exists = client.job_exists(job_name)
            # job_exists returns True/False; None-path means unreachable. We
            # distinguish by re-checking a cheap root call.
            entry["reachable"] = client.get_job_status(job_name) is not None or exists
            entry["present"] = bool(exists)
        results.append(entry)
    return results


def analyze(host: str, job_name: str) -> dict:
    home = server_for_host(host)
    if home is None:
        # Unknown host: still attempt with a token-less client (may be public).
        client = JenkinsClient(base_url=host)
        home_id = ""
    else:
        client = JenkinsClient.from_config(home)
        home_id = home.name

    config_xml = client.get_job_config_xml(job_name) or ""
    scm = parse_scm_config(config_xml)
    triggers = parse_build_triggers(config_xml)
    cron_specs = [
        t.spec
        for t in triggers
        if t.trigger_type in ("cron", "parameterized_cron") and t.spec
    ]
    scheduler_type = "cron" if cron_specs else "manual"
    params = extract_all_parameters(config_xml)
    org, repo = repo_slug(scm.repo_url)

    return {
        "job_name": job_name,
        "job_url": f"{host.rstrip('/')}/job/{'/job/'.join(job_name.split('/'))}/",
        "home_server": home_id,
        "config_type": scm.config_type,
        "repo": repo,
        "repo_org": org,
        "repo_url": scm.repo_url,
        "branch": clean_branch(scm.branch) if scm.branch else "",
        "jenkinsfile_path": scm.jenkinsfile_path,
        "jenkinsfile_url": github_blob_url(
            scm.repo_url, scm.branch, scm.jenkinsfile_path
        ),
        "scheduler_type": scheduler_type,
        "cron_specs": cron_specs,
        "parameters": [
            {
                "name": p.name,
                "type": p.param_type,
                "default": p.default_value,
                "choices": p.choices,
            }
            for p in params
        ],
        "environments": probe_environments(job_name),
        "config_available": bool(config_xml),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("job_url", nargs="?", help="Full Jenkins job URL")
    ap.add_argument("--server", help="Server id from the registry (e.g. jenkins-ng)")
    ap.add_argument("--job", help="Job name (use with --server)")
    args = ap.parse_args()

    if args.job_url:
        host, job_name = parse_job_url(args.job_url)
    elif args.server and args.job:
        if args.server not in JENKINS_SERVERS:
            print(
                f"ERROR: unknown server '{args.server}'. Known: {', '.join(JENKINS_SERVERS)}",
                file=sys.stderr,
            )
            sys.exit(2)
        host, job_name = JENKINS_SERVERS[args.server].host, args.job
    else:
        ap.error("provide a job URL or --server and --job")

    if not job_name:
        print("ERROR: could not determine job name from input", file=sys.stderr)
        sys.exit(2)

    print(json.dumps(analyze(host, job_name), indent=2))


if __name__ == "__main__":
    main()
