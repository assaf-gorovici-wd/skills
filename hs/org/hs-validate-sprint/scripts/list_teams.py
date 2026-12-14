import argparse
import json
import sys
from pathlib import Path

from lib.exit_codes import ExitCode
from lib.stable_json import stable_dumps


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="List groups and teams from a fetched boards.json"
    )
    p.add_argument("--inputs-dir", default="runs/latest/inputs", help="path to inputs/")
    p.add_argument(
        "--json", action="store_true", help="emit JSON instead of plain table"
    )
    return p.parse_args(argv)


def _load_boards(inputs_dir: Path) -> list[dict]:
    boards_path = inputs_dir / "boards.json"
    if not boards_path.is_file():
        raise FileNotFoundError(f"boards.json not found at {boards_path}")
    raw = json.loads(boards_path.read_text(encoding="utf-8"))
    return [
        {
            "group": b.get("group") or "",
            "team": b.get("team") or "",
            "board_id": str(b.get("id") or ""),
            "board_name": b.get("name") or "",
        }
        for b in raw
    ]


def _format_table(rows: list[dict]) -> str:
    if not rows:
        return "(no boards)"
    keys = list(rows[0])
    widths = {k: max(len(k), *(len(str(r[k])) for r in rows)) for k in keys}
    header = "  ".join(k.ljust(widths[k]) for k in keys)
    separator = "  ".join("-" * widths[k] for k in keys)
    body = "\n".join("  ".join(str(r[k]).ljust(widths[k]) for k in keys) for r in rows)
    return f"{header}\n{separator}\n{body}"


def _format_json(rows: list[dict]) -> str:
    return stable_dumps(rows)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        boards = _load_boards(Path(args.inputs_dir))
    except FileNotFoundError as exc:
        print(f"list_teams: {exc}", file=sys.stderr)
        return ExitCode.FILE_NOT_FOUND
    rows = sorted(boards, key=lambda r: (r["group"], r["team"]))
    output = _format_json(rows) if args.json else _format_table(rows)
    sys.stdout.write(output + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    sys.exit(main())
