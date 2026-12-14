"""Orchestrate SOW extraction and provisioning field mapping."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from provisioning.sow.constants import PROVISIONING_INPUT_KEYS
from provisioning.sow.mapper import SowFieldMapper
from provisioning.sow.models import RawSowFields, SowExtractionResult
from provisioning.sow.parser import SowTextParser
from provisioning.sow.text_extractor import read_text_source


class SowExtractionService:
    """Extract provisioning partial fields from a SOW document."""

    def __init__(
        self,
        parser: SowTextParser | None = None,
        mapper: SowFieldMapper | None = None,
    ) -> None:
        self._parser = parser or SowTextParser()
        self._mapper = mapper or SowFieldMapper()

    def extract_from_path(
        self,
        path: Path,
        supplement: dict[str, Any] | None = None,
    ) -> SowExtractionResult:
        text, method = read_text_source(path)
        return self.extract_from_text(
            text,
            extraction_method=method,
            supplement=supplement,
            source_name=path.name,
        )

    def extract_from_text(
        self,
        text: str,
        *,
        extraction_method: str = "text",
        supplement: dict[str, Any] | None = None,
        source_name: str | None = None,
    ) -> SowExtractionResult:
        warnings: list[str] = []
        raw = self._parser.parse(text)
        fields = self._mapper.to_provisioning_fields(raw)

        if supplement:
            fields = _merge_fields(fields, supplement)

        raw_labels = _raw_labels_dict(raw)
        populated = tuple(
            key for key in PROVISIONING_INPUT_KEYS if _is_populated(fields.get(key))
        )
        still_required = tuple(
            key for key in PROVISIONING_INPUT_KEYS if key not in populated
        )
        quality = _quality_for(text, populated)

        if quality == "none":
            warnings.append(
                "No usable text was extracted from the SOW. The PDF may be "
                "image-only (scanned). Read the document visually, build a "
                "supplement JSON using references/sow-field-mapping.md, and "
                "re-run with --supplement."
            )
        elif quality == "partial" and still_required:
            warnings.append(
                "Only some SOW fields were detected automatically. Ask the user "
                "only for still_required keys, or provide --supplement for missing "
                "SOW values you read manually."
            )

        if source_name and quality != "none":
            warnings.append(f"Parsed SOW source: {source_name}")

        return SowExtractionResult(
            fields=fields,
            populated_keys=populated,
            still_required=still_required,
            extraction_quality=quality,
            extraction_method=extraction_method,
            warnings=tuple(warnings),
            raw_labels=raw_labels,
        )


def _merge_fields(
    base: dict[str, Any],
    supplement: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(base)
    for key, value in supplement.items():
        if _is_populated(value):
            merged[key] = value
    return merged


def _is_populated(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, set, dict)):
        return bool(value)
    return True


def _raw_labels_dict(raw: RawSowFields) -> dict[str, str]:
    labels: dict[str, str] = {}
    if raw.customer_name:
        labels["Customer Name"] = raw.customer_name
    if raw.data_center_location:
        labels["HiredScore Data Center Location"] = raw.data_center_location
    if raw.countries:
        labels["Country(ies)"] = raw.countries
    if raw.integrations:
        labels["integrations_in_scope"] = ", ".join(raw.integrations)
    return labels


def _quality_for(text: str, populated: tuple[str, ...]) -> str:
    alnum = sum(ch.isalnum() for ch in text)
    if alnum < 80:
        return "none"
    if len(populated) >= 3:
        return "good"
    if populated:
        return "partial"
    return "none"
