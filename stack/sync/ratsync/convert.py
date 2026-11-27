"""Phase 3: Dateien mit Docling in Markdown umwandeln (OCR de/en, Tabellen).

Läuft als eigener Dienst (`ratsync convert`). Die Datei wird erneut geladen,
umgewandelt und sofort wieder gelöscht; in der DB landet nur Markdown je Seite.
Während ein Sync-Lauf aktiv ist, pausiert der Dienst, damit nie zwei Prozesse
gleichzeitig das Ratsinfosystem abfragen.
"""
from __future__ import annotations

import logging
import mimetypes
import os
import re
import tempfile
import time
from dataclasses import dataclass, field

from . import db
from .http import FetchError, ThrottledClient

log = logging.getLogger(__name__)

ENGINE = "docling"
MAX_ATTEMPTS = 3
MAX_CONSECUTIVE_ERRORS = 5  # danach ist eher Docling kaputt als die Dateien

_EXT = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/html": ".html",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/tiff": ".tif",
}


def guess_extension(mime_type: str | None, name: str | None) -> str:
    if mime_type and mime_type.lower() in _EXT:
        return _EXT[mime_type.lower()]
    if name and "." in name[-6:]:
        return "." + name.rsplit(".", 1)[-1].lower()
    return (mimetypes.guess_extension(mime_type or "") or ".pdf")


_MD_NOISE = re.compile(r"<!--.*?-->|[|#*_`>]|-{3,}")
_WORD = re.compile(r"^[(\"„]?[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß-]{2,}[.,;:!?)\"“]*$")
_NUMBER = re.compile(r"^[(]?[+-]?\d[\d.,/%€-]+[)]?$")
MIN_QUALITY = 0.5  # Anteil plausibler Wörter, darunter gilt OCR als Zeichensalat


def text_quality(pages: list[str]) -> float | None:
    """Anteil plausibler Wörter und Zahlen (0..1); None, wenn kein Text da ist.

    Einzelzeichen, Satzzeichenreste und Fragmente wie "M;t" zählen als Müll.
    """
    tokens = _MD_NOISE.sub(" ", " ".join(pages)).split()
    if not tokens:
        return None
    good = sum(1 for t in tokens if (_WORD.match(t) and re.search(r"[aeiouäöüyAEIOUÄÖÜ]", t))
               or _NUMBER.match(t))
    return good / len(tokens)


@dataclass
class Converted:
    pages: list[str] = field(default_factory=list)
    ocr: str = "auto"

    @property
    def quality(self) -> float | None:
        return text_quality(self.pages)

    @property
    def status(self) -> str:
        q = self.quality
        if q is None:
            return "empty"
        if self.ocr == "full" and q < MIN_QUALITY:
            return "low_quality"  # z. B. Handschrift: später an ein Vision-Modell
        return "ok"


class DoclingConverter:
    """Kapselt Docling, damit Tests ohne die schwere Abhängigkeit laufen.

    Speichersparend: Es ist immer nur eine Pipeline geladen (normal oder volle OCR),
    alle Stufen arbeiten seitenweise (Batchgröße 1).
    """

    def __init__(self, threads: int = 4, chunk_pages: int = 25, artifacts_path: str | None = None,
                 table_mode: str = "accurate", ocr_scale: float = 2.0, ocr_engine: str = "tesseract"):
        self.chunk_pages = chunk_pages
        self.threads = threads
        self.artifacts_path = artifacts_path
        self.table_mode = table_mode
        self.ocr_scale = ocr_scale
        self.ocr_engine = ocr_engine
        self._mode: bool | None = None
        self._conv = None
        self._build(False)  # Optionen früh prüfen; Modelle lädt Docling erst bei Bedarf

    def _build(self, force_ocr: bool):
        import gc

        from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import (EasyOcrOptions, PdfPipelineOptions, TableFormerMode,
                                                        TesseractCliOcrOptions)
        from docling.datamodel.settings import settings
        from docling.document_converter import DocumentConverter, PdfFormatOption

        if self._mode is force_ocr and self._conv is not None:
            return self._conv
        self._conv = None
        gc.collect()
        settings.perf.page_batch_size = 1
        opts = PdfPipelineOptions(do_ocr=True, do_table_structure=True)
        opts.table_structure_options.mode = (TableFormerMode.FAST if self.table_mode == "fast"
                                             else TableFormerMode.ACCURATE)
        opts.table_structure_options.do_cell_matching = True
        if self.ocr_engine == "easyocr":
            opts.ocr_options = EasyOcrOptions(lang=["de", "en"], force_full_page_ocr=force_ocr,
                                              scale=self.ocr_scale, download_enabled=not self.artifacts_path)
        else:
            # Tesseract erkennt die Seitenlage (OSD) und dreht quer liegende Scans zurück.
            opts.ocr_options = TesseractCliOcrOptions(lang=["deu", "eng"], force_full_page_ocr=force_ocr)
        opts.accelerator_options = AcceleratorOptions(num_threads=self.threads, device=AcceleratorDevice.CPU)
        opts.images_scale = 1.0
        opts.generate_page_images = False
        opts.generate_picture_images = False
        opts.ocr_batch_size = opts.layout_batch_size = opts.table_batch_size = 1
        opts.queue_max_size = 2
        if self.artifacts_path:
            opts.artifacts_path = self.artifacts_path
        self._conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
        self._mode = force_ocr
        return self._conv

    def convert(self, path: str, force_ocr: bool, page_count: int | None) -> Converted:
        conv = self._build(force_ocr)
        out = Converted(ocr="full" if force_ocr else "auto")
        if path.endswith(".pdf") and page_count:
            # In Blöcken umwandeln, damit große Haushaltspläne den Speicher nicht sprengen.
            for start in range(1, page_count + 1, self.chunk_pages):
                end = min(page_count, start + self.chunk_pages - 1)
                doc = conv.convert(path, page_range=(start, end)).document
                for p in range(start, end + 1):
                    out.pages.append(doc.export_to_markdown(page_no=p).strip())
            return out
        doc = conv.convert(path).document
        nums = sorted(doc.pages) if doc.pages else []
        if nums:
            out.pages = [doc.export_to_markdown(page_no=p).strip() for p in nums]
        else:  # Formate ohne Seiten (docx, html)
            out.pages = [doc.export_to_markdown().strip()]
        return out


def _sync_running(conn) -> bool:
    row = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM sync_run WHERE status = 'running' "
        "AND started_at > now() - interval '20 hours') AS busy").fetchone()
    return row["busy"]


def convert_files(conn, client: ThrottledClient, converter, *, tmp_dir: str, max_bytes: int,
                  limit: int | None = None, deadline: float | None = None,
                  pause=lambda: time.sleep(300)) -> dict[str, int]:
    """Wandelt offene Dateien aller aktiven Quellen um. Rückgabe: Zähler."""
    db.ensure_markdown_schema(conn)
    os.makedirs(tmp_dir, exist_ok=True)
    counts = {"ok": 0, "empty": 0, "low_quality": 0, "error": 0}
    done = 0
    streak = 0
    while limit is None or done < limit:
        if deadline and time.monotonic() > deadline:
            break
        if _sync_running(conn):
            log.info("Sync-Lauf aktiv, Umwandlung pausiert")
            pause()
            continue
        rows = db.files_to_convert(conn, 1, MAX_ATTEMPTS)
        if not rows:
            break
        row = rows[0]
        result = _convert_one(conn, client, converter, row, tmp_dir, max_bytes)
        counts[result] += 1
        done += 1
        streak = streak + 1 if result == "error" else 0
        if streak >= MAX_CONSECUTIVE_ERRORS:
            raise RuntimeError(f"{streak} Fehler in Folge, Umwandlung angehalten (siehe file_markdown.error)")
    return counts


def _convert_one(conn, client, converter, row: dict, tmp_dir: str, max_bytes: int) -> str:
    url = row["access_url"] or row["download_url"]
    ext = guess_extension(row["mime_type"], row["name"])
    fd, path = tempfile.mkstemp(dir=tmp_dir, suffix=ext)
    os.close(fd)
    started = time.monotonic()
    try:
        client.download(url, path, max_bytes)
        if ext == ".pdf" and not _is_pdf(path):
            raise ValueError("Antwort ist kein PDF")
        res = converter.convert(path, force_ocr=row["text_status"] == "needs_ocr",
                                page_count=row["page_count"])
        db.save_markdown(conn, row["source_id"], row["id"], status=res.status,
                         source_sha256=row["sha256"], engine=ENGINE, ocr=res.ocr, pages=res.pages,
                         seconds=time.monotonic() - started, quality=res.quality)
        log.info("Datei %s: %s, %d Seiten in %.0f s", row["id"], res.status, len(res.pages),
                 time.monotonic() - started)
        return res.status
    except FetchError as exc:
        _error(conn, row, str(exc), started)
        if exc.status in (429, 503):
            raise
        return "error"
    except Exception as exc:  # defekte Dateien, Docling-Fehler, Speicher
        _error(conn, row, f"{type(exc).__name__}: {exc}", started)
        return "error"
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _error(conn, row, message: str, started: float) -> None:
    log.warning("Datei %s: %s", row["id"], message)
    db.save_markdown(conn, row["source_id"], row["id"], status="error", source_sha256=row["sha256"],
                     engine=ENGINE, ocr=None, pages=None, seconds=time.monotonic() - started,
                     error=message[:2000])


def _is_pdf(path: str) -> bool:
    with open(path, "rb") as fh:
        return fh.read(5) == b"%PDF-"
