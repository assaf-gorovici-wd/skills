"""Parse SOW plain text into labeled fields."""

from __future__ import annotations

import re

from provisioning.sow.constants import (
    COUNTRIES_LABELS,
    CUSTOMER_NAME_LABELS,
    DATA_CENTER_LOCATION_LABELS,
    MODULES_SCOPE_TABLE_TITLE,
    PROJECT_SCOPE_INTEGRATION_ROWS,
    PROJECT_SCOPE_TABLE_TITLE,
)
from provisioning.sow.models import RawSowFields


class SowTextParser:
    """Extract raw SOW labels from document text."""

    def parse(self, text: str) -> RawSowFields:
        normalized = _normalize_whitespace(text)
        return RawSowFields(
            customer_name=_extract_label_value(normalized, CUSTOMER_NAME_LABELS),
            data_center_location=_extract_label_value(
                normalized,
                DATA_CENTER_LOCATION_LABELS,
            ),
            countries=_extract_label_value(normalized, COUNTRIES_LABELS),
            integrations=self._parse_integrations(normalized),
        )

    def _parse_integrations(self, text: str) -> tuple[str, ...]:
        section = _extract_project_scope_table_section(text)
        if section is None:
            return ()
        return _integrations_from_project_scope_section(section)


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", text)


def _extract_label_value(text: str, labels: tuple[str, ...]) -> str | None:
    for label in labels:
        pattern = re.compile(
            rf"(?i){re.escape(label)}\s*[:\-]?\s*([^\n]+)",
        )
        match = pattern.search(text)
        if not match:
            continue
        value = match.group(1).strip()
        value = re.sub(r"\s+", " ", value)
        if value:
            return value
    return None


def _extract_project_scope_table_section(text: str) -> str | None:
    text_cf = text.casefold()
    title = PROJECT_SCOPE_TABLE_TITLE.casefold()
    start = text_cf.find(title)
    if start < 0:
        return None

    start += len(title)
    end = len(text)
    modules_title = MODULES_SCOPE_TABLE_TITLE.casefold()
    modules_pos = text_cf.find(modules_title, start)
    if modules_pos >= 0:
        end = modules_pos
    return text[start:end]


def _integrations_from_project_scope_section(section: str) -> tuple[str, ...]:
    selected: list[str] = []
    for row_label, integration_key in PROJECT_SCOPE_INTEGRATION_ROWS.items():
        description = _extract_project_scope_row_description(section, row_label)
        if description is None:
            continue
        if _description_indicates_in_scope(description):
            selected.append(integration_key)
    return tuple(selected)


def _extract_project_scope_row_description(
    section: str,
    row_label: str,
) -> str | None:
    pattern = re.compile(
        rf"(?im)^\s*{re.escape(row_label)}\s+(.+?)\s*$",
    )
    match = pattern.search(section)
    if not match:
        return None
    return match.group(1).strip()


def _description_indicates_in_scope(description: str) -> bool:
    normalized = description.strip().casefold().rstrip(".")
    return normalized not in {"", "n/a", "na"}
