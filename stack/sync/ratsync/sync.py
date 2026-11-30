"""OParl-Abgleich: Objekte und Dateitexte."""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import tempfile
import time
from collections import Counter, defaultdict
from typing import Any

from . import db
from .extract import extract_pdf, looks_like_pdf
from .http import FetchError, ThrottledClient
from .oparl import BODY_LISTS, embedded_objects, is_oparl_object, page_items, short_type, with_query

log = logging.getLogger(__name__)


class Stats:
    def __init__(self) -> None:
        self.total: Counter[str] = Counter()
        self.by_type: dict[str, Counter[str]] = defaultdict(Counter)
        self.errors = 0

    def add(self, typ: str | None, result: str) -> None:
        self.total[result] += 1
        self.by_type[typ or "?"][result] += 1

    def as_dict(self, requests: int) -> dict[str, Any]:
        return {
            "requests": requests,
            "created": self.total["created"], "updated": self.total["updated"],
            "unchanged": self.total["unchanged"], "deleted": self.total["deleted"],
            "files_ok": self.total["file_ok"], "files_error": self.total["file_error"],
            "counts": {t: dict(c) for t, c in sorted(self.by_type.items())},
        }


def _store_page(conn, source_id: int, items: list, run_id: int, stats: Stats) -> None:
    for item in items:
        if not is_oparl_object(item):
            continue
        stats.add(short_type(item.get("type")), db.upsert_object(conn, source_id, item, run_id, embedded=False))
        for emb in embedded_objects(item):
            res = db.upsert_object(conn, source_id, emb, run_id, embedded=True)
            if res != "unchanged":
                stats.add(short_type(emb.get("type")), res)


def _walk_list(conn, client: ThrottledClient, source_id: int, list_url: str, run_id: int,
               since: dt.datetime | None, stats: Stats) -> bool:
    """Ruft eine Liste seitenweise ab. Rückgabe: True, wenn sie ab Seite 1 vollständig gelesen wurde."""
    cursor = db.get_cursor(conn, source_id, list_url)
    if cursor and cursor["next_url"]:
        url, since, from_start = cursor["next_url"], cursor["since"], False
        log.info("Setze %s fort bei %s", list_url, url)
    else:
        url = with_query(list_url, modified_since=since.isoformat(timespec="seconds")) if since else list_url
        from_start = True
    while url:
        try:
            items, nxt = page_items(client.get_json(url))
        except FetchError as exc:
            # SD.NET RIM antwortet auf modified_since ohne Änderungen mit 404 (code 802)
            if exc.status == 404 and "modified_since=" in url:
                log.info("%s: keine Änderungen seit %s", list_url, since)
                items, nxt = [], None
            elif exc.status == 400 and "modified_since=" in url:
                # manche Listen (location) lehnen modified_since ab: ganze Liste holen
                log.info("%s: modified_since abgelehnt, hole die ganze Liste", list_url)
                url = list_url
                continue
            else:
                raise
        with conn.transaction():
            _store_page(conn, source_id, items, run_id, stats)
            db.set_cursor(conn, source_id, list_url, nxt, since, run_id)
        url = nxt
    return from_start


def sync_objects(conn, client: ThrottledClient, source: dict, run_id: int,
                 since: dt.datetime | None) -> tuple[Stats, list[str]]:
    """Gleicht alle Entitäten einer OParl-Quelle ab. `since=None` = Vollabgleich."""
    stats = Stats()
    problems: list[str] = []
    sid = source["id"]
    system = client.get_json(source["url"])
    if not is_oparl_object(system):
        raise FetchError(source["url"], "kein OParl-System-Objekt")
    with conn.transaction():
        stats.add("System", db.upsert_object(conn, sid, system, run_id, embedded=False))
    body_url = system.get("body")
    bodies: list[dict] = []
    url = body_url
    while url:
        items, url = page_items(client.get_json(url))
        bodies.extend(b for b in items if is_oparl_object(b))
    with conn.transaction():
        _store_page(conn, sid, bodies, run_id, stats)

    for body in bodies:
        for key, typ in BODY_LISTS.items():
            list_url = body.get(key)
            if not isinstance(list_url, str):
                continue
            try:
                complete = _walk_list(conn, client, sid, list_url, run_id, since, stats)
            except Exception as exc:  # eine kaputte Liste darf den Lauf nicht beenden
                err_url = exc.url if isinstance(exc, FetchError) else list_url
                detail = str(exc) if isinstance(exc, FetchError) else f"{type(exc).__name__}: {exc}"
                msg = f"{body.get('name', body['id'])} / {key}: {detail}"
                log.error(msg, exc_info=not isinstance(exc, FetchError))
                problems.append(msg)
                db.log_error(conn, run_id, err_url, msg)
                if len(problems) >= 3:
                    problems.append("Abbruch nach drei fehlgeschlagenen Listen")
                    return stats, problems
                continue
            if since is None and complete:
                n = db.mark_unseen_deleted(conn, sid, typ, run_id)
                if n:
                    log.info("%s: %d nicht mehr gelistete Objekte als gelöscht markiert", typ, n)
                    stats.total["deleted"] += n
                    stats.by_type[typ]["deleted"] += n
    return stats, problems


def sync_files(conn, client: ThrottledClient, source: dict, run_id: int, *, max_bytes: int,
               tmp_dir: str, batch: int = 50, deadline: float | None = None,
               limit: int | None = None) -> Stats:
    """Lädt neue oder geänderte Dateien, liest den Text aus und löscht die Datei wieder."""
    stats = Stats()
    sid = source["id"]
    os.makedirs(tmp_dir, exist_ok=True)
    done = 0
    while True:
        if deadline and time.monotonic() > deadline:
            log.info("Zeitfenster für Dateien erreicht, Rest folgt im nächsten Lauf")
            break
        n = batch if limit is None else min(batch, limit - done)
        if n <= 0:
            break
        rows = db.files_to_extract(conn, sid, n)
        if not rows:
            break
        for row in rows:
            _process_file(conn, client, sid, row, run_id, stats, max_bytes, tmp_dir)
            done += 1
            if deadline and time.monotonic() > deadline:
                break
    return stats


def _process_file(conn, client, sid, row, run_id, stats, max_bytes, tmp_dir) -> None:
    url = row["access_url"] or row["download_url"]
    if not url:
        db.save_file_text(conn, sid, row["id"], status="error", sha256=None, size=None,
                          mime_type=row["mime_type"], pages=None, empty_pages=None,
                          file_modified=row["modified"], error="keine accessUrl/downloadUrl")
        stats.add("File", "file_error")
        return
    fd, path = tempfile.mkstemp(dir=tmp_dir, suffix=".bin")
    os.close(fd)
    try:
        size = client.download(url, path, max_bytes)
        sha = _sha256(path)
        if row["old_sha"] == sha and row["old_status"] in ("ok", "needs_ocr", "skipped"):
            db.touch_file_text(conn, sid, row["id"], row["modified"])
            stats.add("File", "unchanged")
            return
        if not looks_like_pdf(path):
            db.save_file_text(conn, sid, row["id"], status="skipped", sha256=sha, size=size,
                              mime_type=row["mime_type"], pages=None, empty_pages=None,
                              file_modified=row["modified"], error="kein PDF, folgt mit Docling")
            stats.add("File", "file_ok")
            return
        ext = extract_pdf(path)
        db.save_file_text(conn, sid, row["id"], status=ext.status, sha256=sha, size=size,
                          mime_type=row["mime_type"], pages=ext.pages, empty_pages=ext.empty_pages,
                          file_modified=row["modified"])
        stats.add("File", "file_ok")
    except FetchError as exc:
        _file_error(conn, sid, row, run_id, stats, exc.url, str(exc))
        if exc.status in (429, 503):
            raise
    except Exception as exc:  # defekte PDFs u. Ä.
        _file_error(conn, sid, row, run_id, stats, url, f"{type(exc).__name__}: {exc}")
    finally:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _file_error(conn, sid, row, run_id, stats, url, message) -> None:
    log.warning("Datei %s: %s", row["id"], message)
    db.save_file_text(conn, sid, row["id"], status="error", sha256=None, size=None,
                      mime_type=row["mime_type"], pages=None, empty_pages=None,
                      file_modified=row["modified"], error=message[:2000])
    db.log_error(conn, run_id, url, f"Datei {row['id']}: {message}")
    stats.add("File", "file_error")


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
