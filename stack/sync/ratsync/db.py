"""Datenbankzugriff (psycopg 3)."""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .oparl import object_hash, short_type

LOCK_KEY = 0x5241_5453  # "RATS": nur ein Sync-Lauf gleichzeitig


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, row_factory=dict_row, autocommit=True)


def try_lock(conn: psycopg.Connection) -> bool:
    return conn.execute("SELECT pg_try_advisory_lock(%s) AS ok", (LOCK_KEY,)).fetchone()["ok"]


def unlock(conn: psycopg.Connection) -> None:
    conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))


# --- Quellen -----------------------------------------------------------------

def ensure_source(conn, name: str, url: str, kind: str = "oparl", visibility: str = "public") -> int:
    row = conn.execute(
        """INSERT INTO source (name, kind, url, visibility) VALUES (%s, %s, %s, %s)
           ON CONFLICT (name) DO UPDATE SET url = EXCLUDED.url
           RETURNING id""", (name, kind, url, visibility)).fetchone()
    return row["id"]


def active_sources(conn, kind: str = "oparl") -> list[dict]:
    return conn.execute("SELECT * FROM source WHERE active AND kind = %s ORDER BY id", (kind,)).fetchall()


# --- Läufe -------------------------------------------------------------------

def start_run(conn, source_id: int, kind: str, since: dt.datetime | None) -> int:
    return conn.execute(
        "INSERT INTO sync_run (source_id, kind, since) VALUES (%s, %s, %s) RETURNING id",
        (source_id, kind, since)).fetchone()["id"]


def finish_run(conn, run_id: int, status: str, stats: dict[str, Any], message: str | None = None) -> None:
    conn.execute(
        """UPDATE sync_run SET status = %s, finished_at = now(), requests = %s,
               created = %s, updated = %s, unchanged = %s, deleted = %s,
               files_ok = %s, files_error = %s, counts = %s, message = %s
           WHERE id = %s""",
        (status, stats.get("requests", 0), stats.get("created", 0), stats.get("updated", 0),
         stats.get("unchanged", 0), stats.get("deleted", 0), stats.get("files_ok", 0),
         stats.get("files_error", 0), Jsonb(stats.get("counts", {})), message, run_id))


def log_error(conn, run_id: int | None, url: str | None, message: str) -> None:
    conn.execute("INSERT INTO sync_error (run_id, url, message) VALUES (%s, %s, %s)",
                 (run_id, url, message[:4000]))


def last_success_start(conn, source_id: int, kind: str) -> dt.datetime | None:
    row = conn.execute(
        """SELECT max(started_at) AS t FROM sync_run
           WHERE source_id = %s AND kind = %s AND status IN ('success', 'delayed')""",
        (source_id, kind)).fetchone()
    return row["t"]


def mark_stale_runs(conn) -> None:
    """Läufe, die beim Neustart noch als 'running' stehen, sind abgebrochen."""
    conn.execute("UPDATE sync_run SET status = 'aborted', finished_at = now(), "
                 "message = 'Prozess beendet, Lauf abgebrochen' WHERE status = 'running'")


# --- Fortsetzungspunkte ------------------------------------------------------

def get_cursor(conn, source_id: int, list_url: str) -> dict | None:
    return conn.execute("SELECT * FROM sync_cursor WHERE source_id = %s AND list_url = %s",
                        (source_id, list_url)).fetchone()


def set_cursor(conn, source_id: int, list_url: str, next_url: str | None,
               since: dt.datetime | None, run_id: int) -> None:
    conn.execute(
        """INSERT INTO sync_cursor (source_id, list_url, next_url, since, run_id, updated_at)
           VALUES (%s, %s, %s, %s, %s, now())
           ON CONFLICT (source_id, list_url) DO UPDATE
             SET next_url = EXCLUDED.next_url, since = EXCLUDED.since,
                 run_id = EXCLUDED.run_id, updated_at = now()""",
        (source_id, list_url, next_url, since, run_id))


# --- Objekte -----------------------------------------------------------------

def _parse_ts(value: Any) -> dt.datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def upsert_object(conn, source_id: int, obj: dict, run_id: int, embedded: bool) -> str:
    """Speichert ein OParl-Objekt. Rückgabe: 'created', 'updated', 'unchanged' oder 'deleted'.

    Eingebettete Kopien überschreiben nie ein Objekt, das schon als Listeneintrag
    (vollständig) gespeichert wurde.
    """
    typ = short_type(obj.get("type"))
    h = object_hash(obj)
    deleted = bool(obj.get("deleted"))
    modified = _parse_ts(obj.get("modified"))
    existing = conn.execute(
        "SELECT hash, embedded, deleted FROM oparl_object WHERE source_id = %s AND id = %s",
        (source_id, obj["id"])).fetchone()
    if existing is None:
        conn.execute(
            """INSERT INTO oparl_object (source_id, id, type, modified, deleted, data, hash,
                                         last_seen_run, embedded)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (source_id, obj["id"], typ, modified, deleted, Jsonb(obj), h, run_id, embedded))
        return "deleted" if deleted else "created"
    if embedded and not existing["embedded"]:
        return "unchanged"
    if existing["hash"] == h:
        conn.execute(
            """UPDATE oparl_object SET last_seen_run = %s, embedded = embedded AND %s
               WHERE source_id = %s AND id = %s""", (run_id, embedded, source_id, obj["id"]))
        return "unchanged"
    conn.execute(
        """UPDATE oparl_object SET type = %s, modified = %s, deleted = %s, data = %s, hash = %s,
               fetched_at = now(), last_seen_run = %s, embedded = embedded AND %s
           WHERE source_id = %s AND id = %s""",
        (typ, modified, deleted, Jsonb(obj), h, run_id, embedded, source_id, obj["id"]))
    if deleted and not existing["deleted"]:
        return "deleted"
    return "updated"


def mark_unseen_deleted(conn, source_id: int, typ: str, run_id: int) -> int:
    """Nach einem vollständigen Listenabruf: nicht mehr gelistete Objekte als gelöscht markieren."""
    cur = conn.execute(
        """UPDATE oparl_object SET deleted = TRUE, fetched_at = now()
           WHERE source_id = %s AND type = %s AND NOT embedded AND NOT deleted
             AND (last_seen_run IS NULL OR last_seen_run <> %s)""",
        (source_id, typ, run_id))
    return cur.rowcount


# --- Dateien -----------------------------------------------------------------

def files_to_extract(conn, source_id: int, limit: int, max_attempts: int = 3) -> list[dict]:
    return conn.execute(
        """SELECT o.id, o.modified, o.data->>'accessUrl' AS access_url,
                  o.data->>'downloadUrl' AS download_url, o.data->>'mimeType' AS mime_type,
                  t.sha256 AS old_sha, t.attempts AS attempts, t.status AS old_status
           FROM oparl_object o
           LEFT JOIN file_text t ON t.source_id = o.source_id AND t.file_id = o.id
           WHERE o.source_id = %s AND o.type = 'File' AND NOT o.deleted
             AND (t.file_id IS NULL
                  OR (t.status IN ('ok', 'needs_ocr', 'skipped')
                      AND o.modified IS NOT NULL AND (t.file_modified IS NULL OR o.modified > t.file_modified))
                  OR (t.status = 'error' AND t.attempts < %s))
           ORDER BY o.modified DESC NULLS LAST
           LIMIT %s""",
        (source_id, max_attempts, limit)).fetchall()


def save_file_text(conn, source_id: int, file_id: str, *, status: str, sha256: str | None,
                   size: int | None, mime_type: str | None, pages: list[str] | None,
                   empty_pages: list[int] | None, file_modified: dt.datetime | None,
                   error: str | None = None) -> None:
    conn.execute(
        """INSERT INTO file_text (source_id, file_id, status, sha256, bytes, mime_type, page_count,
                                  pages, empty_pages, file_modified, error)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (source_id, file_id) DO UPDATE SET
             status = EXCLUDED.status,
             sha256 = COALESCE(EXCLUDED.sha256, file_text.sha256),
             bytes = COALESCE(EXCLUDED.bytes, file_text.bytes),
             mime_type = EXCLUDED.mime_type,
             page_count = COALESCE(EXCLUDED.page_count, file_text.page_count),
             pages = COALESCE(EXCLUDED.pages, file_text.pages),
             empty_pages = COALESCE(EXCLUDED.empty_pages, file_text.empty_pages),
             file_modified = EXCLUDED.file_modified,
             extracted_at = now(),
             attempts = CASE WHEN EXCLUDED.status = 'error' THEN file_text.attempts + 1 ELSE 1 END,
             error = EXCLUDED.error""",
        (source_id, file_id, status, sha256, size, mime_type,
         len(pages) if pages is not None else None, pages, empty_pages, file_modified, error))


def touch_file_text(conn, source_id: int, file_id: str, file_modified: dt.datetime | None) -> None:
    conn.execute("UPDATE file_text SET file_modified = %s, extracted_at = now() "
                 "WHERE source_id = %s AND file_id = %s", (file_modified, source_id, file_id))


# --- Markdown (Docling) ----------------------------------------------------------

MARKDOWN_SCHEMA = """
CREATE TABLE IF NOT EXISTS file_markdown (
    source_id      INTEGER NOT NULL,
    file_id        TEXT NOT NULL,
    status         TEXT NOT NULL,
    source_sha256  TEXT,                -- file_text.sha256 der umgewandelten Fassung
    engine         TEXT NOT NULL,
    ocr            TEXT,                -- 'auto' (nur Bildbereiche) oder 'full'
    page_count     INTEGER,
    pages          TEXT[],              -- Markdown je Seite, Index 1 = Seite 1
    converted_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    seconds        REAL,
    attempts       INTEGER NOT NULL DEFAULT 1,
    error          TEXT,
    PRIMARY KEY (source_id, file_id),
    FOREIGN KEY (source_id, file_id) REFERENCES oparl_object(source_id, id) ON DELETE CASCADE
);
ALTER TABLE file_markdown ADD COLUMN IF NOT EXISTS quality REAL;
ALTER TABLE file_markdown DROP CONSTRAINT IF EXISTS file_markdown_status_check;
ALTER TABLE file_markdown ADD CONSTRAINT file_markdown_status_check
    CHECK (status IN ('ok', 'empty', 'low_quality', 'unavailable', 'error'));
CREATE OR REPLACE VIEW v_markdown_status AS
SELECT s.name AS source, coalesce(m.status, 'offen') AS status, count(*) AS n
FROM oparl_object o JOIN source s ON s.id = o.source_id
JOIN file_text t ON t.source_id = o.source_id AND t.file_id = o.id
LEFT JOIN file_markdown m ON m.source_id = o.source_id AND m.file_id = o.id
WHERE o.type = 'File' AND NOT o.deleted AND t.status IN ('ok', 'needs_ocr', 'skipped')
GROUP BY 1, 2;
"""


def ensure_markdown_schema(conn) -> None:
    conn.execute(MARKDOWN_SCHEMA)


def files_to_convert(conn, limit: int, max_attempts: int = 3) -> list[dict]:
    """Dateien mit neuem oder geändertem Inhalt; Scans und Nicht-PDFs zuerst."""
    return conn.execute(
        """SELECT o.source_id, o.id, o.data->>'accessUrl' AS access_url,
                  o.data->>'downloadUrl' AS download_url, o.data->>'mimeType' AS mime_type,
                  o.data->>'name' AS name, t.status AS text_status, t.sha256, t.page_count
           FROM oparl_object o
           JOIN source s ON s.id = o.source_id AND s.active
           JOIN file_text t ON t.source_id = o.source_id AND t.file_id = o.id
           LEFT JOIN file_markdown m ON m.source_id = o.source_id AND m.file_id = o.id
           WHERE o.type = 'File' AND NOT o.deleted AND t.status IN ('ok', 'needs_ocr', 'skipped')
             AND coalesce(o.data->>'accessUrl', o.data->>'downloadUrl') IS NOT NULL
             AND (m.file_id IS NULL
                  OR (m.status <> 'error' AND m.source_sha256 IS DISTINCT FROM t.sha256)
                  OR (m.status = 'error' AND m.attempts < %s))
           ORDER BY (m.status = 'error') NULLS FIRST,
                    CASE t.status WHEN 'needs_ocr' THEN 0 WHEN 'skipped' THEN 1 ELSE 2 END,
                    o.modified DESC NULLS LAST
           LIMIT %s""", (max_attempts, limit)).fetchall()


def save_markdown(conn, source_id: int, file_id: str, *, status: str, source_sha256: str | None,
                  engine: str, ocr: str | None, pages: list[str] | None, seconds: float | None,
                  error: str | None = None, quality: float | None = None) -> None:
    conn.execute(
        """INSERT INTO file_markdown (source_id, file_id, status, source_sha256, engine, ocr,
                                      page_count, pages, seconds, error, quality)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (source_id, file_id) DO UPDATE SET
             status = EXCLUDED.status, source_sha256 = EXCLUDED.source_sha256,
             engine = EXCLUDED.engine,
             ocr = COALESCE(EXCLUDED.ocr, file_markdown.ocr),
             page_count = COALESCE(EXCLUDED.page_count, file_markdown.page_count),
             pages = COALESCE(EXCLUDED.pages, file_markdown.pages),
             converted_at = now(), seconds = EXCLUDED.seconds,
             attempts = CASE WHEN EXCLUDED.status = 'error' THEN file_markdown.attempts + 1 ELSE 1 END,
             error = EXCLUDED.error,
             quality = COALESCE(EXCLUDED.quality, file_markdown.quality)""",
        (source_id, file_id, status, source_sha256, engine, ocr,
         len(pages) if pages is not None else None, pages, seconds, error, quality))


# --- Status ------------------------------------------------------------------

def status_summary(conn) -> dict:
    runs = conn.execute(
        """SELECT r.id, s.name AS source, r.kind, r.status, r.started_at, r.finished_at,
                  r.requests, r.created, r.updated, r.deleted, r.files_ok, r.files_error, r.message
           FROM sync_run r LEFT JOIN source s ON s.id = r.source_id
           ORDER BY r.id DESC LIMIT 10""").fetchall()
    counts = conn.execute("SELECT * FROM v_counts ORDER BY source, type").fetchall()
    files = conn.execute(
        """SELECT s.name AS source, coalesce(t.status, 'offen') AS status, count(*) AS n
           FROM oparl_object o JOIN source s ON s.id = o.source_id
           LEFT JOIN file_text t ON t.source_id = o.source_id AND t.file_id = o.id
           WHERE o.type = 'File' AND NOT o.deleted GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
    markdown = []
    if conn.execute("SELECT to_regclass('v_markdown_status') AS v").fetchone()["v"]:
        markdown = conn.execute("SELECT * FROM v_markdown_status ORDER BY source, status").fetchall()
    return {"runs": runs, "counts": counts, "files": files, "markdown": markdown}


def dumps(value: Any) -> str:
    return json.dumps(value, default=str, ensure_ascii=False, indent=2)
