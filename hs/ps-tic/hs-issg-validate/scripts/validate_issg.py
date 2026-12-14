#!/usr/bin/env python3
"""Validate a Workday ISSG security export against the HiredScore template."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

DOMAIN_SHEET_CANDIDATES = ["Domain Security Policy Permissi", "Sheet1"]
BP_SHEET_CANDIDATES = ["Business Process Security Polic", "Sheet2"]

# A broader operation grants everything a narrower one would: "Get and Put"
# covers "Get Only", and "View and Modify" covers "View Only". A client
# holding the broader operation satisfies a template requirement for the
# narrower one.
OPERATIONS_SATISFYING = {
    "Get Only": {"Get Only", "Get and Put"},
    "View Only": {"View Only", "View and Modify"},
}

ASSETS_DIR = Path(__file__).parent.parent / "assets"
DEFAULT_TEMPLATE = ASSETS_DIR / "ISSG_HiredScore Template.xlsx"

HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(bold=True, color="FFFFFF")
SUBHEADER_FILL = PatternFill("solid", fgColor="D6E4F0")
SUBHEADER_FONT = Font(bold=True, color="1F4E79")
MISSING_FILL = PatternFill("solid", fgColor="FFE0E0")
MISMATCH_FILL = PatternFill("solid", fgColor="FFF3CD")
OK_FILL = PatternFill("solid", fgColor="E2EFDA")
OK_FONT = Font(bold=True, color="375623")


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class MissingEntry:
    name: str
    required_ops: list[str]


@dataclass
class MismatchedEntry:
    name: str
    expected_ops: list[str]
    actual_ops: list[str]
    missing_ops: list[str]


@dataclass
class ComparisonResult:
    missing: list[MissingEntry] = field(default_factory=list)
    mismatched: list[MismatchedEntry] = field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        return bool(self.missing or self.mismatched)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@contextmanager
def _open_workbook(path: Path) -> Generator[Workbook]:
    wb = openpyxl.load_workbook(path, data_only=True)
    try:
        yield wb
    finally:
        wb.close()


def _find_sheet(
    wb: Workbook,
    candidates: list[str],
    fallback_keywords: list[str],
) -> Worksheet | None:
    for name in candidates:
        if name in wb.sheetnames:
            return wb[name]
    for name in wb.sheetnames:
        if any(kw in name.lower() for kw in fallback_keywords):
            return wb[name]
    return None


def _cell_str(row: tuple, index: int) -> str:
    return (
        str(row[index]).strip() if len(row) > index and row[index] is not None else ""
    )


def parse_domain_permissions(
    path: Path,
) -> tuple[dict[str, set[str]], set[str]] | tuple[None, None]:
    with _open_workbook(path) as wb:
        ws = _find_sheet(wb, DOMAIN_SHEET_CANDIDATES, ["domain security", "domain"])
        if ws is None:
            return None, None
        rows = list(ws.iter_rows(values_only=True))

    header_row = next(
        (
            i
            for i, row in enumerate(rows)
            if _cell_str(row, 0).lower() == "operation"
            and _cell_str(row, 1).lower().startswith("domain security policy")
        ),
        None,
    )
    if header_row is None:
        print(f"Warning: Could not find domain header row in {path}", file=sys.stderr)
        return {}, set()

    domain_map: dict[str, set[str]] = {}
    inheriting_set: set[str] = set()

    for row in rows[header_row + 1 :]:
        operation = _cell_str(row, 0)
        domain = _cell_str(row, 1)
        inheriting = _cell_str(row, 2)

        if not operation or not domain:
            continue

        domain_map.setdefault(domain, set()).add(operation)

        for part in re.split(r"\r?\n\r?\n|\r\r|\n\n", inheriting):
            if stripped := part.strip():
                inheriting_set.add(stripped)

    return domain_map, inheriting_set


def parse_bp_permissions(path: Path) -> dict[str, set[str]] | None:
    with _open_workbook(path) as wb:
        ws = _find_sheet(
            wb, BP_SHEET_CANDIDATES, ["business process", "bp security", " bp"]
        )
        if ws is None:
            return None
        rows = list(ws.iter_rows(values_only=True))
        sheet_name = ws.title

    header_row = next(
        (
            i
            for i, row in enumerate(rows)
            if _cell_str(row, 0).lower() == "operation"
            and _cell_str(row, 1).lower() == "business process type"
        ),
        None,
    )
    if header_row is None:
        print(
            f"Warning: Found sheet '{sheet_name}' but could not locate BP header row in {path.name}",
            file=sys.stderr,
        )
        return {}

    bp_map: dict[str, set[str]] = {}
    for row in rows[header_row + 1 :]:
        operation = _cell_str(row, 0)
        bp_type = _cell_str(row, 1)
        if operation and bp_type:
            bp_map.setdefault(bp_type, set()).add(operation)

    return bp_map


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def _compare(
    template_map: dict[str, set[str]],
    client_map: dict[str, set[str]],
    excluded: set[str] | None = None,
) -> ComparisonResult:
    excluded = excluded or set()
    result = ComparisonResult()

    for name, expected_ops in template_map.items():
        if name not in client_map:
            if name not in excluded:
                result.missing.append(
                    MissingEntry(name=name, required_ops=sorted(expected_ops))
                )
        else:
            actual_ops = client_map[name]
            missing_ops = {
                op
                for op in expected_ops
                if not OPERATIONS_SATISFYING.get(op, {op}) & actual_ops
            }
            if missing_ops:
                result.mismatched.append(
                    MismatchedEntry(
                        name=name,
                        expected_ops=sorted(expected_ops),
                        actual_ops=sorted(actual_ops),
                        missing_ops=sorted(missing_ops),
                    )
                )

    return result


def compare_domains(
    template_map: dict[str, set[str]],
    client_map: dict[str, set[str]],
    client_inheriting: set[str],
) -> ComparisonResult:
    return _compare(template_map, client_map, excluded=client_inheriting)


def compare_bp(
    template_map: dict[str, set[str]],
    client_map: dict[str, set[str]],
) -> ComparisonResult:
    return _compare(template_map, client_map)


# ---------------------------------------------------------------------------
# Console output
# ---------------------------------------------------------------------------


def _table(headers: list[str], rows: list[tuple]) -> None:
    widths = [
        max(len(h), max((len(str(r[i])) for r in rows), default=0))
        for i, h in enumerate(headers)
    ]
    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    fmt = "|" + "|".join(f" {{:<{w}}} " for w in widths) + "|"
    print(sep)
    print(fmt.format(*headers))
    print(sep)
    for row in rows:
        print(fmt.format(*[str(c) for c in row]))
    print(sep)


def _print_results(
    result: ComparisonResult,
    ok_message: str,
    missing_title: str,
    missing_headers: list[str],
    mismatched_title: str,
    mismatched_headers: list[str],
    missing_row: Callable[[int, MissingEntry], tuple],
    mismatched_row: Callable[[int, MismatchedEntry], tuple],
) -> None:
    if not result.has_issues:
        print(f"\n✓ {ok_message}")
        return

    sorted_missing = sorted(result.missing, key=lambda x: x.name)
    sorted_mismatched = sorted(result.mismatched, key=lambda x: x.name)

    if result.missing:
        print(f"\n{missing_title}\n")
        _table(
            missing_headers,
            [missing_row(i, e) for i, e in enumerate(sorted_missing, 1)],
        )

    if result.mismatched:
        print(f"\n{mismatched_title}\n")
        _table(
            mismatched_headers,
            [mismatched_row(i, e) for i, e in enumerate(sorted_mismatched, 1)],
        )

    print(
        f"\nSummary: {len(result.missing)} missing entries, "
        f"{len(result.mismatched)} with wrong/missing operations."
    )


def print_domain_results(result: ComparisonResult) -> None:
    _print_results(
        result,
        ok_message="All domain security permissions match the HiredScore template.",
        missing_title=f"TABLE 1 — Missing Domain Entries ({len(result.missing)} missing)",
        missing_headers=["#", "Domain", "Required Operations"],
        mismatched_title=f"TABLE 2 — Missing Operations ({len(result.mismatched)} domains affected)",
        mismatched_headers=["#", "Domain", "Expected", "Client Has", "Missing"],
        missing_row=lambda i, e: (i, e.name, ", ".join(e.required_ops)),
        mismatched_row=lambda i, e: (
            i,
            e.name,
            ", ".join(e.expected_ops),
            ", ".join(e.actual_ops),
            ", ".join(e.missing_ops),
        ),
    )


def print_bp_results(result: ComparisonResult) -> None:
    _print_results(
        result,
        ok_message="All business process permissions match the HiredScore template.",
        missing_title=f"TABLE 1 — Missing Business Process Entries ({len(result.missing)} missing)",
        missing_headers=["#", "Business Process Type", "Required Operations"],
        mismatched_title=f"TABLE 2 — Missing BP Operations ({len(result.mismatched)} types affected)",
        mismatched_headers=[
            "#",
            "Business Process Type",
            "Expected",
            "Client Has",
            "Missing",
        ],
        missing_row=lambda i, e: (i, e.name, ", ".join(e.required_ops)),
        mismatched_row=lambda i, e: (
            i,
            e.name,
            ", ".join(e.expected_ops),
            ", ".join(e.actual_ops),
            ", ".join(e.missing_ops),
        ),
    )


# ---------------------------------------------------------------------------
# Excel export
# ---------------------------------------------------------------------------


def _resolve_output_path(path: Path) -> Path:
    if not path.exists():
        return path
    i = 1
    while True:
        candidate = path.parent / f"{path.stem}_{i}{path.suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def _write_section_header(ws: Worksheet, row: int, text: str, num_cols: int) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=num_cols)
    cell = ws.cell(row=row, column=1, value=text)
    cell.fill = HEADER_FILL
    cell.font = HEADER_FONT
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 20
    return row + 1


def _write_column_headers(ws: Worksheet, row: int, headers: list[str]) -> int:
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=h)
        cell.fill = SUBHEADER_FILL
        cell.font = SUBHEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 18
    return row + 1


def _style_data_row(ws: Worksheet, row: int, values: list, fill: PatternFill) -> None:
    for col, value in enumerate(values, 1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.fill = fill
        cell.alignment = Alignment(wrap_text=True)


def _auto_width(ws: Worksheet) -> None:
    for col in ws.columns:
        if not col:
            continue
        col_letter = get_column_letter(col[0].column)
        max_len = max((len(str(cell.value or "")) for cell in col), default=0)
        ws.column_dimensions[col_letter].width = min(max_len + 4, 60)


def _write_tab_missing_error(ws: Worksheet, message: str, num_cols: int = 3) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=num_cols)
    cell = ws.cell(row=1, column=1, value=f"ERROR: {message}")
    cell.fill = MISSING_FILL
    cell.font = Font(bold=True, color="CC0000")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 20
    ws.column_dimensions["A"].width = max(len(message) + 10, 60)


def _write_result_section(
    ws: Worksheet,
    row: int,
    result: ComparisonResult,
    missing_title: str,
    missing_headers: list[str],
    mismatched_title: str,
    mismatched_headers: list[str],
    missing_row: Callable[[int, MissingEntry], list],
    mismatched_row: Callable[[int, MismatchedEntry], list],
) -> int:
    row = _write_section_header(ws, row, missing_title, len(missing_headers))
    if result.missing:
        row = _write_column_headers(ws, row, missing_headers)
        for i, e in enumerate(sorted(result.missing, key=lambda x: x.name), 1):
            _style_data_row(ws, row, missing_row(i, e), MISSING_FILL)
            row += 1
    else:
        cell = ws.cell(row=row, column=1, value="✓ No missing entries.")
        cell.font = OK_FONT
        cell.fill = OK_FILL
        row += 1

    row += 1

    row = _write_section_header(ws, row, mismatched_title, len(mismatched_headers))
    if result.mismatched:
        row = _write_column_headers(ws, row, mismatched_headers)
        for i, e in enumerate(sorted(result.mismatched, key=lambda x: x.name), 1):
            _style_data_row(ws, row, mismatched_row(i, e), MISMATCH_FILL)
            row += 1
    else:
        cell = ws.cell(row=row, column=1, value="✓ No operation mismatches.")
        cell.font = OK_FONT
        cell.fill = OK_FILL
        row += 1

    return row


def export_to_excel(
    output_path: str | Path,
    client_path: Path,
    check: str,
    domain_result: ComparisonResult | None = None,
    bp_result: ComparisonResult | None = None,
    domains_tab_missing: bool = False,
    bp_tab_missing: bool = False,
) -> None:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    if check in ("domains", "all"):
        ws = wb.create_sheet("Domain Security")
        if domains_tab_missing:
            _write_tab_missing_error(
                ws,
                f"Domain security permissions tab is missing in {client_path.name}",
                num_cols=3,
            )
        else:
            result = domain_result or ComparisonResult()
            _write_result_section(
                ws,
                row=1,
                result=result,
                missing_title=f"TABLE 1 — Missing Domain Entries ({len(result.missing)} missing)",
                missing_headers=["#", "Domain", "Required Operations"],
                mismatched_title=f"TABLE 2 — Missing Operations ({len(result.mismatched)} domains affected)",
                mismatched_headers=["#", "Domain", "Expected", "Client Has", "Missing"],
                missing_row=lambda i, e: [i, e.name, ", ".join(e.required_ops)],
                mismatched_row=lambda i, e: [
                    i,
                    e.name,
                    ", ".join(e.expected_ops),
                    ", ".join(e.actual_ops),
                    ", ".join(e.missing_ops),
                ],
            )
        _auto_width(ws)

    if check in ("bp", "all"):
        ws = wb.create_sheet("Business Process")
        if bp_tab_missing:
            _write_tab_missing_error(
                ws,
                f"Business process permissions tab is missing in {client_path.name}",
                num_cols=3,
            )
        else:
            result = bp_result or ComparisonResult()
            _write_result_section(
                ws,
                row=1,
                result=result,
                missing_title=f"TABLE 1 — Missing BP Entries ({len(result.missing)} missing)",
                missing_headers=["#", "Business Process Type", "Required Operations"],
                mismatched_title=f"TABLE 2 — Missing BP Operations ({len(result.mismatched)} types affected)",
                mismatched_headers=[
                    "#",
                    "Business Process Type",
                    "Expected",
                    "Client Has",
                    "Missing",
                ],
                missing_row=lambda i, e: [i, e.name, ", ".join(e.required_ops)],
                mismatched_row=lambda i, e: [
                    i,
                    e.name,
                    ", ".join(e.expected_ops),
                    ", ".join(e.actual_ops),
                    ", ".join(e.missing_ops),
                ],
            )
        _auto_width(ws)

    final_path = _resolve_output_path(Path(output_path))
    wb.save(final_path)
    print(f"\nExcel report saved to: {final_path}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate a Workday ISSG export against the HiredScore template."
    )
    parser.add_argument(
        "--client", required=True, help="Path to client Workday ISSG export (.xlsx)"
    )
    parser.add_argument(
        "--template",
        default=str(DEFAULT_TEMPLATE),
        help="Path to HiredScore template (.xlsx)",
    )
    parser.add_argument(
        "--check",
        choices=["domains", "bp", "all"],
        default="domains",
        help="Which comparison to run (default: domains)",
    )
    parser.add_argument(
        "--output",
        nargs="?",
        const="",
        default=None,
        help="Save results to this Excel file path (.xlsx). If the flag is given "
        "with no path, defaults to ~/Downloads/<client-stem>_report.xlsx.",
    )
    args = parser.parse_args()

    client_path = Path(args.client)
    template_path = Path(args.template)

    output_path: Path | None = None
    if args.output is not None:
        output_path = (
            Path(args.output).expanduser()
            if args.output
            else Path.home() / "Downloads" / f"{client_path.stem}_report.xlsx"
        )

    if not client_path.exists():
        print(f"Error: Client file not found: {client_path}", file=sys.stderr)
        sys.exit(2)
    if not template_path.exists():
        print(f"Error: Template file not found: {template_path}", file=sys.stderr)
        sys.exit(2)

    has_issues = False
    domains_tab_missing = False
    bp_tab_missing = False
    domain_result = ComparisonResult()
    bp_result = ComparisonResult()

    if args.check in ("domains", "all"):
        t_map, _ = parse_domain_permissions(template_path)
        if not t_map:
            print(
                f"Error: Domain security tab missing in template {template_path.name}",
                file=sys.stderr,
            )
            sys.exit(2)
        c_map, c_inheriting = parse_domain_permissions(client_path)
        if not c_map:
            print(
                f"Error: Domain security permissions tab is missing in {client_path.name}",
                file=sys.stderr,
            )
            if args.check == "all":
                domains_tab_missing = True
                has_issues = True
            else:
                sys.exit(2)
        else:
            print("Checking domain security permissions...")
            print(f"  Template : {template_path}")
            print(f"  Client   : {client_path}\n")
            domain_result = compare_domains(t_map, c_map, c_inheriting)
            print_domain_results(domain_result)
            if domain_result.has_issues:
                has_issues = True

    if args.check in ("bp", "all"):
        t_bp = parse_bp_permissions(template_path)
        if not t_bp:
            print(
                f"Error: Business process tab missing in template {template_path.name}",
                file=sys.stderr,
            )
            sys.exit(2)
        c_bp = parse_bp_permissions(client_path)
        if not c_bp:
            print(
                f"Error: Business process permissions tab is missing in {client_path.name}",
                file=sys.stderr,
            )
            if args.check == "all":
                bp_tab_missing = True
                has_issues = True
            else:
                sys.exit(2)
        else:
            print("\nChecking business process permissions...")
            print(f"  Template : {template_path}")
            print(f"  Client   : {client_path}\n")
            bp_result = compare_bp(t_bp, c_bp)
            print_bp_results(bp_result)
            if bp_result.has_issues:
                has_issues = True

    if output_path:
        export_to_excel(
            output_path,
            client_path,
            args.check,
            domain_result=domain_result,
            bp_result=bp_result,
            domains_tab_missing=domains_tab_missing,
            bp_tab_missing=bp_tab_missing,
        )

    sys.exit(2 if (domains_tab_missing or bp_tab_missing) else (1 if has_issues else 0))


if __name__ == "__main__":
    main()
