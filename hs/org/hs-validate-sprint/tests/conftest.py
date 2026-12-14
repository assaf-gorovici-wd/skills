import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

_TESTS_DIR = Path(__file__).resolve().parent
_SCRIPTS = _TESTS_DIR.parent / "scripts"
for _path in (_SCRIPTS, _TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from _inputs_builder import make_sprint, make_team, write_inputs  # noqa: E402
from lib import compliance, html_render  # noqa: E402
from lib._constants import DET_ENV  # noqa: E402
from lib.jira_fetcher import _TOKEN_ENV_VARS  # noqa: E402


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class RunResult:
    out_dir: Path

    @cached_property
    def violations(self) -> dict:
        return _read_json(self.out_dir / "violations.json")

    @cached_property
    def run_json(self) -> dict:
        return _read_json(self.out_dir / "run.json")

    @cached_property
    def first_sprint(self) -> dict:
        return self.violations["teams"][0]["sprints"][0]

    @cached_property
    def first_ticket(self) -> dict:
        return self.first_sprint["tickets"][0]

    @cached_property
    def first_bucket(self) -> str:
        return self.first_ticket["buckets"][0]


@dataclass
class RenderResult(RunResult):
    @cached_property
    def html(self) -> str:
        return (self.out_dir / "report.html").read_text(encoding="utf-8")

    @cached_property
    def html_bytes(self) -> bytes:
        return (self.out_dir / "report.html").read_bytes()


RunComplianceFactory = Callable[..., RunResult]
RunOneSprintFactory = Callable[..., RunResult]
RunRenderFactory = Callable[..., RenderResult]
MockResponseFactory = Callable[..., MagicMock]


@pytest.fixture(autouse=True, scope="session")
def _det_env() -> None:
    os.environ.update(DET_ENV)


@pytest.fixture(scope="session")
def scripts_dir() -> Path:
    return _SCRIPTS


@pytest.fixture
def run_compliance(tmp_path: Path) -> RunComplianceFactory:
    def _run(teams: list[dict], *, scope: dict | None = None) -> RunResult:
        inputs, out = tmp_path / "inputs", tmp_path / "out"
        write_inputs(inputs, teams)
        compliance.compute_violations(inputs, out, scope=scope, repo_root=tmp_path)
        return RunResult(out_dir=out)

    return _run


@pytest.fixture
def run_render(run_compliance: RunComplianceFactory) -> RunRenderFactory:
    def _run(teams: list[dict], *, scope: dict | None = None) -> RenderResult:
        result = run_compliance(teams, scope=scope)
        html_render.render_html(
            result.out_dir / "violations.json", result.out_dir / "report.html"
        )
        return RenderResult(out_dir=result.out_dir)

    return _run


@pytest.fixture
def run_one_sprint(run_compliance: RunComplianceFactory) -> RunOneSprintFactory:
    def _run(issues: list[dict], epics: list[dict], targets: list[dict]) -> RunResult:
        sprint = make_sprint(
            "1",
            "Auto Sprint 1",
            is_current=True,
            issues=issues,
            epics=epics,
            targets=targets,
        )
        return run_compliance([make_team("1", sprints=[sprint])])

    return _run


@pytest.fixture
def mock_response() -> MockResponseFactory:
    def _make(
        status: int, body: dict | None = None, headers: dict | None = None
    ) -> MagicMock:
        resp = MagicMock(spec=requests.Response)
        resp.status_code = status
        resp.headers = headers or {}
        resp.text = json.dumps(body or {})
        resp.url = "https://jira2.workday.com/rest/agile/1.0/board"
        resp.json.return_value = body or {}
        return resp

    return _make


@pytest.fixture
def no_jira_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _TOKEN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
