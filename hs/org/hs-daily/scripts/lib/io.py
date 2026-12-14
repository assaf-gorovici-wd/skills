import json
import tempfile
from pathlib import Path

_HTML_ESCAPES = (
    ("<", "\\u003c"),
    (">", "\\u003e"),
    ("&", "\\u0026"),
    ("\u2028", "\\u2028"),
    ("\u2029", "\\u2029"),
)


def atomic_write(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fh = tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="\n",
        dir=target.parent,
        prefix=target.name + ".",
        suffix=".tmp",
        delete=False,
    )
    tmp = Path(fh.name)
    try:
        with fh:
            fh.write(text)
        tmp.replace(target)
    finally:
        # On success the temp was renamed onto the target; on failure this
        # removes the partial temp instead of leaking it.
        tmp.unlink(missing_ok=True)


def stable_dumps(obj: object) -> str:
    out = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for src, dst in _HTML_ESCAPES:
        out = out.replace(src, dst)
    return out


def load_json(path: Path, default: object) -> object:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default
