import hashlib
import json
from pathlib import Path

from lib import compose, windows

_GOLDEN = Path(__file__).resolve().parent / "fixtures" / "golden"
_WINDOW = windows.resolve_window("2026-06-30", 1)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(out_dir: Path) -> dict:
    return compose.compute_brief(_GOLDEN, out_dir, window=_WINDOW, slack_top_n=8)


def test_golden_outputs_are_deterministic_and_parseable(tmp_path: Path) -> None:
    out_a = tmp_path / "a"
    out_b = tmp_path / "b"
    _run(out_a)
    _run(out_b)
    for name in compose.OUTPUTS:
        assert _sha(out_a / name) == _sha(out_b / name), name

    md = (out_a / "standup.md").read_text(encoding="utf-8")
    assert md.startswith("# 📅 Daily — Or Hasson · Stream · 2026-06-30")
    assert "[HSDEV-101](https://jira2.workday.com/browse/HSDEV-101)" in md
    assert "#incidents" in md
    assert md.endswith("\n") and not md.endswith("\n\n")

    payload = json.loads((out_a / "metrics.json").read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["sources"] == {"jira": True, "slack": True}
