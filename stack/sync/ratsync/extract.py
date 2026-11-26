"""Textextraktion aus PDFs (Textebene). OCR für Scans folgt in Phase 3 (Docling)."""
from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

MIN_CHARS_PER_PAGE = 20


@dataclass
class Extracted:
    pages: list[str] = field(default_factory=list)
    empty_pages: list[int] = field(default_factory=list)  # 1-basiert

    @property
    def status(self) -> str:
        if not self.pages:
            return "error"
        if len(self.empty_pages) == len(self.pages):
            return "needs_ocr"
        return "ok"


def extract_pdf(path: str) -> Extracted:
    result = Extracted()
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            text = text.replace("\x00", "").strip()
            result.pages.append(text)
            if len(text) < MIN_CHARS_PER_PAGE:
                result.empty_pages.append(i)
    return result


def looks_like_pdf(path: str) -> bool:
    with open(path, "rb") as fh:
        return fh.read(5) == b"%PDF-"
