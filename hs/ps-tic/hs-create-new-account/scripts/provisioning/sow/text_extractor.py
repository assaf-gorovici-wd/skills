"""Extract plain text from SOW PDFs."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Protocol


class TextExtractor(Protocol):
    """Interface for document text extraction (dependency inversion)."""

    def extract(self, path: Path) -> tuple[str, str]:
        """Return ``(text, method_name)``."""


class PdfTextExtractor:
    """Try pypdf first, then ``pdftotext`` as a fallback."""

    def extract(self, path: Path) -> tuple[str, str]:
        text, method = self._extract_with_pypdf(path)
        if self._meaningful(text):
            return text, method

        if pdftotext := shutil.which("pdftotext"):
            text = self._extract_with_pdftotext(path, pdftotext)
            if self._meaningful(text):
                return text, "pdftotext"

        return text, method if text else "none"

    def _extract_with_pypdf(self, path: Path) -> tuple[str, str]:
        try:
            from pypdf import PdfReader
        except ImportError:
            return "", "pypdf_unavailable"

        try:
            reader = PdfReader(str(path))
            parts = [page.extract_text() or "" for page in reader.pages]
            return "\n".join(parts), "pypdf"
        except Exception as exc:
            return "", f"pypdf_failed:{type(exc).__name__}"

    def _extract_with_pdftotext(self, path: Path, binary: str) -> str:
        result = subprocess.run(
            [binary, "-layout", str(path), "-"],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.stdout if result.returncode == 0 else ""

    @staticmethod
    def _meaningful(text: str) -> bool:
        stripped = "".join(ch for ch in text if ch.isalnum())
        return len(stripped) >= 80


def read_text_source(path: Path) -> tuple[str, str]:
    """Read a ``.txt`` / ``.md`` file or extract text from a PDF."""
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8"), "text_file"
    if suffix == ".pdf":
        return PdfTextExtractor().extract(path)
    msg = f"Unsupported SOW file type: {suffix}"
    raise ValueError(msg)
