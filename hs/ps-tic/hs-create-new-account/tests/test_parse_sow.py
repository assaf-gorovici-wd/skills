"""Unit tests for SOW extraction."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SKILL_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _SKILL_ROOT / "scripts"
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "sample_sow.txt"


def _import_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sow_modules():
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))

    package_dir = _SCRIPTS / "provisioning" / "sow"
    for module_name in (
        "provisioning.sow.constants",
        "provisioning.sow.models",
        "provisioning.sow.parser",
        "provisioning.sow.mapper",
        "provisioning.sow.text_extractor",
        "provisioning.sow.service",
    ):
        stem = module_name.rsplit(".", 1)[-1]
        _import_module(module_name, package_dir / f"{stem}.py")

    return _import_module("parse_sow", _SCRIPTS / "parse_sow.py")


def test_parse_sample_sow_text(sow_modules):
    from provisioning.sow.service import SowExtractionService

    text = _FIXTURE.read_text(encoding="utf-8")
    result = SowExtractionService().extract_from_text(text, extraction_method="fixture")

    assert result.extraction_quality == "good"
    assert result.fields["account_name"] == "Airbus SAS"
    assert result.fields["hs_region"] == "EU"
    assert result.fields["countries"] == "France, Germany, Spain, United Kingdom"
    assert set(result.fields["integrations"]) == {"ATS", "HCM", "CRM"}
    assert "customer_tenant_prefix" in result.still_required
    assert "client_emails_list" in result.still_required


def test_map_united_states_region(sow_modules):
    from provisioning.sow.mapper import SowFieldMapper
    from provisioning.sow.models import RawSowFields

    fields = SowFieldMapper().to_provisioning_fields(
        RawSowFields(data_center_location="United States")
    )
    assert fields["hs_region"] == "US"


def test_cli_extract_text_file(sow_modules, tmp_path, capsys):
    target = tmp_path / "sow.txt"
    target.write_text(_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    exit_code = sow_modules.main(["extract", "--text-file", str(target)])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["fields"]["account_name"] == "Airbus SAS"


def test_supplement_merges_manual_fields(sow_modules, tmp_path, capsys):
    supplement = tmp_path / "supplement.json"
    supplement.write_text(
        json.dumps({"account_name": "Manual Corp", "hs_region": "US"}),
        encoding="utf-8",
    )

    exit_code = sow_modules.main(
        [
            "extract",
            "--text-file",
            str(_FIXTURE),
            "--supplement",
            str(supplement),
        ]
    )
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["fields"]["account_name"] == "Manual Corp"
    assert output["fields"]["hs_region"] == "US"


def test_parse_imeg_table_layout_extracts_hs_region(sow_modules):
    from provisioning.sow.service import SowExtractionService

    fixture = Path(__file__).resolve().parent / "fixtures" / "imeg_sow_excerpt.txt"
    text = fixture.read_text(encoding="utf-8")
    result = SowExtractionService().extract_from_text(text, extraction_method="fixture")

    assert result.fields["hs_region"] == "US"
    assert result.fields["countries"] == "United States"
    assert set(result.fields["integrations"]) == {"ATS", "HCM", "CRM"}
    assert "hs_region" not in result.still_required


def test_parse_project_scope_table_excludes_na_integrations(sow_modules):
    from provisioning.sow.parser import SowTextParser

    text = """
HiredScore Project Scope Table
Item in Scope Description
Customer ATS Workday
Customer CRM N/A
Customer HCM Workday
HiredScore Modules Project Scope Table
"""
    raw = SowTextParser().parse(text)
    assert raw.integrations == ("ATS", "HCM")


def test_parse_awg_sow_excerpt(sow_modules):
    from provisioning.sow.service import SowExtractionService

    fixture = Path(__file__).resolve().parent / "fixtures" / "awg_sow_excerpt.txt"
    text = fixture.read_text(encoding="utf-8")
    result = SowExtractionService().extract_from_text(text, extraction_method="fixture")

    assert result.fields["account_name"] == "AWG GROUP Limited"
    assert result.fields["hs_region"] == "EU"
    assert result.fields["countries"] == "United Kingdom"
    assert set(result.fields["integrations"]) == {"ATS", "HCM", "CRM"}
    assert "integrations" not in result.still_required


def test_pdf_extractor_returns_none_when_extraction_fails(
    sow_modules, tmp_path, monkeypatch
):
    from provisioning.sow import text_extractor as text_extractor_mod
    from provisioning.sow.text_extractor import PdfTextExtractor

    pdf_path = tmp_path / "scanned.pdf"
    pdf_path.write_bytes(b"%PDF-1.4")

    extractor = PdfTextExtractor()
    monkeypatch.setattr(
        extractor, "_extract_with_pypdf", lambda path: ("", "pypdf_failed")
    )
    monkeypatch.setattr(text_extractor_mod.shutil, "which", lambda name: None)

    text, method = extractor.extract(pdf_path)

    assert text == ""
    assert method == "none"


def test_extract_from_text_none_quality_when_text_too_short(sow_modules):
    from provisioning.sow.service import SowExtractionService

    result = SowExtractionService().extract_from_text(
        "short",
        extraction_method="pypdf",
    )

    assert result.extraction_quality == "none"
    assert result.still_required
