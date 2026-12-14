#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "requests",
# ]
# ///
"""Self-contained Jenkins REST client + config parsers for the Jenkins->ops-workflow
migration skill.

This is a condensed, dependency-free copy of the logic in
``~/hiredscore/git/scripts/valeriy.soloviov/jenkins/jenkins_lib`` so the skill is
portable and can be run directly with ``uv run --with requests``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import requests

DEFAULT_USERNAME = os.environ.get("HIREDSCORE_JENKINS_USERNAME", "robot@hiredscore.com")


# --------------------------------------------------------------------------- #
# Server registry
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ServerConfig:
    """Configuration for a Jenkins server."""

    name: str
    host: str
    token_env: str
    display_name: str
    # Human-readable description of which HiredScore environments/cells a job
    # present on this server typically drives.
    environments: str = ""


# All known Jenkins servers. ``environments`` follows the mapping described in
# the migration skill (derived from the host + HiredScore cell topology).
JENKINS_SERVERS: dict[str, ServerConfig] = {
    "jenkins-ng": ServerConfig(
        name="jenkins-ng",
        host="https://jenkins-ng.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_NG_TOKEN",
        display_name="Jenkins-NG (US)",
        environments="legacy + US cells (preprod/production)",
    ),
    "eu-preprod": ServerConfig(
        name="eu-preprod",
        host="https://jenkins.eu-central-1.preprod.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_EU_PREPROD_TOKEN",
        display_name="EU Preprod",
        environments="EU preprod cells (incl. stateless)",
    ),
    "eu-production": ServerConfig(
        name="eu-production",
        host="https://jenkins.eu-central-1.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN",
        display_name="EU Production",
        environments="EU production cells (incl. stateless)",
    ),
    "us-preprod": ServerConfig(
        name="us-preprod",
        host="https://jenkins.us-east-1.preprod.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_PREPROD_TOKEN",
        display_name="US Preprod",
        environments="US preprod cells (incl. stateless)",
    ),
    "us-production": ServerConfig(
        name="us-production",
        host="https://jenkins.us-east-1.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_PRODUCTION_TOKEN",
        display_name="US Production",
        environments="US production cells (incl. stateless)",
    ),
    "us-west-production": ServerConfig(
        name="us-west-production",
        host="https://jenkins.us-west-2.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_WEST_PRODUCTION_TOKEN",
        display_name="US West Production",
        environments="US-west production cells (incl. stateless)",
    ),
    "us-west-dev": ServerConfig(
        name="us-west-dev",
        host="https://jenkins.us-west-2.dev.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_WEST_DEV_TOKEN",
        display_name="US West Dev",
        environments="dev cells (incl. stateless)",
    ),
}


def server_for_host(host: str) -> ServerConfig | None:
    """Return the ServerConfig whose host matches ``host`` (scheme-insensitive)."""
    norm = host.rstrip("/").replace("https://", "").replace("http://", "")
    for cfg in JENKINS_SERVERS.values():
        if cfg.host.replace("https://", "").replace("http://", "") == norm:
            return cfg
    return None


# --------------------------------------------------------------------------- #
# Parsers
# --------------------------------------------------------------------------- #
@dataclass
class SCMConfig:
    repo_url: str = ""
    branch: str = ""
    jenkinsfile_path: str = ""
    credentials_id: str = ""
    config_type: str = "unknown"  # 'scm' | 'inline' | 'freestyle' | 'freestyle_no_scm'


@dataclass
class BuildTrigger:
    trigger_type: str  # 'cron' | 'parameterized_cron' | 'scm' | 'upstream'
    spec: str = ""


@dataclass
class ParameterDefinition:
    name: str
    param_type: str
    default_value: str = ""
    choices: list[str] = field(default_factory=list)


def parse_scm_config(config_xml: str) -> SCMConfig:
    """Extract SCM (repo/branch/Jenkinsfile) info from a Jenkins job config.xml."""
    config = SCMConfig()
    if not config_xml:
        return config

    if "CpsScmFlowDefinition" in config_xml:
        config.config_type = "scm"
        m = re.search(
            r"<userRemoteConfigs>.*?<url>([^<]+)</url>.*?</userRemoteConfigs>",
            config_xml,
            re.DOTALL,
        )
        if m:
            config.repo_url = m.group(1).strip()
        m = re.search(
            r"<branches>.*?<name>([^<]+)</name>.*?</branches>", config_xml, re.DOTALL
        )
        if m:
            config.branch = m.group(1).strip()
        m = re.search(r"<scriptPath>([^<]+)</scriptPath>", config_xml)
        if m:
            config.jenkinsfile_path = m.group(1).strip()
        m = re.search(
            r"<userRemoteConfigs>.*?<credentialsId>([^<]+)</credentialsId>.*?</userRemoteConfigs>",
            config_xml,
            re.DOTALL,
        )
        if m:
            config.credentials_id = m.group(1).strip()
    elif "CpsFlowDefinition" in config_xml:
        config.config_type = "inline"
    elif "<project>" in config_xml or "<project " in config_xml:
        if "GitSCM" in config_xml:
            config.config_type = "freestyle"
            m = re.search(
                r"<hudson\.plugins\.git\.UserRemoteConfig>.*?<url>([^<]+)</url>.*?"
                r"</hudson\.plugins\.git\.UserRemoteConfig>",
                config_xml,
                re.DOTALL,
            )
            if m:
                config.repo_url = m.group(1).strip()
            m = re.search(
                r"<hudson\.plugins\.git\.BranchSpec>.*?<name>([^<]+)</name>.*?"
                r"</hudson\.plugins\.git\.BranchSpec>",
                config_xml,
                re.DOTALL,
            )
            if m:
                config.branch = m.group(1).strip()
        else:
            config.config_type = "freestyle_no_scm"
    return config


def parse_build_triggers(config_xml: str) -> list[BuildTrigger]:
    """Extract cron/parameterized-cron/scm/upstream triggers from config.xml."""
    triggers: list[BuildTrigger] = []
    if not config_xml:
        return triggers

    for spec in re.findall(
        r"<hudson\.triggers\.TimerTrigger>.*?<spec>([^<]+)</spec>.*?</hudson\.triggers\.TimerTrigger>",
        config_xml,
        re.DOTALL,
    ):
        triggers.append(BuildTrigger("cron", spec.strip()))

    for spec in re.findall(
        r"<org\.jenkinsci\.plugins\.parameterizedscheduler\.ParameterizedTimerTrigger>.*?"
        r"<parameterizedSpecification>([^<]+)</parameterizedSpecification>.*?"
        r"</org\.jenkinsci\.plugins\.parameterizedscheduler\.ParameterizedTimerTrigger>",
        config_xml,
        re.DOTALL,
    ):
        triggers.append(BuildTrigger("parameterized_cron", spec.strip()))

    for spec in re.findall(
        r"<hudson\.triggers\.SCMTrigger>.*?<spec>([^<]*)</spec>.*?</hudson\.triggers\.SCMTrigger>",
        config_xml,
        re.DOTALL,
    ):
        triggers.append(BuildTrigger("scm", spec.strip()))

    for projects in re.findall(
        r"<jenkins\.triggers\.ReverseBuildTrigger>.*?<upstreamProjects>([^<]+)</upstreamProjects>.*?"
        r"</jenkins\.triggers\.ReverseBuildTrigger>",
        config_xml,
        re.DOTALL,
    ):
        triggers.append(BuildTrigger("upstream", projects.strip()))

    return triggers


def extract_all_parameters(config_xml: str) -> list[ParameterDefinition]:
    """Extract string/choice/boolean/text parameter definitions."""
    params: list[ParameterDefinition] = []
    if not config_xml:
        return params

    for name, default in re.findall(
        r"<hudson\.model\.StringParameterDefinition>.*?<name>([^<]+)</name>.*?"
        r"<defaultValue>([^<]*)</defaultValue>.*?</hudson\.model\.StringParameterDefinition>",
        config_xml,
        re.DOTALL,
    ):
        params.append(ParameterDefinition(name.strip(), "string", default.strip()))

    for m in re.finditer(
        r"<hudson\.model\.ChoiceParameterDefinition>.*?<name>([^<]+)</name>.*?"
        r"<choices[^>]*>(.*?)</choices>.*?</hudson\.model\.ChoiceParameterDefinition>",
        config_xml,
        re.DOTALL,
    ):
        choices = re.findall(r"<string>([^<]*)</string>", m.group(2))
        params.append(
            ParameterDefinition(
                m.group(1).strip(), "choice", choices[0] if choices else "", choices
            )
        )

    for name, default in re.findall(
        r"<hudson\.model\.BooleanParameterDefinition>.*?<name>([^<]+)</name>.*?"
        r"<defaultValue>([^<]*)</defaultValue>.*?</hudson\.model\.BooleanParameterDefinition>",
        config_xml,
        re.DOTALL,
    ):
        params.append(ParameterDefinition(name.strip(), "boolean", default.strip()))

    return params


# --------------------------------------------------------------------------- #
# Client
# --------------------------------------------------------------------------- #
class JenkinsClient:
    """Minimal read-only Jenkins REST client."""

    def __init__(
        self,
        base_url: str,
        username: str = DEFAULT_USERNAME,
        token_env: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self._token = os.environ.get(token_env, "") if token_env else ""
        self.session = requests.Session()
        self.session.auth = (username, self._token)
        self.session.headers.update({"Accept": "application/json"})

    @classmethod
    def from_config(
        cls, config: ServerConfig, username: str = DEFAULT_USERNAME
    ) -> JenkinsClient:
        return cls(base_url=config.host, username=username, token_env=config.token_env)

    def has_token(self) -> bool:
        return bool(self._token)

    def _get(self, path: str, params: dict | None = None, timeout: int = 30):
        try:
            resp = self.session.get(
                f"{self.base_url}{path}", params=params, timeout=timeout
            )
            resp.raise_for_status()
        except requests.RequestException:
            return None
        if "application/json" in resp.headers.get("Content-Type", ""):
            return resp.json()
        return resp.text

    def job_exists(self, job_name: str) -> bool:
        encoded = quote(job_name, safe="")
        return (
            self._get(f"/job/{encoded}/api/json", params={"tree": "name"}) is not None
        )

    def get_job_status(self, job_name: str) -> dict | None:
        encoded = quote(job_name, safe="")
        data = self._get(
            f"/job/{encoded}/api/json",
            params={"tree": "name,url,buildable,lastBuild[number,result,timestamp]"},
        )
        return data if isinstance(data, dict) else None

    def get_job_config_xml(self, job_name: str) -> str | None:
        encoded = quote(job_name, safe="")
        result = self._get(f"/job/{encoded}/config.xml")
        return result if isinstance(result, str) else None
