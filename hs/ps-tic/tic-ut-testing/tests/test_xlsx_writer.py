"""Unit tests for tic-ut-testing xlsx_writer.py (pure-function parts only -- no real xlsx fixture)."""

from __future__ import annotations

import importlib.util
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "xlsx_writer.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("xlsx_writer", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["xlsx_writer"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def xw():
    return _load_module()


SAMPLE_SHEET_XML = (
    '<row r="19"><c r="A19" s="17" t="s"><v>0</v></c><c r="C19" s="18" t="s"><v>1</v></c>'
    '<c r="E19" s="20" t="s"><v>2</v></c><c r="F19" s="3"/><c r="G19" s="17"/></row>'
    '<row r="20"><c r="A20" s="17" t="s"><v>0</v></c><c r="C20" s="18" t="s"><v>3</v></c>'
    '<c r="E20" s="20" t="s"><v>2</v></c><c r="F20" s="3"/><c r="G20" s="17"/></row>'
)
SAMPLE_SHARED = [
    "HS-US-04",
    "Get_Integration_Systems",
    "N/A",
    "Get_Organizations",
    "PASS",
    "FAIL",
]


def test_find_row_matches_id_and_description(xw):
    row = xw._find_row(
        SAMPLE_SHEET_XML, SAMPLE_SHARED, "HS-US-04", "Get_Integration_Systems"
    )
    assert row == 19


def test_find_row_disambiguates_duplicate_ids(xw):
    """Same Unit Test ID appears twice in a real checklist -- description substring must disambiguate."""
    row = xw._find_row(SAMPLE_SHEET_XML, SAMPLE_SHARED, "HS-US-04", "Get_Organizations")
    assert row == 20


def test_find_row_no_match_returns_none(xw):
    assert xw._find_row(SAMPLE_SHEET_XML, SAMPLE_SHARED, "HS-US-99", "nothing") is None


# A real client checklist (Fortra production) numbers its RaaS section
# HS-US-21..28, one lower than the newer template's HS-US-22..29 that this
# script's `id` values assume for the exact same eight report rows.
SHIFTED_ID_SHEET_XML = (
    '<row r="41"><c r="A41" s="17" t="s"><v>0</v></c><c r="C41" s="18" t="s"><v>1</v></c>'
    '<c r="E41" s="20" t="s"><v>2</v></c><c r="F41" s="3"/><c r="G41" s="17"/></row>'
)
SHIFTED_ID_SHARED = [
    "HS-US-21",
    "HiredScore Requisition Association",
    "N/A",
]


def test_find_row_falls_back_to_description_when_id_numbering_shifted(xw):
    """The script emits id="HS-US-22" for this check, but the real template
    row is "HS-US-21" -- the description substring alone must still resolve
    it instead of dropping the result as "not found".
    """
    row = xw._find_row(
        SHIFTED_ID_SHEET_XML,
        SHIFTED_ID_SHARED,
        "HS-US-22",
        "HiredScore Requisition Association",
    )
    assert row == 41


def test_find_row_prefers_exact_id_match_over_description_only(xw):
    """When both an exact (id, description) row and a description-only row
    exist, the exact match must win."""
    sheet_xml = (
        '<row r="19"><c r="A19" s="17" t="s"><v>3</v></c><c r="C19" s="18" t="s"><v>1</v></c>'
        '<c r="E19" s="20" t="s"><v>2</v></c><c r="F19" s="3"/><c r="G19" s="17"/></row>'
        '<row r="41"><c r="A41" s="17" t="s"><v>0</v></c><c r="C41" s="18" t="s"><v>1</v></c>'
        '<c r="E41" s="20" t="s"><v>2</v></c><c r="F41" s="3"/><c r="G41" s="17"/></row>'
    )
    shared = ["HS-US-21", "HiredScore Requisition Association", "N/A", "HS-US-22"]
    row = xw._find_row(
        sheet_xml, shared, "HS-US-22", "HiredScore Requisition Association"
    )
    assert row == 19


def test_result_shared_index_found(xw):
    assert xw._result_shared_index(SAMPLE_SHARED, "PASS") == 4


def test_result_shared_index_missing_raises(xw):
    with pytest.raises(xw.ChecklistError):
        xw._result_shared_index(SAMPLE_SHARED, "BLOCKED")


def test_sheet_name_by_env_defaults(xw):
    assert xw.SHEET_NAME_BY_ENV["production"] == "UT Prod"
    assert xw.SHEET_NAME_BY_ENV["staging"] == "Unit Test Staging"
    assert xw.SHEET_NAME_BY_ENV["preprod"] == "Unit Test IMPL "


def _build_fixture_xlsx(path: Path) -> None:
    """Minimal real .xlsx with one row whose G cell already carries example
    text as a shared string (`s="1" t="s"`, i.e. the style attribute appears
    *before* the type attribute) -- the exact shape that broke the old
    attribute-order-anchored regex.
    """
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    workbook_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{ns}" xmlns:r="{r_ns}">'
        '<sheets><sheet name="UT Prod" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    shared_strings_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="{ns}" count="4" uniqueCount="4">'
        "<si><t>HS-US-04</t></si><si><t>Get_Integration_Systems</t></si>"
        "<si><t>PASS</t></si><si><t>N/A</t></si></sst>"
    )
    sheet_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{ns}"><sheetData>'
        '<row r="19">'
        '<c r="A19" s="1" t="s"><v>0</v></c>'
        '<c r="C19" s="1" t="s"><v>1</v></c>'
        '<c r="E19" s="1"/>'
        '<c r="F19" s="1"/>'
        '<c r="G19" s="1" t="s"><v>3</v></c>'
        "</row>"
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        z.writestr("xl/sharedStrings.xml", shared_strings_xml)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _build_fixture_xlsx_with_d_and_h(path: Path) -> None:
    """A row shaped like the real blank template: column D holds a bracketed
    parameter placeholder ("Req ID : [Req ID]"), and column H duplicates the
    instructional Note placeholder that also appears in G.
    """
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    workbook_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{ns}" xmlns:r="{r_ns}">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    shared_strings_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="{ns}" count="3" uniqueCount="3">'
        "<si><t>HS-US-22</t></si><si><t>HiredScore Requisition Association</t></si>"
        "<si><t>PASS/FAIL/ NA</t></si></sst>"
    )
    sheet_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{ns}"><sheetData>'
        '<row r="19">'
        '<c r="A19" s="1" t="s"><v>0</v></c>'
        '<c r="C19" s="1" t="s"><v>1</v></c>'
        '<c r="D19" s="1" t="inlineStr"><is><t>Req ID : [Req ID]</t></is></c>'
        '<c r="E19" s="1" t="s"><v>2</v></c>'
        '<c r="F19" s="1"/>'
        '<c r="G19" s="1"/>'
        '<c r="H19" s="1" t="inlineStr">'
        "<is><t>brief result + details used (candidate IDs, Req IDs, WID, dates, etc)</t></is></c>"
        "</row>"
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        z.writestr("xl/sharedStrings.xml", shared_strings_xml)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def test_patch_checklist_fills_d_column_param_placeholder(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_d_and_h(xlsx_path)

    update = {
        "id": "HS-US-22",
        "match": "HiredScore Requisition Association",
        "result": "PASS",
        "note": "",
        "param": "R25-0004",
    }
    xw.patch_checklist(
        str(xlsx_path), "production", [update], "2026-08-19", sheet_name="Sheet1"
    )

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    assert "Req ID : [R25-0004]" in sheet_xml
    assert "[Req ID]" not in sheet_xml


def test_patch_checklist_param_with_backslash_digit_does_not_raise(xw, tmp_path):
    """A plain-string re.sub repl interprets \\1/\\g<name> as backreferences --
    a param value that happens to contain a backslash-digit sequence must not
    crash the write with re.error (the search pattern has no capture groups
    to reference, so this would previously blow up mid-export).
    """
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_d_and_h(xlsx_path)

    update = {
        "id": "HS-US-22",
        "match": "HiredScore Requisition Association",
        "result": "PASS",
        "note": "",
        "param": r"weird\1value",
    }
    xw.patch_checklist(
        str(xlsx_path), "production", [update], "2026-08-19", sheet_name="Sheet1"
    )

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    assert r"Req ID : [weird\1value]" in sheet_xml


def test_patch_checklist_clears_duplicate_h_placeholder(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_d_and_h(xlsx_path)

    update = {
        "id": "HS-US-22",
        "match": "HiredScore Requisition Association",
        "result": "PASS",
        "note": "",
    }
    xw.patch_checklist(
        str(xlsx_path), "production", [update], "2026-08-19", sheet_name="Sheet1"
    )

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    assert "brief result + details used" not in sheet_xml
    assert _cell_refs(sheet_xml, 19).count("H19") == 1


def _cell_refs(sheet_xml: str, row: int) -> list[str]:
    row_body = re.search(rf'<row r="{row}"[^>]*>(.*?)</row>', sheet_xml, re.S).group(1)
    return re.findall(r'<c r="([A-Z]+\d+)"', row_body)


def _build_fixture_xlsx_with_header(path: Path, sheet_names: list[str]) -> None:
    """A workbook with a title block (rows 2-5, matching the real checklist
    template's Tenant/Account/Date Executed/Tested by layout) and one or more
    sheets, all sharing the same tiny row-19 test row used elsewhere in this
    file.
    """
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    sheets_xml = "".join(
        f'<sheet name="{name}" sheetId="{i + 1}" r:id="rId{i + 1}"/>'
        for i, name in enumerate(sheet_names)
    )
    workbook_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{ns}" xmlns:r="{r_ns}"><sheets>{sheets_xml}</sheets></workbook>'
    )
    rels_xml_parts = "".join(
        f'<Relationship Id="rId{i + 1}" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i + 1}.xml"/>'
        for i in range(len(sheet_names))
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels_xml_parts}</Relationships>"
    )
    shared_strings_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="{ns}" count="4" uniqueCount="4">'
        "<si><t>HS-US-04</t></si><si><t>Get_Integration_Systems</t></si>"
        "<si><t>PASS</t></si><si><t>N/A</t></si></sst>"
    )

    def sheet_xml():
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{ns}"><sheetData>'
            '<row r="2"><c r="A2" s="1"/><c r="B2" s="1" t="s"><v>0</v></c></row>'
            '<row r="3"><c r="A3" s="1"/><c r="B3" s="1" t="s"><v>0</v></c></row>'
            '<row r="4"><c r="A4" s="1"/><c r="B4" s="1" t="s"><v>0</v></c></row>'
            '<row r="5"><c r="A5" s="1"/><c r="B5" s="1" t="s"><v>0</v></c></row>'
            '<row r="19">'
            '<c r="A19" s="1" t="s"><v>0</v></c>'
            '<c r="C19" s="1" t="s"><v>1</v></c>'
            '<c r="E19" s="1"/>'
            '<c r="F19" s="1"/>'
            '<c r="G19" s="1"/>'
            "</row>"
            "</sheetData></worksheet>"
        )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        z.writestr("xl/sharedStrings.xml", shared_strings_xml)
        for i in range(len(sheet_names)):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", sheet_xml())


def test_resolve_sheet_name_single_sheet_workbook_ignores_env_mapping(xw, tmp_path):
    """The newer single-sheet-per-run template ("Sheet1") must be used as-is
    regardless of environment, since it has no per-environment tabs at all.
    """
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_header(xlsx_path, ["Sheet1"])
    with zipfile.ZipFile(xlsx_path) as z:
        assert xw._resolve_sheet_name(z, "production", None) == "Sheet1"
        assert xw._resolve_sheet_name(z, "staging", None) == "Sheet1"


def test_resolve_sheet_name_multi_sheet_workbook_uses_env_mapping(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_header(
        xlsx_path, ["Unit Test IMPL ", "Unit Test Staging", "UT Prod"]
    )
    with zipfile.ZipFile(xlsx_path) as z:
        assert xw._resolve_sheet_name(z, "production", None) == "UT Prod"
        assert xw._resolve_sheet_name(z, "staging", None) == "Unit Test Staging"


def test_resolve_sheet_name_explicit_override_wins(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_header(
        xlsx_path, ["Unit Test IMPL ", "Unit Test Staging", "UT Prod"]
    )
    with zipfile.ZipFile(xlsx_path) as z:
        assert (
            xw._resolve_sheet_name(z, "production", "Unit Test Staging")
            == "Unit Test Staging"
        )


def test_resolve_sheet_name_unmapped_env_multi_sheet_raises(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_header(
        xlsx_path, ["Unit Test IMPL ", "Unit Test Staging", "UT Prod"]
    )
    with zipfile.ZipFile(xlsx_path) as z:
        with pytest.raises(xw.ChecklistError):
            xw._resolve_sheet_name(z, "nonexistent-env", None)


def test_patch_header_fills_title_block(xw, tmp_path):
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_with_header(xlsx_path, ["Sheet1"])

    summary = xw.patch_header(
        str(xlsx_path), "production", "Anglicare", "2026-08-19", "Anabel Rivera"
    )
    assert "Patched 4/4" in summary

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "Production" in sheet_xml
    assert "Anglicare" in sheet_xml
    assert "2026-08-19" in sheet_xml
    assert "Anabel Rivera" in sheet_xml
    for ref in ("B2", "B3", "B4", "B5"):
        assert _cell_refs(sheet_xml, int(ref[1:])).count(ref) == 1


def test_patch_checklist_replaces_preexisting_note_cell_without_duplicating(
    xw, tmp_path
):
    """Regression test: a G cell that already holds example text as `s="1" t="s"`
    (style before type) must be replaced in place, not appended alongside a
    stray duplicate -- the bug that corrupted a real checklist in production use.
    """
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx(xlsx_path)

    update = {
        "id": "HS-US-04",
        "match": "Get_Integration_Systems",
        "result": "PASS",
        "note": "HTTP 200",
    }
    summary = xw.patch_checklist(
        str(xlsx_path), "production", [update], "2026-08-19", sheet_name="UT Prod"
    )
    assert "Patched 1/1" in summary

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert _cell_refs(sheet_xml, 19).count("G19") == 1
    assert "HTTP 200" in sheet_xml


def _build_fixture_xlsx_without_pass_fail_strings(path: Path) -> None:
    """A genuinely blank template like templateforUTtestingSkill.xlsx: the
    Result column only shows instructional placeholder text ("PASS/FAIL/ NA"
    as one combined string), so sharedStrings.xml has no standalone "PASS"/
    "FAIL"/"N/A" entry to reuse.
    """
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    workbook_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{ns}" xmlns:r="{r_ns}">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    shared_strings_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="{ns}" count="3" uniqueCount="3">'
        "<si><t>HS-US-04</t></si><si><t>Get_Integration_Systems</t></si>"
        "<si><t>PASS/FAIL/ NA</t></si></sst>"
    )
    sheet_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{ns}"><sheetData>'
        '<row r="19">'
        '<c r="A19" s="1" t="s"><v>0</v></c>'
        '<c r="C19" s="1" t="s"><v>1</v></c>'
        '<c r="E19" s="1" t="s"><v>2</v></c>'
        '<c r="F19" s="1"/>'
        '<c r="G19" s="1"/>'
        "</row>"
        "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        z.writestr("xl/sharedStrings.xml", shared_strings_xml)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def test_patch_checklist_adds_missing_result_shared_string(xw, tmp_path):
    """Regression test: a template with no pre-existing standalone "PASS"
    shared string must get one appended, not hard-fail -- this is exactly
    what broke against templateforUTtestingSkill.xlsx, a genuinely blank
    template with only combined placeholder text ("PASS/FAIL/ NA") in its
    Result column.
    """
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx_without_pass_fail_strings(xlsx_path)

    update = {
        "id": "HS-US-04",
        "match": "Get_Integration_Systems",
        "result": "PASS",
        "note": "HTTP 200",
    }
    summary = xw.patch_checklist(
        str(xlsx_path), "production", [update], "2026-08-19", sheet_name="Sheet1"
    )
    assert "Patched 1/1" in summary
    assert "Added new shared string(s): PASS" in summary

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        shared_xml = z.read("xl/sharedStrings.xml").decode("utf-8")

    ET.fromstring(shared_xml)  # still well-formed
    ET.fromstring(sheet_xml)
    shared = xw._load_shared_strings_from_xml(shared_xml)
    e19 = re.search(r'<c r="E19"[^>]*t="s"><v>(\d+)</v></c>', sheet_xml)
    assert shared[int(e19.group(1))] == "PASS"


def test_shared_string_pool_reuses_newly_added_value(xw):
    """Two updates needing the same not-yet-present result value must resolve
    to the same new shared-string index, not append a duplicate entry.
    """
    pool = xw._SharedStringPool(["HS-US-04", "Get_Integration_Systems"])
    first = pool.resolve("PASS")
    second = pool.resolve("PASS")
    assert first == second
    assert pool.added == ["PASS"]
    assert pool.use_counts["PASS"] == 2


def test_shared_string_pool_reuses_existing_value(xw):
    pool = xw._SharedStringPool(["HS-US-04", "PASS"])
    assert pool.resolve("PASS") == 1
    assert pool.added == []


def test_patch_checklist_repatch_does_not_duplicate_cells(xw, tmp_path):
    """Patching the same row a second time (e.g. a re-run of the UT checklist)
    must overwrite E/F/G in place rather than leaving a duplicate cell ref,
    which produces a corrupt workbook that Excel has to repair.
    """
    xlsx_path = tmp_path / "checklist.xlsx"
    _build_fixture_xlsx(xlsx_path)

    first = {
        "id": "HS-US-04",
        "match": "Get_Integration_Systems",
        "result": "PASS",
        "note": "first pass",
    }
    xw.patch_checklist(
        str(xlsx_path), "production", [first], "2026-08-19", sheet_name="UT Prod"
    )

    second = {
        "id": "HS-US-04",
        "match": "Get_Integration_Systems",
        "result": "N/A",
        "note": "second pass",
    }
    xw.patch_checklist(
        str(xlsx_path), "production", [second], "2026-08-19", sheet_name="UT Prod"
    )

    with zipfile.ZipFile(xlsx_path) as z:
        sheet_xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")

    refs = _cell_refs(sheet_xml, 19)
    for ref in ("A19", "C19", "E19", "F19", "G19"):
        assert refs.count(ref) == 1, f"{ref} duplicated: {refs}"
    assert "second pass" in sheet_xml
    assert "first pass" not in sheet_xml
