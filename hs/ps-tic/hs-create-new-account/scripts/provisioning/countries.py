"""Load and query the Workday country catalog."""

from __future__ import annotations

from pathlib import Path


class CountryCatalog:
    """Case-insensitive lookup for valid Workday country names."""

    def __init__(self, names: frozenset[str], lookup: dict[str, str]) -> None:
        self._names = names
        self._lookup = lookup

    @classmethod
    def from_markdown(cls, path: Path) -> CountryCatalog:
        names = _parse_country_names_from_markdown(path.read_text(encoding="utf-8"))
        lookup = {name.casefold(): name for name in names}
        return cls(frozenset(names), lookup)

    @classmethod
    def default(cls) -> CountryCatalog:
        skill_root = Path(__file__).resolve().parent.parent.parent
        return cls.from_markdown(skill_root / "references" / "valid-countries.md")

    def canonical(self, name: str) -> str | None:
        """Return the canonical country name or ``None`` if unknown."""
        stripped = name.strip()
        if not stripped:
            return None
        return self._lookup.get(stripped.casefold())

    def validate_names(self, names: list[str]) -> tuple[list[str], list[str]]:
        """Return canonical names and any unrecognized entries."""
        canonical: list[str] = []
        unknown: list[str] = []
        for name in names:
            resolved = self.canonical(name)
            if resolved is None:
                unknown.append(name)
            else:
                canonical.append(resolved)
        return canonical, unknown


def _parse_country_names_from_markdown(text: str) -> list[str]:
    lines = text.splitlines()
    in_block = False
    names: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped == "```":
            in_block = not in_block
            continue
        if in_block and stripped:
            names.append(stripped)

    return names
