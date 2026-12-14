import json

_HTML_ESCAPES = (
    ("<", "\\u003c"),
    (">", "\\u003e"),
    ("&", "\\u0026"),
    ("\u2028", "\\u2028"),
    ("\u2029", "\\u2029"),
)


def stable_dumps(obj: object) -> str:
    out = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for src, dst in _HTML_ESCAPES:
        out = out.replace(src, dst)
    return out
