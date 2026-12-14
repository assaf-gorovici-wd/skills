"""SOW extraction result models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ExtractionQuality = Literal["good", "partial", "none"]


@dataclass(frozen=True, slots=True)
class RawSowFields:
    """Values read directly from SOW labels before provisioning mapping."""

    customer_name: str | None = None
    data_center_location: str | None = None
    countries: str | None = None
    integrations: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SowExtractionResult:
    """Provisioning partial fields extracted from a SOW."""

    fields: dict[str, Any] = field(default_factory=dict)
    populated_keys: tuple[str, ...] = ()
    still_required: tuple[str, ...] = ()
    extraction_quality: ExtractionQuality = "none"
    extraction_method: str = "none"
    warnings: tuple[str, ...] = ()
    raw_labels: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": True,
            "fields": self.fields,
            "populated_keys": list(self.populated_keys),
            "still_required": list(self.still_required),
            "extraction_quality": self.extraction_quality,
            "extraction_method": self.extraction_method,
            "warnings": list(self.warnings),
            "raw_labels": self.raw_labels,
        }
