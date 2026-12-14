"""
Write UT results back into a "Workday Technical Prerequisites Checklist" .xlsx.

openpyxl/pandas are not guaranteed to be available, so this edits the sheet's
raw XML inside the .xlsx zip directly: locate the target sheet by its visible
tab name, find each row by a description substring in column C (preferring an
exact Unit Test ID match in column A when there is one, but falling back to
description alone since real templates' ID numbering can drift), then patch
the Result (E), Date Validated (F), Note (G), and -- when the update carries a
`param` value -- the bracketed placeholder in column D (e.g. "Req ID :
[Req ID]" becomes "Req ID : [R25-0004]"). Column H is cleared on any row this
module touches: both known template variants sometimes duplicate the
instructional Note placeholder into H, which otherwise survives untouched
next to a real, already-patched G note.

Result values reuse whatever shared-string indices the workbook already has
for "PASS" / "FAIL" / "N/A" (adding new ones only if genuinely missing). New
Date/Note/D text is written as inlineStr cells so sharedStrings.xml never
needs to be touched for them.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape, unescape

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}

# Environment -> visible sheet tab name in the standard checklist template.
SHEET_NAME_BY_ENV = {
    "production": "UT Prod",
    "production_de": "UT Prod",
    "staging": "Unit Test Staging",
    "preprod": "Unit Test IMPL ",  # note: trailing space in the template tab name
    "impl": "Unit Test IMPL ",
}


class ChecklistError(RuntimeError):
    pass


def _load_shared_strings_from_xml(xml_text: str) -> list[str]:
    root = ET.fromstring(xml_text)
    return [
        "".join((t.text or "") for t in si.findall(".//m:t", NS))
        for si in root.findall("m:si", NS)
    ]


def _load_shared_strings(z: zipfile.ZipFile) -> list[str]:
    return _load_shared_strings_from_xml(z.read("xl/sharedStrings.xml").decode("utf-8"))


def _resolve_sheet_name(
    z: zipfile.ZipFile, environment: str, sheet_name: str | None
) -> str:
    """Pick the sheet to patch.

    Explicit --sheet always wins. Otherwise, a workbook with exactly one
    sheet is used as-is -- the newer single-sheet-per-run template (e.g.
    "templateforUTtestingSkill.xlsx") reuses the same "Sheet1" tab for every
    environment and records the environment as free text in the header
    instead of via separate tabs. Multi-sheet workbooks fall back to the
    legacy environment -> tab-name mapping (the "UT Prod" / "Unit Test
    Staging" / "Unit Test IMPL " template).
    """
    if sheet_name:
        return sheet_name
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    sheets = wb.findall(".//m:sheet", NS)
    if len(sheets) == 1:
        return sheets[0].get("name")
    mapped = SHEET_NAME_BY_ENV.get(environment)
    if not mapped:
        raise ChecklistError(
            f"No default sheet mapping for environment '{environment}' -- pass --sheet explicitly"
        )
    return mapped


def _sheet_xml_path(z: zipfile.ZipFile, sheet_name: str) -> str:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rel_ns = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
    target_by_rid = {
        rel.get("Id"): rel.get("Target")
        for rel in rels.findall("r:Relationship", rel_ns)
        if "worksheet" in rel.get("Type", "")
    }
    r_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for sheet in wb.findall(".//m:sheet", NS):
        if sheet.get("name") == sheet_name:
            rid = sheet.get(r_ns)
            target = target_by_rid.get(rid)
            if not target:
                raise ChecklistError(
                    f"Sheet '{sheet_name}' has no worksheet relationship"
                )
            return f"xl/{target}" if not target.startswith("xl/") else target
    available = [s.get("name") for s in wb.findall(".//m:sheet", NS)]
    raise ChecklistError(
        f"Sheet '{sheet_name}' not found. Available sheets: {available}"
    )


def _find_row(
    sheet_xml: str, shared: list[str], test_id: str, match_substring: str
) -> int | None:
    """Find the row number whose column-C value contains match_substring.

    Prefers a row whose column-A value also == test_id, but falls back to the
    first description-only match when no exact (id, description) pair is
    found -- real client checklists have shifted Unit Test ID numbering
    relative to what this script assumes (e.g. a legacy template's RaaS
    section numbered HS-US-21..28 instead of the newer template's HS-US-22..29
    for the exact same eight report rows), which otherwise silently drops
    every result for that section instead of writing it under the row's
    actual ID.
    """
    desc_only_row = None
    for row_match in re.finditer(r'<row r="(\d+)"[^>]*>(.*?)</row>', sheet_xml, re.S):
        row_num, row_body = int(row_match.group(1)), row_match.group(2)
        a_match = re.search(r'<c r="A\d+"[^>]*t="s"><v>(\d+)</v></c>', row_body)
        c_match = re.search(r'<c r="C\d+"[^>]*t="s"><v>(\d+)</v></c>', row_body)
        if not a_match or not c_match:
            continue
        a_val = (
            shared[int(a_match.group(1))] if int(a_match.group(1)) < len(shared) else ""
        )
        c_val = (
            shared[int(c_match.group(1))] if int(c_match.group(1)) < len(shared) else ""
        )
        if match_substring.lower() not in c_val.lower():
            continue
        if a_val == test_id:
            return row_num
        if desc_only_row is None:
            desc_only_row = row_num
    return desc_only_row


def _result_shared_index(shared: list[str], result: str) -> int:
    for i, s in enumerate(shared):
        if s == result:
            return i
    raise ChecklistError(
        f"Shared string '{result}' not found in workbook -- expected PASS/FAIL/N/A "
        "to already exist in this template's sharedStrings.xml"
    )


class _SharedStringPool:
    """Resolves a value to a shared-string index, appending a new entry when
    the workbook has no existing "PASS"/"FAIL"/"N/A" string to reuse.

    Older checklist templates always had at least one filled-in example row
    (or a legend/data-validation list), so an existing index was always
    there to reuse. A genuinely blank template -- e.g. one that only shows
    instructional placeholder text like "PASS/FAIL/ NA" rather than a real
    example value -- has no such string, and _result_shared_index() alone
    would incorrectly hard-fail on it.
    """

    def __init__(self, shared: list[str]):
        self.shared = shared
        self.added: list[str] = []
        self.use_counts: dict[str, int] = {}

    def resolve(self, value: str) -> int:
        for i, s in enumerate(self.shared):
            if s == value:
                return i
        for i, s in enumerate(self.added):
            if s == value:
                self.use_counts[value] += 1
                return len(self.shared) + i
        self.added.append(value)
        self.use_counts[value] = 1
        return len(self.shared) + len(self.added) - 1


def _cell_pattern(ref: str) -> re.Pattern:
    """Match a whole <c r="{ref}" .../> or <c r="{ref}" ...>...</c> element.

    Attribute order (s="..." vs t="...") varies across templates and across
    repeated writes to the same cell, so this matches on the ref alone and
    captures the full attribute string separately -- unlike a pattern anchored
    to `s="(\\d+)"` appearing immediately before `>`, which silently fails (and
    then causes a duplicate-cell insert) once a cell already carries a `t="..."`
    attribute, e.g. after a first patch pass.
    """
    return re.compile(
        rf'<c r="{re.escape(ref)}"((?:\s+[\w:]+="[^"]*")*)\s*(?:/>|>(.*?)</c>)', re.S
    )


def _style_attr(attrs: str) -> str | None:
    m = re.search(r'\bs="(\d+)"', attrs)
    return m.group(1) if m else None


def _cell_has_content(attrs: str, inner: str) -> bool:
    """True if a matched cell (from _cell_pattern) currently holds a value,
    whether a shared-string reference or inline text."""
    if 't="s"' in attrs:
        return bool(re.search(r"<v>\d+</v>", inner))
    return bool(re.search(r"<t[^>]*>[^<]", inner))


def _read_cell_text(sheet_xml: str, shared: list[str], ref: str) -> str | None:
    """Read a cell's current display text, whether it's a shared-string
    reference or inline text. Returns None if the cell isn't present."""
    m = _cell_pattern(ref).search(sheet_xml)
    if not m:
        return None
    attrs, inner = m.group(1), m.group(2) or ""
    if 't="s"' in attrs:
        v = re.search(r"<v>(\d+)</v>", inner)
        idx = int(v.group(1)) if v else None
        return shared[idx] if idx is not None and idx < len(shared) else ""
    t = re.search(r"<t[^>]*>(.*?)</t>", inner, re.S)
    return unescape(t.group(1)) if t else ""


def patch_checklist(
    xlsx_path: str,
    environment: str,
    updates: list[dict],
    date_str: str,
    sheet_name: str | None = None,
) -> str:
    """
    Patch a checklist xlsx in place with test results.

    updates: list of {"id": "HS-US-16", "match": "Get_Candidates", "result": "PASS", "note": "...",
        "param": "C114138"}  # "param" is optional -- substituted into column D's bracketed
        # placeholder (e.g. "Candidate ID:[Candidate ID]" -> "Candidate ID:[C114138]") when present
    sheet_name: overrides the environment -> sheet-name default mapping.
    Returns a summary string. Raises ChecklistError if the sheet or a row can't be found
    (rows that can't be matched are skipped with a warning appended to the summary instead
    of aborting the whole write).
    """
    with zipfile.ZipFile(xlsx_path, "r") as zin:
        target_sheet = _resolve_sheet_name(zin, environment, sheet_name)
        sheet_path = _sheet_xml_path(zin, target_sheet)
        shared = _load_shared_strings(zin)
        sheet_xml = zin.read(sheet_path).decode("utf-8")
        original_infolist = zin.infolist()
        original_data = {
            item.filename: zin.read(item.filename) for item in original_infolist
        }

    pool = _SharedStringPool(shared)
    not_found = []
    patched = 0
    for update in updates:
        row = _find_row(sheet_xml, shared, update["id"], update.get("match", ""))
        if row is None:
            not_found.append(f"{update['id']} ({update.get('match', '')})")
            continue

        # --- E cell (Result) ---
        m = _cell_pattern(f"E{row}").search(sheet_xml)
        if m:
            style = _style_attr(m.group(1))
            style_attr = f' s="{style}"' if style else ""
            new_idx = pool.resolve(update["result"])
            new_cell = f'<c r="E{row}"{style_attr} t="s"><v>{new_idx}</v></c>'
            sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]

        # --- F cell (Date Validated) ---
        m = _cell_pattern(f"F{row}").search(sheet_xml)
        if m:
            style = _style_attr(m.group(1))
            style_attr = f' s="{style}"' if style else ""
            new_cell = f'<c r="F{row}"{style_attr} t="inlineStr"><is><t>{escape(date_str)}</t></is></c>'
            sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]

        # --- G cell (Note) ---
        note = update.get("note", "")
        m = _cell_pattern(f"G{row}").search(sheet_xml)
        if m:
            style = _style_attr(m.group(1))
            style_attr = f' s="{style}"' if style else ""
            new_cell = f'<c r="G{row}"{style_attr} t="inlineStr"><is><t>{escape(note)}</t></is></c>'
            sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]
        else:
            # G cell entirely absent from this row -- insert right after the F cell.
            m2 = _cell_pattern(f"F{row}").search(sheet_xml)
            if m2:
                new_cell = f'<c r="G{row}" s="6" t="inlineStr"><is><t>{escape(note)}</t></is></c>'
                sheet_xml = sheet_xml[: m2.end()] + new_cell + sheet_xml[m2.end() :]

        # --- D cell (parameter placeholder, e.g. "Req ID : [Req ID]") ---
        # Only touched when the update carries an actual value to substitute --
        # WebService API rows have a static "Domain/Data field accessible"
        # description in D with no bracketed placeholder to fill.
        param = update.get("param")
        if param:
            current = _read_cell_text(sheet_xml, shared, f"D{row}")
            if current and "[" in current and "]" in current:
                # A plain-string repl is interpreted as a backreference
                # template (\1, \g<name>) by re.sub -- a param value that
                # happens to contain a backslash-digit sequence would raise
                # re.error at write time. A callable repl is used literally.
                new_text = re.sub(
                    r"\[[^\]]*\]", lambda _: f"[{param}]", current, count=1
                )
                m = _cell_pattern(f"D{row}").search(sheet_xml)
                if m:
                    style = _style_attr(m.group(1))
                    style_attr = f' s="{style}"' if style else ""
                    new_cell = (
                        f'<c r="D{row}"{style_attr} t="inlineStr">'
                        f"<is><t>{escape(new_text)}</t></is></c>"
                    )
                    sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]

        # --- H cell (some templates duplicate the Note placeholder into H) ---
        # H never carries independent content in either known template shape,
        # so any row we patch gets its H cell cleared rather than left showing
        # stale instructional text next to a real, already-patched G note.
        m = _cell_pattern(f"H{row}").search(sheet_xml)
        if m and _cell_has_content(m.group(1), m.group(2) or ""):
            style = _style_attr(m.group(1))
            style_attr = f' s="{style}"' if style else ""
            new_cell = f'<c r="H{row}"{style_attr}/>'
            sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]

        patched += 1

    ET.fromstring(sheet_xml)  # fail loudly here rather than writing a corrupt xlsx

    if pool.added:
        ss_xml = original_data["xl/sharedStrings.xml"].decode("utf-8")
        additions = "".join(f"<si><t>{escape(v)}</t></si>" for v in pool.added)
        ss_xml = ss_xml.replace("</sst>", additions + "</sst>", 1)
        total_new_uses = sum(pool.use_counts.values())

        def _bump(attr: str, amount: int, xml: str) -> str:
            m = re.search(rf'\b{attr}="(\d+)"', xml)
            if not m:
                return xml
            return (
                xml[: m.start()]
                + f'{attr}="{int(m.group(1)) + amount}"'
                + xml[m.end() :]
            )

        ss_xml = _bump("uniqueCount", len(pool.added), ss_xml)
        ss_xml = _bump("count", total_new_uses, ss_xml)
        ET.fromstring(ss_xml)  # fail loudly here rather than writing a corrupt xlsx
        original_data["xl/sharedStrings.xml"] = ss_xml.encode("utf-8")

    with zipfile.ZipFile(xlsx_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in original_infolist:
            data = (
                sheet_xml.encode("utf-8")
                if item.filename == sheet_path
                else original_data[item.filename]
            )
            zout.writestr(item, data)

    summary = f"Patched {patched}/{len(updates)} row(s) in sheet '{target_sheet}'."
    if pool.added:
        summary += f" Added new shared string(s): {', '.join(pool.added)}."
    if not_found:
        summary += f" Could not locate row for: {', '.join(not_found)}."
    return summary


# Environment key -> display text for the header's "Tenant:" cell.
ENVIRONMENT_DISPLAY = {
    "production": "Production",
    "production_de": "Production DE",
    "staging": "Staging",
    "preprod": "Preprod / IMPL",
    "impl": "Preprod / IMPL",
}

# Header cell refs in the standard checklist template's title block (rows 1-5,
# same layout in both the multi-sheet-per-environment template and the
# single-sheet-per-run template).
_HEADER_CELL_REFS = {
    "tenant": "B2",
    "account": "B3",
    "date_executed": "B4",
    "tested_by": "B5",
}


def patch_header(
    xlsx_path: str,
    environment: str,
    account: str,
    date_str: str,
    tested_by: str,
    sheet_name: str | None = None,
) -> str:
    """Fill in the checklist's title block: Tenant, Account, Date Executed, Tested by.

    Uses the same environment -> sheet resolution as patch_checklist, so it
    can be called against the same target sheet whether or not --sheet was
    passed explicitly.
    """
    values = {
        _HEADER_CELL_REFS["tenant"]: ENVIRONMENT_DISPLAY.get(environment, environment),
        _HEADER_CELL_REFS["account"]: account,
        _HEADER_CELL_REFS["date_executed"]: date_str,
        _HEADER_CELL_REFS["tested_by"]: tested_by,
    }

    with zipfile.ZipFile(xlsx_path, "r") as zin:
        target_sheet = _resolve_sheet_name(zin, environment, sheet_name)
        sheet_path = _sheet_xml_path(zin, target_sheet)
        sheet_xml = zin.read(sheet_path).decode("utf-8")
        original_infolist = zin.infolist()
        original_data = {
            item.filename: zin.read(item.filename) for item in original_infolist
        }

    patched = 0
    for ref, value in values.items():
        m = _cell_pattern(ref).search(sheet_xml)
        if not m:
            continue
        style = _style_attr(m.group(1))
        style_attr = f' s="{style}"' if style else ""
        new_cell = f'<c r="{ref}"{style_attr} t="inlineStr"><is><t>{escape(value)}</t></is></c>'
        sheet_xml = sheet_xml[: m.start()] + new_cell + sheet_xml[m.end() :]
        patched += 1

    ET.fromstring(sheet_xml)  # fail loudly here rather than writing a corrupt xlsx

    with zipfile.ZipFile(xlsx_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in original_infolist:
            data = (
                sheet_xml.encode("utf-8")
                if item.filename == sheet_path
                else original_data[item.filename]
            )
            zout.writestr(item, data)

    return f"Patched {patched}/{len(values)} header cell(s) in sheet '{target_sheet}'."
