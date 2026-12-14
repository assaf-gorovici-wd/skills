import argparse
import json
from pathlib import Path

import pytest
import validate_sprint
from conftest import MockResponseFactory
from lib import _http, compliance, html_render, jira_fetcher
from lib._constants import MAX_PREVIOUS_SPRINTS


def test_every_request_has_timeout(scripts_dir: Path) -> None:
    for name in ("jira_fetcher.py", "_http.py"):
        src = (scripts_dir / "lib" / name).read_text()
        for line in src.splitlines():
            if "sess.get(" in line or "sess.post(" in line:
                assert "timeout=" in line, line


@pytest.mark.usefixtures("no_jira_tokens")
def test_token_resolution_fails_when_env_unset() -> None:
    with pytest.raises(ValueError, match="MCP_JIRA_TOKEN"):
        jira_fetcher.resolve_token()


def test_401_includes_rotate_hint(mock_response: MockResponseFactory) -> None:
    with pytest.raises(PermissionError, match="Rotate at"):
        _http._raise_for_status(mock_response(401), "secret")


def test_raise_for_status_scrubs_token(mock_response: MockResponseFactory) -> None:
    resp = mock_response(403)
    resp.text = "leak super-secret-token here"
    with pytest.raises(PermissionError) as exc_info:
        _http._raise_for_status(resp, "super-secret-token")
    assert "super-secret-token" not in str(exc_info.value)


def test_compliance_raises_when_inputs_missing(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="boards.json missing"):
        compliance.compute_violations(tmp_path / "missing", tmp_path / "out")


def test_ensure_inputs_written_raises_when_boards_missing(tmp_path: Path) -> None:
    import orchestrator

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    with pytest.raises(RuntimeError, match="boards.json was not written"):
        orchestrator._ensure_inputs_written(inputs)


def test_ensure_inputs_written_passes_when_boards_present(tmp_path: Path) -> None:
    import orchestrator

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "boards.json").write_text("[]", encoding="utf-8")
    orchestrator._ensure_inputs_written(inputs)


def test_load_inputs_error_message_mentions_actual_path(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    with pytest.raises(FileNotFoundError) as exc_info:
        compliance.compute_violations(inputs, tmp_path / "out")
    msg = str(exc_info.value)
    assert str(inputs / "boards.json") in msg
    assert "Run validate_sprint.py first" not in msg


def test_build_run_args_resolves_relative_runs_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    ns = validate_sprint._build_parser().parse_args(["--runs-dir", "relative/sub"])
    run_args = validate_sprint._build_run_args(ns)
    assert run_args.runs_dir.is_absolute()
    assert run_args.runs_dir == (tmp_path / "relative" / "sub").resolve()


def test_build_run_args_expands_tilde_runs_dir(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    ns = validate_sprint._build_parser().parse_args(["--runs-dir", "~/work/run-1"])
    run_args = validate_sprint._build_run_args(ns)
    assert run_args.runs_dir == (tmp_path / "work" / "run-1").resolve()


def test_html_render_rejects_unknown_schema(tmp_path: Path) -> None:
    bad = tmp_path / "violations.json"
    bad.write_text(json.dumps({"schema_version": 99, "teams": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="schema_version"):
        html_render.render_html(bad, tmp_path / "out.html")


def test_dedupe_variant_boards_keeps_canonical_over_swimlanes() -> None:
    boards = [
        {
            "id": "15874",
            "name": "x",
            "type": "scrum",
            "group": "Platform",
            "team": "Applicative - with swimlanes",
        },
        {
            "id": "15097",
            "name": "y",
            "type": "scrum",
            "group": "Platform",
            "team": "Applicative",
        },
    ]
    out = jira_fetcher.dedupe_variant_boards(boards)
    assert len(out) == 1
    assert out[0]["id"] == "15097"


@pytest.mark.parametrize(
    ("value", "match"),
    [(-1, ">= 0"), (MAX_PREVIOUS_SPRINTS + 1, f"<= {MAX_PREVIOUS_SPRINTS}")],
)
def test_previous_sprints_bounds(value: int, match: str) -> None:
    args = argparse.Namespace(previous_sprints=value, max_teams=10)
    with pytest.raises(SystemExit, match=match):
        validate_sprint._validate_numeric_args(args)


def test_pick_previous_sprints_warns_on_missing_start_date(
    capsys: pytest.CaptureFixture[str],
) -> None:
    current = {"id": "9", "name": "S-cur", "state": "closed"}
    prev = {"id": "8", "name": "S-prev", "state": "closed", "end_date": "2026-01-01"}
    assert jira_fetcher._pick_previous_sprints([current, prev], current, 3) == []
    err = capsys.readouterr().err
    assert "no start_date" in err
    assert "S-cur" in err


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(None, 0.0), (0, 0.0), (-5, 0.0), ("oops", 0.0), (3600, 1.0), (5400, 1.5)],
)
def test_seconds_to_hours_normalization(seconds: object, expected: float) -> None:
    assert jira_fetcher._seconds_to_hours(seconds) == expected
