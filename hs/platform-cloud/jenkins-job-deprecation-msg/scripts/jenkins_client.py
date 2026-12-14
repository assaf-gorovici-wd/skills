#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "requests",
# ]
# ///
"""Self-contained Jenkins REST client for job deprecation (banner + disable).

Condensed from ``jenkins_lib`` so the skill is portable and runnable via
``uv run --with requests``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import requests

DEFAULT_USERNAME = os.environ.get("HIREDSCORE_JENKINS_USERNAME", "robot@hiredscore.com")


@dataclass(frozen=True)
class ServerConfig:
    name: str
    host: str
    token_env: str
    display_name: str


JENKINS_SERVERS: dict[str, ServerConfig] = {
    "jenkins-ng": ServerConfig(
        name="jenkins-ng",
        host="https://jenkins-ng.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_NG_TOKEN",
        display_name="Jenkins-NG (US)",
    ),
    "eu-preprod": ServerConfig(
        name="eu-preprod",
        host="https://jenkins.eu-central-1.preprod.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_EU_PREPROD_TOKEN",
        display_name="EU Preprod",
    ),
    "eu-production": ServerConfig(
        name="eu-production",
        host="https://jenkins.eu-central-1.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_EU_PRODUCTION_TOKEN",
        display_name="EU Production",
    ),
    "us-preprod": ServerConfig(
        name="us-preprod",
        host="https://jenkins.us-east-1.preprod.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_PREPROD_TOKEN",
        display_name="US Preprod",
    ),
    "us-production": ServerConfig(
        name="us-production",
        host="https://jenkins.us-east-1.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_PRODUCTION_TOKEN",
        display_name="US Production",
    ),
    "us-west-production": ServerConfig(
        name="us-west-production",
        host="https://jenkins.us-west-2.production.cplane.omcomcom.com",
        token_env="HIREDSCORE_JENKINS_US_WEST_PRODUCTION_TOKEN",
        display_name="US West Production",
    ),
}


class JenkinsClient:
    """Jenkins REST client with read + disable (write) support."""

    def __init__(
        self,
        base_url: str,
        username: str = DEFAULT_USERNAME,
        token: str | None = None,
        token_env: str | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.username = username
        if token:
            self._token = token
        elif token_env:
            self._token = os.environ.get(token_env, "")
        else:
            self._token = ""
        self.session = requests.Session()
        self.session.auth = (username, self._token)
        self.session.headers.update({"Accept": "application/json"})
        self._crumb: str | None = None
        self._crumb_field: str | None = None

    @classmethod
    def from_config(
        cls, config: ServerConfig, username: str = DEFAULT_USERNAME
    ) -> JenkinsClient:
        return cls(base_url=config.host, username=username, token_env=config.token_env)

    def _get_crumb(self) -> dict[str, str]:
        if self._crumb is None:
            try:
                resp = self.session.get(
                    f"{self.base_url}/crumbIssuer/api/json", timeout=30
                )
                if resp.status_code == 200:
                    data = resp.json()
                    self._crumb = data.get("crumb")
                    self._crumb_field = data.get("crumbRequestField")
            except requests.RequestException:
                pass
        if self._crumb and self._crumb_field:
            return {self._crumb_field: self._crumb}
        return {}

    def _get(
        self, path: str, params: dict | None = None, timeout: int = 30
    ) -> Any | None:
        try:
            response = self.session.get(
                f"{self.base_url}{path}", params=params, timeout=timeout
            )
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            if "application/json" in content_type:
                return response.json()
            return response.text
        except requests.RequestException:
            return None

    def _post(
        self,
        path: str,
        data: Any | None = None,
        params: dict | None = None,
        headers: dict | None = None,
        timeout: int = 30,
    ) -> requests.Response:
        request_headers = headers or {}
        request_headers.update(self._get_crumb())
        return self.session.post(
            f"{self.base_url}{path}",
            data=data,
            params=params,
            headers=request_headers,
            timeout=timeout,
        )

    def disable_job(self, job_name: str) -> tuple[bool, str]:
        encoded = quote(job_name, safe="")
        try:
            response = self._post(f"/job/{encoded}/disable")
            if response.status_code in (200, 302):
                return True, f"Job '{job_name}' disabled"
            if response.status_code == 404:
                return False, f"Job '{job_name}' not found"
            return False, f"Failed to disable: HTTP {response.status_code}"
        except requests.RequestException as exc:
            return False, f"Failed to disable: {exc}"
