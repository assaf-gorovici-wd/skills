"""Map raw SOW labels to provisioning JSON fields."""

from __future__ import annotations

import re
from typing import Any

from provisioning.sow.constants import HS_REGION_FROM_DC_LOCATION
from provisioning.sow.models import RawSowFields

_CUSTOMER_LEGAL_SUFFIX = re.compile(
    r'\s*[\(\uFF08]\s*["\u201c\u201d\']?Customer["\u201c\u201d\']?\s*[\)\uFF09]\s*$',
    re.IGNORECASE,
)


class SowFieldMapper:
    """Convert parsed SOW labels into provisioning partial input."""

    def to_provisioning_fields(self, raw: RawSowFields) -> dict[str, Any]:
        fields: dict[str, Any] = {}

        if raw.customer_name:
            fields["account_name"] = _clean_customer_name(raw.customer_name)

        if raw.data_center_location:
            region = _map_data_center_location(raw.data_center_location)
            if region:
                fields["hs_region"] = region

        if raw.countries:
            fields["countries"] = raw.countries

        if raw.integrations:
            fields["integrations"] = list(raw.integrations)

        return fields


def _clean_customer_name(name: str) -> str:
    """Strip legal suffixes such as ``("Customer")`` from SOW customer names."""
    cleaned = _CUSTOMER_LEGAL_SUFFIX.sub("", name.strip())
    return cleaned.strip()


def _map_data_center_location(value: str) -> str | None:
    cleaned = value.strip().casefold()
    if cleaned in HS_REGION_FROM_DC_LOCATION:
        return HS_REGION_FROM_DC_LOCATION[cleaned]

    for key, region in HS_REGION_FROM_DC_LOCATION.items():
        if key in cleaned:
            return region

    return None
