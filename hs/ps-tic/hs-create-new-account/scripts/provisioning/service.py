"""Orchestrate normalization and validation for provisioning requests."""

from __future__ import annotations

from typing import Any

from provisioning.constants import DEFAULT_COMPANY_TYPE, DEFAULT_ENVS, INTEGRATION_KEYS
from provisioning.countries import CountryCatalog
from provisioning.models import (
    IntegrationSelection,
    ProvisioningFields,
    ValidationIssue,
    ValidationResult,
)
from provisioning.normalizers import (
    format_countries_for_jira,
    normalize_wd_data_center,
    parse_country_names,
    parse_integrations,
)
from provisioning.validators import FieldValidator, default_validators


class ProvisioningService:
    """Single entry point for building and validating provisioning fields."""

    def __init__(
        self,
        catalog: CountryCatalog,
        validators: tuple[FieldValidator, ...] | None = None,
    ) -> None:
        self._catalog = catalog
        self._validators = validators or default_validators(catalog)

    @classmethod
    def with_default_catalog(cls) -> ProvisioningService:
        return cls(CountryCatalog.default())

    def build_fields(self, raw: dict[str, Any]) -> ProvisioningFields:
        """Normalize raw JSON/dict input into a ``ProvisioningFields`` instance."""
        integrations = self._build_integrations(raw.get("integrations"))
        country_names = self._resolve_countries(raw.get("countries"))

        return ProvisioningFields(
            account_name=str(raw.get("account_name", "")).strip(),
            customer_tenant_prefix=str(raw.get("customer_tenant_prefix", "")).strip(),
            hs_region=str(raw.get("hs_region", "")).strip().upper(),
            prod_wd_data_center=normalize_wd_data_center(
                str(raw.get("prod_wd_data_center", "")),
                suffix="prod",
            ),
            preprod_wd_data_center=normalize_wd_data_center(
                str(raw.get("preprod_wd_data_center", "")),
                suffix="impl",
            ),
            production_wd_tenants=str(raw.get("production_wd_tenants", "")).strip(),
            preprod_wd_tenants=str(raw.get("preprod_wd_tenants", "")).strip(),
            countries=format_countries_for_jira(country_names),
            client_emails_list=str(raw.get("client_emails_list", "")).strip(),
            company_type=str(raw.get("company_type", DEFAULT_COMPANY_TYPE)).strip()
            or DEFAULT_COMPANY_TYPE,
            integrations=integrations,
            envs=DEFAULT_ENVS,
        )

    def validate(self, fields: ProvisioningFields) -> ValidationResult:
        issues = [
            issue
            for validator in self._validators
            for issue in validator.validate(fields)
        ]
        if issues:
            return ValidationResult(issues=tuple(issues))
        return ValidationResult(fields=fields)

    def validate_raw(self, raw: dict[str, Any]) -> ValidationResult:
        try:
            fields = self.build_fields(raw)
        except (TypeError, ValueError) as exc:
            field_name = "integrations" if isinstance(exc, TypeError) else "countries"
            return ValidationResult(
                issues=(ValidationIssue(field_name, str(exc)),),
            )
        return self.validate(fields)

    def _build_integrations(self, raw: object) -> IntegrationSelection:
        selected = parse_integrations(raw)
        unknown = selected - INTEGRATION_KEYS
        if unknown:
            joined = ", ".join(sorted(unknown))
            msg = f"Unsupported integration(s): {joined}"
            raise TypeError(msg)
        return IntegrationSelection(
            ats="ATS" in selected,
            crm="CRM" in selected,
            hcm="HCM" in selected,
        )

    def _resolve_countries(self, raw: object) -> list[str]:
        names = parse_country_names(
            raw if isinstance(raw, (str, list)) or raw is None else str(raw)
        )
        if not names:
            return []
        canonical, unknown = self._catalog.validate_names(names)
        if unknown:
            joined = ", ".join(unknown)
            msg = f"Unrecognized country names: {joined}"
            raise ValueError(msg)
        return canonical
