#!/usr/bin/env python3
"""Validate a TackrBot threat model YAML against the bundled JSON Schema."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

try:
    import jsonschema
except ImportError:  # pragma: no cover
    jsonschema = None  # type: ignore[misc, assignment]


def _repo_skill_refs() -> Path:
    return Path(__file__).resolve().parent.parent / "references"


def load_schema() -> dict:
    path = _repo_skill_refs() / "threat-model-schema.json.txt"
    text = path.read_text(encoding="utf-8")
    return json.loads(text)


def validate_file(yaml_path: Path) -> list[str]:
    """Return a list of error messages; empty means success."""
    errors: list[str] = []
    if jsonschema is None:
        return [
            "jsonschema is not installed. Install dev deps: uv sync --group dev "
            "(or: pip install jsonschema)"
        ]
    try:
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return [f"YAML parse error: {e}"]
    if not isinstance(data, dict):
        return ["Top-level YAML must be a mapping (object)."]

    schema = load_schema()
    validator = jsonschema.Draft7Validator(schema)
    for err in validator.iter_errors(data):
        loc = ".".join(str(p) for p in err.path) or "(root)"
        errors.append(f"{loc}: {err.message}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "yaml_file",
        type=Path,
        help="Path to threat model .yaml file",
    )
    args = parser.parse_args()
    path = args.yaml_file
    if not path.is_file():
        print(f"Not a file: {path}", file=sys.stderr)
        return 2
    errs = validate_file(path)
    if errs:
        print("Validation failed:", file=sys.stderr)
        for e in errs:
            print(f"  {e}", file=sys.stderr)
        return 1
    print("OK: YAML parses and instance matches threat-model-schema.json.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
