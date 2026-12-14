"""Domain models for customer tenant provisioning."""

from __future__ import annotations

from dataclasses import dataclass, field

from provisioning.constants import DEFAULT_ENVS, WORKDAY_INTEGRATION_VALUE


@dataclass(frozen=True, slots=True)
class IntegrationSelection:
    """Which Workday integrations are in scope for the new account."""

    ats: bool = False
    crm: bool = False
    hcm: bool = False

    def integration_name(self, enabled: bool) -> str:
        return WORKDAY_INTEGRATION_VALUE if enabled else ""


@dataclass(frozen=True, slots=True)
class ProvisioningFields:
    """Validated inputs for a Customer Tenant Provisioning Jira ticket."""

    account_name: str
    customer_tenant_prefix: str
    hs_region: str
    prod_wd_data_center: str
    preprod_wd_data_center: str
    production_wd_tenants: str
    preprod_wd_tenants: str
    countries: str
    client_emails_list: str
    company_type: str
    integrations: IntegrationSelection
    envs: str = DEFAULT_ENVS


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """A single field validation failure."""

    field: str
    message: str


@dataclass(frozen=True, slots=True)
class ValidationResult:
    """Outcome of validating provisioning inputs."""

    fields: ProvisioningFields | None = None
    issues: tuple[ValidationIssue, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return not self.issues and self.fields is not None
