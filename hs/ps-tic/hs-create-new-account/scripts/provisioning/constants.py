"""Immutable configuration for HSDLV customer tenant provisioning."""

from __future__ import annotations

from typing import Final

PROD_WD_DATA_CENTERS: Final[frozenset[str]] = frozenset(
    {
        "wd1-prod",
        "wd3-prod",
        "wd5-prod",
        "wd12-prod",
        "wd103-prod",
        "wd107-prod",
        "wd108-prod",
        "wd115-prod",
        "wd116-prod",
        "wd118-prod",
        "wd501-prod",
        "wd502-prod",
    }
)

PREPROD_WD_DATA_CENTERS: Final[frozenset[str]] = frozenset(
    {
        "wd2-impl",
        "wd3-impl",
        "wd5-impl",
        "wd12-impl",
        "wd103-impl",
        "wd107-impl",
        "wd108-impl",
        "wd115-impl",
        "wd116-impl",
        "wd118-impl",
        "wd501-impl",
        "wd502-impl",
    }
)

HS_REGIONS: Final[frozenset[str]] = frozenset({"EU", "US"})

COMPANY_TYPES: Final[frozenset[str]] = frozenset(
    {"micro", "small", "medium", "large", "not_relevant"}
)

INTEGRATION_KEYS: Final[frozenset[str]] = frozenset({"ATS", "CRM", "HCM"})

COUNTRY_ALIASES: Final[dict[str, str]] = {
    "united states": "United States of America",
    "turkey": "Türkiye",
    "republic of korea": "Korea, Republic of",
}

DEFAULT_ENVS: Final[str] = "Preprod/Prod"
DEFAULT_COMPANY_TYPE: Final[str] = "medium"
WORKDAY_INTEGRATION_VALUE: Final[str] = "workday"

JIRA_PROJECT_KEY: Final[str] = "HSDLV"
JIRA_ISSUE_TYPE: Final[str] = "Task"
JIRA_PRIORITY: Final[str] = "Major"
JIRA_COMPONENT: Final[str] = "Not Applicable"
JIRA_EPIC_LINK: Final[str] = "HSDLV-52401"
JIRA_EPIC_CUSTOM_FIELD: Final[str] = "customfield_10006"
JIRA_BASE_URL: Final[str] = "https://jira2.workday.com/browse"

SELECTED_FOR_DEVELOPMENT_STATUS: Final[str] = "Selected for Development"
PROVISIONING_TRANSITION_NAMES: Final[tuple[str, ...]] = (
    "Selected for Development",
    # Jira exposes this transition name from Open; it lands on the status above.
    "Ready For Development",
)
