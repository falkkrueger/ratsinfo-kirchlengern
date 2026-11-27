"""Konfiguration aus Umgebungsvariablen."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True)
class Config:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "DATABASE_URL", "postgresql://ratsinfo:ratsinfo@db:5432/ratsinfo"))
    user_agent: str = field(default_factory=lambda: os.environ.get(
        "USER_AGENT", "ratsinfo-rag/0.1 (OParl-Sync, SPD-Fraktion Kirchlengern)"))
    # Mindestabstand zwischen zwei Anfragen an dasselbe System (WAF-Schutz)
    min_interval: float = field(default_factory=lambda: _float("MIN_INTERVAL_SECONDS", 2.5))
    timeout: float = field(default_factory=lambda: _float("HTTP_TIMEOUT_SECONDS", 60))
    max_retries: int = field(default_factory=lambda: _int("HTTP_MAX_RETRIES", 6))
    max_file_mb: int = field(default_factory=lambda: _int("MAX_FILE_MB", 150))
    tmp_dir: str = field(default_factory=lambda: os.environ.get("TMP_DIR", "/tmp/ratsync"))
    timezone: str = field(default_factory=lambda: os.environ.get("TZ", "Europe/Berlin"))
    daily_at: str = field(default_factory=lambda: os.environ.get("DAILY_AT", "02:00"))
    full_weekday: int = field(default_factory=lambda: _int("FULL_SYNC_WEEKDAY", 6))  # 6 = Sonntag
    since_overlap_hours: int = field(default_factory=lambda: _int("SINCE_OVERLAP_HOURS", 24))
    seed_name: str | None = field(default_factory=lambda: os.environ.get("SEED_SOURCE_NAME"))
    seed_url: str | None = field(default_factory=lambda: os.environ.get("SEED_OPARL_URL"))
    # Phase 3: Docling
    docling_threads: int = field(default_factory=lambda: _int("DOCLING_THREADS", 4))
    docling_chunk_pages: int = field(default_factory=lambda: _int("DOCLING_CHUNK_PAGES", 25))
    docling_artifacts: str | None = field(default_factory=lambda: os.environ.get("DOCLING_ARTIFACTS_PATH"))
    docling_table_mode: str = field(default_factory=lambda: os.environ.get("DOCLING_TABLE_MODE", "accurate"))
    docling_ocr_scale: float = field(default_factory=lambda: _float("DOCLING_OCR_SCALE", 2.0))
    docling_ocr_engine: str = field(default_factory=lambda: os.environ.get("DOCLING_OCR_ENGINE", "tesseract"))
    convert_idle_minutes: int = field(default_factory=lambda: _int("CONVERT_IDLE_MINUTES", 30))
