from pathlib import Path

import daily
import pytest
from lib import compose, jira_fetcher, windows


def test_token_resolution_fails_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in jira_fetcher.TOKEN_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValueError, match="MCP_JIRA_TOKEN"):
        jira_fetcher.resolve_token()


@pytest.mark.parametrize(
    ("flag", "value", "match"),
    [
        ("--lookback", "0", "lookback"),
        ("--lookback", "99", "lookback"),
        ("--slack-top-n", "0", "slack-top-n"),
    ],
)
def test_numeric_bounds(flag: str, value: str, match: str) -> None:
    args = daily._build_parser().parse_args([flag, value])
    with pytest.raises(ValueError, match=match):
        daily._validate_numeric_args(args)


def test_build_run_args_resolves_relative_runs_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    ns = daily._build_parser().parse_args(["--runs-dir", "relative/run"])
    run_args = daily._build_run_args(ns)
    assert run_args.runs_dir == (tmp_path / "relative" / "run").resolve()


def test_compute_brief_is_graceful_when_inputs_missing(tmp_path: Path) -> None:
    window = windows.resolve_window("2026-06-30", 1)
    brief = compose.compute_brief(tmp_path / "missing", tmp_path / "out", window=window)
    assert brief["totals"]["yesterday_count"] == 0
    assert brief["sources"]["slack"] is False
    md = (tmp_path / "out" / "standup.md").read_text(encoding="utf-8")
    assert "_Nothing logged in Jira for this window._" in md


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (LookupError(), 3),
        (FileNotFoundError(), 4),
        (RuntimeError(), 8),
        (ValueError(), 5),
        (PermissionError(), 5),
    ],
)
def test_exit_for_maps_exception_to_code(exc: Exception, code: int) -> None:
    assert daily._exit_for(exc) == code


def test_main_maps_upstream_error_to_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(_run_args: object) -> int:
        raise LookupError("no such user")

    monkeypatch.setattr(daily, "run", _boom)
    assert daily.main(["--user", "ghost"]) == 3
