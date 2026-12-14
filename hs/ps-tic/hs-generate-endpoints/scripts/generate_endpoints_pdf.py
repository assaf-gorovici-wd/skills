#!/usr/bin/env python3
"""
Generate a PDF listing all client-specific URL endpoints (integration
events, SSO, and optionally HM<>TA) for Staging and
Production, for use in client onboarding directions.

Usage: generate_endpoints_pdf.py <client_name> [--hmta] [-o/--output PATH]

Which URL pattern applies (a shared "legacy" domain vs. a per-client
"cell" subdomain) depends on the client's live cell_id, fetched from the
account-settings service (account-settings-<env>.omcomcom.com). A
cell_id of '0000' (or no cell_id) means legacy; anything else means
cell. Formulas are ported from client_journey/hs_onboarding/access_verifications/
generate_integration_api_endpoints.py (legacy) and
generate_integration_api_endpoints_cell.py (cell) — see LegacyURLScheme
and CellURLScheme.

Known limitation: the rare "route" override (a client's URL subdomain
differing from its account name) is not resolved; account_actual_name
always equals client_name.

The PDF title uses the client's full company name, read from
company_name in HSAccountSettings/account_settings/all_environments/<client>/config.yml
(no live equivalent was found). Falls back to client_name if the file
or field is missing (e.g. self-service clients, no local clone).
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

EndpointRow = tuple[str, str]
EndpointSubsections = dict[str, list[EndpointRow]]

ENVIRONMENT_LABELS = {"preprod": "Staging (impl)", "production": "Production"}

LEGACY_CELL_ID = "0000"

WORKDAY_LOGO_PATH = (
    Path(__file__).resolve().parent.parent / "assets" / "wday_logo_TM_primary-RGB.png"
)
WORKDAY_LOGO_ASPECT_RATIO = 2000 / 4230  # height / width, from the source image

BODY_TEXT_COLOR = (15, 46, 102)  # #0f2e66


@dataclass(frozen=True)
class RepoPaths:
    """Local checkout locations this skill reads from, resolved once per run."""

    hscode: Path
    hs_settings_root: Path

    @classmethod
    def resolve(cls) -> RepoPaths:
        hscode = Path(os.environ.get("HSCODE", Path.home() / "hiredscore" / "git"))

        if hs_settings_env := os.environ.get("HIREDSCORE_SETTINGS_PATH"):
            hs_settings_root = Path(hs_settings_env)
        else:
            candidates = (
                hscode / "HSAccountSettings",
                Path.home() / "HSAccountSettings",
            )
            hs_settings_root = next(
                (c for c in candidates if c.is_dir()), candidates[0]
            )

        return cls(hscode, hs_settings_root)


class AccountSettingsClient:
    """Fetches live account-settings data via the internal account-settings service."""

    HOSTS: ClassVar[dict[str, str]] = {
        "preprod": "account-settings-preprod.omcomcom.com",
        "production": "account-settings-production.omcomcom.com",
    }

    def fetch_cell_id(self, client_name: str, environment: str) -> str:
        host = self.HOSTS[environment]
        encoded_client_name = urllib.parse.quote(client_name, safe="")
        url = f"https://{host}/account-settings/account_cell/{encoded_client_name}"
        try:
            with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310
                body = response.read().decode("utf-8").strip()
        except urllib.error.URLError as exc:
            msg = f"Could not reach account-settings service for {environment} ({url}): {exc}"
            raise RuntimeError(msg) from exc

        if not body:
            msg = (
                f"No cell_id found for client {client_name!r} in {environment!r} "
                "(account-settings returned an empty response). Verify the client name "
                "is correct and has been onboarded in this environment."
            )
            raise RuntimeError(msg)
        return body


class CompanyNameResolver:
    """Resolves a client's display company name from the local HSAccountSettings clone."""

    def __init__(self, hs_settings_root: Path) -> None:
        self._hs_settings_root = hs_settings_root

    def resolve(self, client_name: str) -> str:
        if client_name != Path(client_name).name:
            # Reject path separators / traversal segments before touching the filesystem.
            return client_name

        config_path = (
            self._hs_settings_root
            / "account_settings"
            / "all_environments"
            / client_name
            / "config.yml"
        )
        if not config_path.is_file():
            return client_name

        import yaml  # noqa: PLC0415

        try:
            with config_path.open() as f:
                data = yaml.safe_load(f) or {}
        except yaml.YAMLError:
            return client_name

        return data.get("company_name") or client_name


def build_account_encoded(client_name: str) -> str:
    return base64.urlsafe_b64encode(client_name.encode("utf-8")).decode("utf-8")


def _endpoint_sections(
    integration_events: str, entity_id: str, sp: str, acs: str, logout: str
) -> EndpointSubsections:
    return {
        "Integration Endpoints": [("Integration events endpoint", integration_events)],
        "SSO Endpoints": [
            ("Entity ID", entity_id),
            ("SP", sp),
            ("Acs", acs),
            ("Logout", logout),
        ],
    }


class EndpointURLScheme(ABC):
    """Strategy for building the Integration/SSO/HM<>TA URLs for one environment.

    account_actual_name always equals client_name (the rare "route"
    override is not resolved; see module docstring).
    """

    @abstractmethod
    def build_sections(
        self, client_name: str, environment: str
    ) -> EndpointSubsections: ...

    @abstractmethod
    def hmta_url(self, client_name: str, environment: str) -> str: ...


class LegacyURLScheme(EndpointURLScheme):
    """Shared-domain URL pattern, used when a client has no real cell_id."""

    INTEGRATION_EVENTS_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://integrationapi-preprod.hiredscore.com/{}/{}",
        "production": "https://integrationapi-lb.hiredscore.com/{}/{}",
    }
    SSO_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://cloud-preprod.hiredscore.com/{}/{}",
        "production": "https://cloud.hiredscore.com/{}/{}",
    }
    MSAUTH_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://ms-auth.preprod.hiredscore.com",
        "production": "https://ms-auth.hiredscore.com",
    }

    def build_sections(self, client_name: str, environment: str) -> EndpointSubsections:
        account_encoded = build_account_encoded(client_name)
        integration_events = self.INTEGRATION_EVENTS_BASE[environment].format(
            "workday_event", account_encoded
        )
        sso_base = self.SSO_BASE[environment]
        entity_id = sso_base.format(client_name, "saml_sp/metadata")
        sp = sso_base.format(client_name, "").rstrip("/")
        acs = sso_base.format(client_name, "saml_sp/acs")
        logout = sso_base.format(client_name, "saml_sp/sls")
        return _endpoint_sections(integration_events, entity_id, sp, acs, logout)

    def hmta_url(self, client_name: str, environment: str) -> str:
        return self.MSAUTH_BASE[environment]


class CellURLScheme(EndpointURLScheme):
    """Per-client-subdomain URL pattern, used when a client is on a real cell."""

    INTEGRATION_EVENTS_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://{}.integration-api.preprod.hiredscore.com/{}/{}",
        "production": "https://{}.integration-api.service.hiredscore.com/{}/{}",
    }
    SSO_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://{}.preprod.hiredscore.com/{}/{}",
        "production": "https://{}.app.hiredscore.com/{}/{}",
    }
    MSAUTH_BASE: ClassVar[dict[str, str]] = {
        "preprod": "https://{}.ms-auth.preprod.hiredscore.com/{}",
        "production": "https://{}.ms-auth.service.hiredscore.com/{}",
    }

    def build_sections(self, client_name: str, environment: str) -> EndpointSubsections:
        account_encoded = build_account_encoded(client_name)
        integration_events = self.INTEGRATION_EVENTS_BASE[environment].format(
            client_name, "workday_event", account_encoded
        )
        sso_base = self.SSO_BASE[environment]
        entity_id = sso_base.format(client_name, client_name, "saml_sp/metadata")
        sp = sso_base.format(client_name, client_name, "").rstrip("/")
        acs = sso_base.format(client_name, client_name, "saml_sp/acs")
        logout = sso_base.format(client_name, client_name, "saml_sp/sls")
        return _endpoint_sections(integration_events, entity_id, sp, acs, logout)

    def hmta_url(self, client_name: str, environment: str) -> str:
        return self.MSAUTH_BASE[environment].format(client_name, "ms-auth")


def select_url_scheme(cell_id: str) -> EndpointURLScheme:
    is_cell = bool(cell_id) and cell_id != LEGACY_CELL_ID
    return CellURLScheme() if is_cell else LegacyURLScheme()


def _create_pdf_document():
    from fpdf import FPDF  # noqa: PLC0415

    class _EndpointsPDF(FPDF):
        def footer(self) -> None:
            footer_y = -15
            self.set_y(footer_y)
            footer_top = (
                self.get_y()
            )  # absolute page coordinate, converted from footer_y

            if WORKDAY_LOGO_PATH.is_file():
                logo_w = 18
                logo_h = logo_w * WORKDAY_LOGO_ASPECT_RATIO
                self.image(
                    str(WORKDAY_LOGO_PATH),
                    x=self.l_margin,
                    y=footer_top + (10 - logo_h) / 2,
                    w=logo_w,
                )

            self.set_font("Helvetica", "", 8)
            self.set_text_color(128, 128, 128)

            self.set_xy(self.l_margin, footer_top)
            self.cell(self.epw, 10, "Workday Confidential", align="C")

            self.set_text_color(*BODY_TEXT_COLOR)

    return _EndpointsPDF()


class EndpointsPdfBuilder:
    """Builds the client URL-endpoints PDF document, one environment at a time."""

    def __init__(self, title: str) -> None:
        self._pdf = _create_pdf_document()
        self._pdf.set_auto_page_break(auto=True, margin=15)
        self._pdf.add_page()
        self._pdf.set_text_color(*BODY_TEXT_COLOR)
        self._write_title(title)

    def _write_title(self, title: str) -> None:
        self._pdf.set_font("Helvetica", "B", 16)
        self._pdf.cell(0, 10, f"{title} - Endpoints", new_x="LMARGIN", new_y="NEXT")
        self._pdf.ln(4)

    def add_environment(self, label: str, subsections: EndpointSubsections) -> None:
        pdf = self._pdf
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 9, label, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        for subsection_label, rows in subsections.items():
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 7, subsection_label, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

            pdf.set_font("Helvetica", "", 9)
            with pdf.table(
                col_widths=(35, 65),
                text_align=("LEFT", "LEFT"),
                first_row_as_headings=False,
            ) as table:
                for field_label, value in rows:
                    row = table.row()
                    row.cell(field_label)
                    row.cell(value)

            pdf.ln(3)

        pdf.ln(3)

    def save(self, output_path: Path) -> None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._pdf.output(str(output_path))


def resolve_unique_output_path(path: Path) -> Path:
    if not path.exists():
        return path

    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem} ({counter}){path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


class EndpointsReportGenerator:
    """Orchestrates fetching a client's endpoint data and building the PDF.

    Depends only on the AccountSettingsClient/CompanyNameResolver
    abstractions, not their internals, so each can be swapped or tested
    independently.
    """

    def __init__(
        self,
        account_settings: AccountSettingsClient,
        company_names: CompanyNameResolver,
    ) -> None:
        self._account_settings = account_settings
        self._company_names = company_names

    def _build_environment_sections(
        self,
        client_name: str,
        environment: str,
        include_hmta: bool,
    ) -> EndpointSubsections:
        cell_id = self._account_settings.fetch_cell_id(client_name, environment)
        scheme = select_url_scheme(cell_id)
        subsections = scheme.build_sections(client_name, environment)
        if include_hmta:
            subsections["HM<>TA Endpoints"] = [
                ("Hm<>ta", scheme.hmta_url(client_name, environment))
            ]
        return subsections

    def generate(
        self,
        client_name: str,
        include_hmta: bool,
        output_path: Path,
    ) -> Path:
        environments = {
            label: self._build_environment_sections(
                client_name, environment, include_hmta
            )
            for environment, label in ENVIRONMENT_LABELS.items()
        }

        builder = EndpointsPdfBuilder(self._company_names.resolve(client_name))
        for label, subsections in environments.items():
            builder.add_environment(label, subsections)
        builder.save(output_path)
        return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate a client URL-endpoints PDF for Staging and Production."
    )
    parser.add_argument(
        "client_name",
        help="Client account name (used as account_id and account_actual_name; lowercased automatically)",
    )
    parser.add_argument(
        "--hmta",
        action="store_true",
        help="Include the HM<>TA endpoint (only if the client has HM<>TA integration)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output PDF path (default: ~/Downloads/<client_name>-url-endpoints.pdf)",
    )
    args = parser.parse_args(argv)
    client_name = args.client_name.lower()  # account IDs are always lowercase

    output_path = args.output or (
        Path.home() / "Downloads" / f"{client_name}-url-endpoints.pdf"
    )
    output_path = resolve_unique_output_path(output_path)

    paths = RepoPaths.resolve()
    generator = EndpointsReportGenerator(
        account_settings=AccountSettingsClient(),
        company_names=CompanyNameResolver(paths.hs_settings_root),
    )

    try:
        generator.generate(client_name, args.hmta, output_path)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Saved: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
