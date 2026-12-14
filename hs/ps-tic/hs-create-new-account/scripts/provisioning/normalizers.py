"""Input normalization helpers."""

from __future__ import annotations

import re
from typing import Literal

from provisioning.constants import COUNTRY_ALIASES

_WD_SHORTHAND = re.compile(r"^wd\d+$", re.IGNORECASE)
_COUNTRY_SPLIT = re.compile(r"[,;\n]+")


def normalize_wd_data_center(
    value: str,
    *,
    suffix: Literal["prod", "impl"],
) -> str:
    """Normalize WD data-center shorthand (e.g. ``WD3`` → ``wd3-prod``)."""
    cleaned = value.strip().lower()
    if not cleaned:
        return cleaned
    if _WD_SHORTHAND.fullmatch(cleaned):
        return f"{cleaned}-{suffix}"
    return cleaned


def apply_country_alias(name: str) -> str:
    """Map common country aliases to canonical Workday names."""
    stripped = name.strip()
    if not stripped:
        return stripped
    return COUNTRY_ALIASES.get(stripped.casefold(), stripped)


def parse_country_names(raw: str | list[str] | None) -> list[str]:
    """Split free-form country input into individual names."""
    if raw is None:
        return []
    if isinstance(raw, list):
        parts = raw
    else:
        text = raw.strip()
        if not text:
            return []
        parts = _COUNTRY_SPLIT.split(text)

    return [apply_country_alias(part) for part in parts if part.strip()]


def format_countries_for_jira(names: list[str]) -> str:
    """Join validated country names for the Jira ``COUNTRIES`` field."""
    return ";".join(names)


def parse_integrations(raw: object) -> set[str]:
    """Parse integration selection from JSON-friendly input."""
    if raw is None:
        return set()
    if isinstance(raw, list):
        return {str(item).strip().upper() for item in raw if str(item).strip()}
    if isinstance(raw, dict):
        return {
            str(key).strip().upper()
            for key, enabled in raw.items()
            if enabled and str(key).strip()
        }
    if isinstance(raw, str):
        return {
            part.strip().upper() for part in re.split(r"[,;/\s]+", raw) if part.strip()
        }
    msg = f"Unsupported integrations value: {raw!r}"
    raise TypeError(msg)
