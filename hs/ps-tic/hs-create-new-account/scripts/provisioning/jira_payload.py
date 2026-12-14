"""Build Jira issue payloads from validated provisioning fields."""

from __future__ import annotations

import json
import re

from provisioning.constants import (
    DEFAULT_ENVS,
    JIRA_COMPONENT,
    JIRA_EPIC_CUSTOM_FIELD,
    JIRA_EPIC_LINK,
    JIRA_ISSUE_TYPE,
    JIRA_PRIORITY,
    JIRA_PROJECT_KEY,
    PROVISIONING_TRANSITION_NAMES,
    SELECTED_FOR_DEVELOPMENT_STATUS,
)
from provisioning.models import ProvisioningFields

_FIELD_ROWS: tuple[tuple[str, str], ...] = (
    ("ACCOUNT_NAME", "account_name"),
    ("CUSTOMER_TENANT_PREFIX", "customer_tenant_prefix"),
    ("ATS_INTEGRATION_NAME", "_ats_integration"),
    ("CRM_INTEGRATION_NAME", "_crm_integration"),
    ("HCM_INTEGRATION_NAME", "_hcm_integration"),
    ("HS_REGION", "hs_region"),
    ("ENVS", "envs"),
    ("COUNTRIES", "countries"),
    ("PROD_WD_DATA_CENTER", "prod_wd_data_center"),
    ("PREPROD_WD_DATA_CENTER", "preprod_wd_data_center"),
    ("PRODUCTION_WD_TENANTS", "production_wd_tenants"),
    ("PREPROD_WD_TENANTS", "preprod_wd_tenants"),
    ("COMPANY_TYPE", "company_type"),
    ("CLIENT_EMAILS_LIST", "client_emails_list"),
)

_ISSUE_KEY_RE = re.compile(r"^[A-Z]+-\d+$")


def build_issue_description(fields: ProvisioningFields) -> str:
    """Render the markdown table stored in the Jira description field."""
    lines = ["|Field|Value|"]
    for label, attr in _FIELD_ROWS:
        value = _escape_table_cell(_field_value(fields, attr))
        lines.append(f"|{label}|{value}|")
    return "\n".join(lines)


def build_issue_payload(fields: ProvisioningFields) -> dict[str, object]:
    """Return the REST body for ``POST /rest/api/2/issue``."""
    return {
        "fields": {
            "project": {"key": JIRA_PROJECT_KEY},
            "issuetype": {"name": JIRA_ISSUE_TYPE},
            "summary": (
                f"HiredScore Customer Tenant Provisioning - {fields.account_name}"
            ),
            "description": build_issue_description(fields),
            "priority": {"name": JIRA_PRIORITY},
            "components": [{"name": JIRA_COMPONENT}],
            JIRA_EPIC_CUSTOM_FIELD: JIRA_EPIC_LINK,
        }
    }


def build_create_issue_script(fields: ProvisioningFields) -> str:
    """Generate JavaScript for ``user-jira`` ``executeApi``."""
    payload = build_issue_payload(fields)
    payload_json = json.dumps(payload, indent=2)
    return f"""const payload = {payload_json};

const response = await jira('/rest/api/2/issue', {{
  method: 'POST',
  body: JSON.stringify(payload),
}});
return response;"""


def build_transition_script(issue_key: str) -> str:
    """Generate JavaScript to move a ticket to Selected for Development."""
    if not _ISSUE_KEY_RE.fullmatch(issue_key):
        msg = f"Invalid Jira issue key: {issue_key!r}"
        raise ValueError(msg)

    transition_names = PROVISIONING_TRANSITION_NAMES
    names_js = json.dumps(list(transition_names))
    status_name = SELECTED_FOR_DEVELOPMENT_STATUS
    return f"""const transitionNames = {names_js};
const transitions = await jira('/rest/api/2/issue/{issue_key}/transitions');
const data = await transitions.json();
const match = (data.transitions || []).find((item) =>
  transitionNames.some((name) =>
    item.name === name || (item.name || '').includes(name)
  )
);
if (!match?.id) {{
  throw new Error(
    'No transition to "{status_name}" found for issue {issue_key} ' +
    '(looked for: ' + transitionNames.join(', ') + ')'
  );
}}
const transitionId = match.id;

return await jira('/rest/api/2/issue/{issue_key}/transitions', {{
  method: 'POST',
  body: JSON.stringify({{ transition: {{ id: transitionId }} }}),
}});"""


def _field_value(fields: ProvisioningFields, attr: str) -> str:
    if attr == "_ats_integration":
        return fields.integrations.integration_name(fields.integrations.ats)
    if attr == "_crm_integration":
        return fields.integrations.integration_name(fields.integrations.crm)
    if attr == "_hcm_integration":
        return fields.integrations.integration_name(fields.integrations.hcm)
    value = getattr(fields, attr)
    return value if attr != "envs" else DEFAULT_ENVS


def _escape_table_cell(value: str) -> str:
    escaped = str(value).replace("|", "\\|")
    # Jira drops table borders when a cell is truly empty (consecutive `||`).
    return escaped if escaped else " "
