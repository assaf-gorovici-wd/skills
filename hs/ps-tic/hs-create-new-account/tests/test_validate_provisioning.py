"""Unit tests for hs-create-new-account provisioning helpers."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SKILL_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = _SKILL_ROOT / "scripts"


def _import_package(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def provisioning_modules():
    if str(_SCRIPTS) not in sys.path:
        sys.path.insert(0, str(_SCRIPTS))

    package_dir = _SCRIPTS / "provisioning"
    for module_name in (
        "provisioning.constants",
        "provisioning.models",
        "provisioning.normalizers",
        "provisioning.countries",
        "provisioning.validators",
        "provisioning.jira_payload",
        "provisioning.service",
    ):
        stem = module_name.split(".", 1)[1]
        _import_package(module_name, package_dir / f"{stem}.py")

    validate = _import_package(
        "validate_provisioning",
        _SCRIPTS / "validate_provisioning.py",
    )
    from provisioning.service import ProvisioningService

    return validate, ProvisioningService


@pytest.fixture
def service(provisioning_modules):
    _, provisioning_service = provisioning_modules
    return provisioning_service.with_default_catalog()


def _valid_payload() -> dict[str, object]:
    return {
        "account_name": "Acme Corp",
        "customer_tenant_prefix": "acme",
        "hs_region": "US",
        "prod_wd_data_center": "WD3",
        "preprod_wd_data_center": "wd3",
        "production_wd_tenants": "acme",
        "preprod_wd_tenants": "acme2",
        "countries": ["United States", "Ireland"],
        "client_emails_list": "owner@acme.com,admin@acme.com",
        "company_type": "medium",
        "integrations": ["ATS", "HCM"],
    }


def test_normalize_wd_data_center_shorthand(service):
    fields = service.build_fields(_valid_payload())
    assert fields.prod_wd_data_center == "wd3-prod"
    assert fields.preprod_wd_data_center == "wd3-impl"


def test_country_aliases_are_canonicalized(service):
    payload = _valid_payload()
    payload["countries"] = "United States, Turkey, Republic of Korea"
    fields = service.build_fields(payload)
    assert fields.countries == ("United States of America;Türkiye;Korea, Republic of")


def test_validate_rejects_invalid_prefix(service):
    payload = _valid_payload()
    payload["customer_tenant_prefix"] = "Acme_Bad"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "customer_tenant_prefix" for issue in result.issues)


def test_validate_rejects_matching_prod_and_preprod_tenants(service):
    payload = _valid_payload()
    payload["preprod_wd_tenants"] = "acme"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "preprod_wd_tenants" for issue in result.issues)


def test_build_issue_payload_contains_epic_link(service):
    result = service.validate_raw(_valid_payload())
    assert result.ok and result.fields is not None

    from provisioning.jira_payload import build_issue_payload

    payload = build_issue_payload(result.fields)
    assert payload["fields"]["customfield_10006"] == "HSDLV-52401"
    assert "United States of America" in str(payload["fields"]["description"])


def test_cli_validate_success(provisioning_modules, tmp_path, capsys):
    validate, _ = provisioning_modules
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(_valid_payload()), encoding="utf-8")

    exit_code = validate.main(["validate", "--input", str(input_path)])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert output["ok"] is True


def test_cli_build_payload_failure(provisioning_modules, tmp_path, capsys):
    validate, _ = provisioning_modules
    payload = _valid_payload()
    payload["hs_region"] = "APAC"
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(payload), encoding="utf-8")

    exit_code = validate.main(["build-payload", "--input", str(input_path)])
    output = json.loads(capsys.readouterr().out)

    assert exit_code == 1
    assert output["ok"] is False
    assert output["issues"]


def test_issue_description_has_no_separator_row_after_header(service):
    result = service.validate_raw(_valid_payload())
    assert result.ok and result.fields is not None

    from provisioning.jira_payload import build_issue_description

    description = build_issue_description(result.fields)
    lines = description.splitlines()
    assert lines[0] == "|Field|Value|"
    assert lines[1].startswith("|ACCOUNT_NAME|")
    assert "| --- |" not in description


def test_issue_description_preserves_table_borders_for_empty_cells(service):
    payload = _valid_payload()
    payload["integrations"] = ["ATS"]
    result = service.validate_raw(payload)
    assert result.ok and result.fields is not None

    from provisioning.jira_payload import build_issue_description

    description = build_issue_description(result.fields)
    assert "|CRM_INTEGRATION_NAME| |" in description
    assert "|HCM_INTEGRATION_NAME| |" in description
    for line in description.splitlines():
        assert "||" not in line


def test_issue_description_escapes_pipe_characters(service):
    payload = _valid_payload()
    payload["account_name"] = "Acme | Corp"
    result = service.validate_raw(payload)
    assert result.ok and result.fields is not None

    from provisioning.jira_payload import build_issue_description

    description = build_issue_description(result.fields)
    assert "|ACCOUNT_NAME|Acme \\| Corp|" in description


def test_build_transition_script_rejects_invalid_issue_key():
    from provisioning.jira_payload import build_transition_script

    with pytest.raises(ValueError, match="Invalid Jira issue key"):
        build_transition_script("HSDLV-58794; DROP TABLE issues;--")


def test_build_transition_script_accepts_valid_issue_key():
    from provisioning.jira_payload import build_transition_script

    script = build_transition_script("HSDLV-58794")
    assert "/rest/api/2/issue/HSDLV-58794/transitions" in script
    assert "Selected for Development" in script
    assert "Ready For Development" in script
    assert "741" not in script
    assert "throw new Error" in script


def test_validate_rejects_account_name_with_quotes(service):
    payload = _valid_payload()
    payload["account_name"] = 'Acme "Corp"'
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "account_name" for issue in result.issues)


def test_validate_rejects_invalid_prod_data_center(service):
    payload = _valid_payload()
    payload["prod_wd_data_center"] = "wd99-prod"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "prod_wd_data_center" for issue in result.issues)


def test_validate_rejects_invalid_preprod_data_center(service):
    payload = _valid_payload()
    payload["preprod_wd_data_center"] = "wd99-impl"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "preprod_wd_data_center" for issue in result.issues)


def test_validate_rejects_invalid_client_email(service):
    payload = _valid_payload()
    payload["client_emails_list"] = "not-an-email"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "client_emails_list" for issue in result.issues)


def test_validate_rejects_invalid_company_type(service):
    payload = _valid_payload()
    payload["company_type"] = "enterprise"
    result = service.validate_raw(payload)
    assert not result.ok
    assert any(issue.field == "company_type" for issue in result.issues)
