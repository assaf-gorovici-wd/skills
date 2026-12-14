"""Field-level validators (single responsibility per class)."""

from __future__ import annotations

import re
from typing import Protocol

from provisioning.constants import (
    COMPANY_TYPES,
    HS_REGIONS,
    PREPROD_WD_DATA_CENTERS,
    PROD_WD_DATA_CENTERS,
)
from provisioning.countries import CountryCatalog
from provisioning.models import ProvisioningFields, ValidationIssue

_TENANT_PREFIX = re.compile(r"^[a-z0-9]{1,26}$")


class FieldValidator(Protocol):
    """Validate one aspect of provisioning input."""

    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]: ...


class AccountNameValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        name = fields.account_name.strip()
        if not name:
            return [ValidationIssue("account_name", "Account name is required.")]
        if '"' in name or "'" in name:
            return [
                ValidationIssue(
                    "account_name",
                    "Account name must not contain quotation marks.",
                )
            ]
        return []


class TenantPrefixValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        prefix = fields.customer_tenant_prefix
        if not _TENANT_PREFIX.fullmatch(prefix):
            return [
                ValidationIssue(
                    "customer_tenant_prefix",
                    "Tenant prefix must match ^[a-z0-9]{1,26}$.",
                )
            ]
        return []


class HsRegionValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        if fields.hs_region not in HS_REGIONS:
            return [
                ValidationIssue(
                    "hs_region",
                    f"HS region must be one of: {', '.join(sorted(HS_REGIONS))}.",
                )
            ]
        return []


class ProdDataCenterValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        if fields.prod_wd_data_center not in PROD_WD_DATA_CENTERS:
            return [
                ValidationIssue(
                    "prod_wd_data_center",
                    "Production WD data center is not a valid value.",
                )
            ]
        return []


class PreprodDataCenterValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        if fields.preprod_wd_data_center not in PREPROD_WD_DATA_CENTERS:
            return [
                ValidationIssue(
                    "preprod_wd_data_center",
                    "Preprod WD data center is not a valid value.",
                )
            ]
        return []


class WdTenantsValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        issues: list[ValidationIssue] = []
        if not fields.production_wd_tenants.strip():
            issues.append(
                ValidationIssue(
                    "production_wd_tenants",
                    "Production WD tenants is required.",
                )
            )
        if not fields.preprod_wd_tenants.strip():
            issues.append(
                ValidationIssue(
                    "preprod_wd_tenants",
                    "Preprod WD tenants is required.",
                )
            )
        elif fields.preprod_wd_tenants.strip() == fields.production_wd_tenants.strip():
            issues.append(
                ValidationIssue(
                    "preprod_wd_tenants",
                    "Preprod WD tenants must differ from production WD tenants.",
                )
            )
        return issues


class CountriesValidator:
    def __init__(self, catalog: CountryCatalog) -> None:
        self._catalog = catalog

    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        if not fields.countries.strip():
            return []
        names = [part for part in fields.countries.split(";") if part]
        _, unknown = self._catalog.validate_names(names)
        if unknown:
            joined = ", ".join(unknown)
            return [
                ValidationIssue(
                    "countries",
                    f"Unrecognized country names: {joined}.",
                )
            ]
        return []


class ClientEmailsValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        raw = fields.client_emails_list.strip()
        if not raw:
            return [
                ValidationIssue(
                    "client_emails_list",
                    "At least one client email is required.",
                )
            ]
        emails = [part.strip() for part in raw.split(",") if part.strip()]
        invalid = [email for email in emails if not _is_valid_email(email)]
        if invalid:
            joined = ", ".join(invalid)
            return [
                ValidationIssue(
                    "client_emails_list",
                    f"Invalid email address(es): {joined}.",
                )
            ]
        return []


class CompanyTypeValidator:
    def validate(self, fields: ProvisioningFields) -> list[ValidationIssue]:
        if fields.company_type not in COMPANY_TYPES:
            return [
                ValidationIssue(
                    "company_type",
                    f"Company type must be one of: {', '.join(sorted(COMPANY_TYPES))}.",
                )
            ]
        return []


def default_validators(catalog: CountryCatalog) -> tuple[FieldValidator, ...]:
    """Factory for the standard validator pipeline."""
    return (
        AccountNameValidator(),
        TenantPrefixValidator(),
        HsRegionValidator(),
        ProdDataCenterValidator(),
        PreprodDataCenterValidator(),
        WdTenantsValidator(),
        CountriesValidator(catalog),
        ClientEmailsValidator(),
        CompanyTypeValidator(),
    )


def _is_valid_email(email: str) -> bool:
    if "@" not in email:
        return False
    local, _, domain = email.partition("@")
    return bool(local) and "." in domain
