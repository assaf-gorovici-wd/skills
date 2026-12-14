import shutil
from datetime import UTC, datetime
from pathlib import Path

import orchestrator
import pytest
from lib import io

_GOLDEN = Path(__file__).resolve().parent / "fixtures" / "golden"
_INPUTS = (
    "identity.json",
    "worked_issues.json",
    "today_issues.json",
    "slack_messages.json",
    "slack_channels.json",
)


def test_run_pipeline_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Fake the only networked step; the rest of the pipeline is pure.
    def _fake_fetch(_args: object, _window: dict, inputs: Path) -> None:
        for name in _INPUTS:
            shutil.copy(_GOLDEN / name, inputs / name)

    monkeypatch.setattr(orchestrator, "_fetch_jira", _fake_fetch)
    args = orchestrator.RunArgs(
        runs_dir=tmp_path / "run", snapshot_date="2026-06-30", print_brief=False
    )
    assert orchestrator.run(args) == 0
    out = tmp_path / "run" / "out"
    assert (
        (out / "standup.md")
        .read_text(encoding="utf-8")
        .startswith("# 📅 Daily — Or Hasson · Stream · 2026-06-30")
    )
    assert (out / "metrics.json").is_file()
    assert (out / "run_meta.json").is_file()


def test_slack_user_id_reads_identity(tmp_path: Path) -> None:
    io.atomic_write(tmp_path / "slack_identity.json", '{"user_id": "U9"}\n')
    assert orchestrator._slack_user_id(tmp_path) == "U9"
    assert orchestrator._slack_user_id(tmp_path / "missing") == ""


def test_fetch_jira_writes_both_input_sets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Sess:
        def __enter__(self) -> "_Sess":
            return self

        def __exit__(self, *_a: object) -> bool:
            return False

    jf = orchestrator.jira_fetcher
    monkeypatch.setattr(jf, "resolve_token", lambda: "tok")
    monkeypatch.setattr(jf, "make_session", lambda _tok: _Sess())
    monkeypatch.setattr(
        jf,
        "fetch_all",
        lambda *a, **k: ({"name": "u", "key": "u"}, [{"key": "W-1"}], [{"key": "T-1"}]),
    )

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    orchestrator._fetch_jira(orchestrator.RunArgs(runs_dir=tmp_path), {}, inputs)

    assert io.load_json(inputs / "worked_issues.json", None) == [{"key": "W-1"}]
    assert io.load_json(inputs / "today_issues.json", None) == [{"key": "T-1"}]
    assert io.load_json(inputs / "identity.json", {})["name"] == "u"


def test_write_run_meta_shape(tmp_path: Path) -> None:
    orchestrator._write_run_meta(tmp_path, datetime.now(UTC), "2026-06-30")
    meta = io.load_json(tmp_path / "run_meta.json", {})
    assert meta["tool"] == "hs-daily"
    assert meta["snapshot_date"] == "2026-06-30"
    assert set(meta) >= {"started_at_utc", "duration_ms", "schema_version", "run_uuid"}
