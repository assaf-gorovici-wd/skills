"""SOW label and mapping constants."""

from __future__ import annotations

from typing import Final

CUSTOMER_NAME_LABELS: Final[tuple[str, ...]] = ("Customer Name",)
DATA_CENTER_LOCATION_LABELS: Final[tuple[str, ...]] = (
    "HiredScore Data Center Location",
    "Hirescore Data Center Location",
)
COUNTRIES_LABELS: Final[tuple[str, ...]] = ("Country(ies)", "Countries")

PROJECT_SCOPE_TABLE_TITLE: Final[str] = "HiredScore Project Scope Table"
MODULES_SCOPE_TABLE_TITLE: Final[str] = "HiredScore Modules Project Scope Table"

PROJECT_SCOPE_INTEGRATION_ROWS: Final[dict[str, str]] = {
    "Customer ATS": "ATS",
    "Customer CRM": "CRM",
    "Customer HCM": "HCM",
}

HS_REGION_FROM_DC_LOCATION: Final[dict[str, str]] = {
    "germany": "EU",
    "europe": "EU",
    "eu": "EU",
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "us": "US",
}

PROVISIONING_INPUT_KEYS: Final[tuple[str, ...]] = (
    "account_name",
    "customer_tenant_prefix",
    "hs_region",
    "prod_wd_data_center",
    "preprod_wd_data_center",
    "production_wd_tenants",
    "preprod_wd_tenants",
    "countries",
    "client_emails_list",
    "company_type",
    "integrations",
)
