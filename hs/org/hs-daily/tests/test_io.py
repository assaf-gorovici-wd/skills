from pathlib import Path

import pytest
from lib import io


def test_stable_dumps_sorts_keys_and_html_escapes() -> None:
    out = io.stable_dumps({"b": 1, "a": "<tag> & </tag>"})
    assert out.index('"a"') < out.index('"b"')
    assert "<" not in out and ">" not in out and "&" not in out
    assert "\\u003c" in out and "\\u0026" in out


def test_stable_dumps_is_deterministic() -> None:
    obj = {"z": [3, 1, 2], "a": {"k": "v"}}
    assert io.stable_dumps(obj) == io.stable_dumps(obj)


def test_load_json_missing_returns_default(tmp_path: Path) -> None:
    assert io.load_json(tmp_path / "nope.json", ["default"]) == ["default"]


def test_load_json_corrupt_returns_default(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid", encoding="utf-8")
    assert io.load_json(bad, {}) == {}


def test_atomic_write_roundtrips_and_creates_parent(tmp_path: Path) -> None:
    target = tmp_path / "sub" / "out.json"
    io.atomic_write(target, "hello\n")
    assert target.read_text(encoding="utf-8") == "hello\n"
    assert not list(target.parent.glob("*.tmp"))


def test_atomic_write_removes_temp_on_failure(tmp_path: Path) -> None:
    # write() rejects a non-str, so the write fails after the temp is created.
    with pytest.raises(TypeError):
        io.atomic_write(tmp_path / "out.json", None)  # type: ignore[arg-type]
    assert list(tmp_path.iterdir()) == []
