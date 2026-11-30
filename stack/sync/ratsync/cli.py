"""Kommandozeile und Dauerbetrieb.

    ratsync add-source NAME URL     OParl-Quelle anlegen
    ratsync run [--full] [--files-limit N]
    ratsync status
    ratsync daemon                 täglich DAILY_AT, sonntags Vollabgleich
    ratsync convert [--once] [--limit N]   Dateien mit Docling in Markdown umwandeln
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
import time
from zoneinfo import ZoneInfo

from . import db
from .config import Config
from .http import FetchError, ThrottledClient
from .sync import sync_files, sync_objects

log = logging.getLogger("ratsync")


def _client(cfg: Config) -> ThrottledClient:
    return ThrottledClient(cfg.user_agent, cfg.min_interval, cfg.timeout, cfg.max_retries)


def run_once(cfg: Config, full: bool = False, files_limit: int | None = None,
             files_hours: float | None = None) -> int:
    conn = db.connect(cfg.database_url)
    if not db.try_lock(conn):
        log.warning("Ein anderer Sync-Lauf ist aktiv, breche ab")
        return 2
    exit_code = 0
    try:
        db.mark_stale_runs(conn)
        if cfg.seed_name and cfg.seed_url:
            db.ensure_source(conn, cfg.seed_name, cfg.seed_url)
        for source in db.active_sources(conn):
            exit_code |= _run_source(conn, cfg, source, full, files_limit, files_hours)
    finally:
        db.unlock(conn)
        conn.close()
    return exit_code


def _run_source(conn, cfg: Config, source: dict, full: bool, files_limit, files_hours) -> int:
    client = _client(cfg)
    code = 0
    try:
        last = db.last_success_start(conn, source["id"], "objects")
        since = None if (full or last is None) else last - dt.timedelta(hours=cfg.since_overlap_hours)
        run_id = db.start_run(conn, source["id"], "objects", since)
        log.info("[%s] Objekte %s", source["name"], "Vollabgleich" if since is None else f"seit {since}")
        status, msg = "success", None
        try:
            stats, problems = sync_objects(conn, client, source, run_id, since)
            if problems:
                status, msg = "error", "; ".join(problems)[:2000]
            elif client.delayed:
                status, msg = "delayed", "Server hat gebremst (429/5xx), Lauf aber vollständig"
        except FetchError as exc:
            stats, status, msg = None, "error", str(exc)
            db.log_error(conn, run_id, exc.url, str(exc))
        db.finish_run(conn, run_id, status, stats.as_dict(client.requests) if stats else
                      {"requests": client.requests}, msg)
        log.info("[%s] Objekte: %s %s", source["name"], status, stats.as_dict(client.requests) if stats else msg)
        if status == "error":
            code = 1

        req_before = client.requests
        run_id = db.start_run(conn, source["id"], "files", None)
        deadline = time.monotonic() + files_hours * 3600 if files_hours else None
        fstatus, fmsg = "success", None
        try:
            fstats = sync_files(conn, client, source, run_id, max_bytes=cfg.max_file_mb << 20,
                                tmp_dir=cfg.tmp_dir, deadline=deadline, limit=files_limit)
        except FetchError as exc:
            from .sync import Stats
            fstats, fstatus, fmsg = Stats(), "error", f"Abbruch: {exc}"
        d = fstats.as_dict(client.requests - req_before)
        if fstatus == "success" and d["files_error"]:
            fstatus, fmsg = "delayed", f"{d['files_error']} Dateien fehlerhaft, werden erneut versucht"
        db.finish_run(conn, run_id, fstatus, d, fmsg)
        log.info("[%s] Dateien: %s ok=%s fehler=%s", source["name"], fstatus, d["files_ok"], d["files_error"])
        if fstatus == "error":
            code = 1
    finally:
        client.close()
    return code


def _next_run(now: dt.datetime, daily_at: str) -> dt.datetime:
    hh, mm = (int(x) for x in daily_at.split(":"))
    nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if nxt <= now:
        nxt += dt.timedelta(days=1)
    return nxt


def daemon(cfg: Config) -> None:
    tz = ZoneInfo(cfg.timezone)
    conn = db.connect(cfg.database_url)
    try:
        if cfg.seed_name and cfg.seed_url:
            db.ensure_source(conn, cfg.seed_name, cfg.seed_url)
        never = all(db.last_success_start(conn, s["id"], "objects") is None for s in db.active_sources(conn))
    finally:
        conn.close()
    if never:
        log.info("Noch kein erfolgreicher Lauf: starte Erstabzug sofort")
        try:
            run_once(cfg, full=True)
        except Exception:  # nicht in eine Neustartschleife laufen
            log.exception("Erstabzug fehlgeschlagen, nächster Versuch zum regulären Termin")
    while True:
        now = dt.datetime.now(tz)
        nxt = _next_run(now, cfg.daily_at)
        log.info("Nächster Lauf: %s", nxt.isoformat())
        time.sleep(max(1.0, (nxt - now).total_seconds()))
        full = nxt.weekday() == cfg.full_weekday
        try:
            run_once(cfg, full=full, files_hours=20)
        except Exception:  # Dienst soll weiterlaufen
            log.exception("Lauf fehlgeschlagen")


def convert_daemon(cfg: Config, once: bool = False, limit: int | None = None) -> int:
    from .convert import DoclingConverter, convert_files

    log.info("Lade Docling (CPU, %d Threads)", cfg.docling_threads)
    converter = DoclingConverter(threads=cfg.docling_threads, chunk_pages=cfg.docling_chunk_pages,
                                 artifacts_path=cfg.docling_artifacts, table_mode=cfg.docling_table_mode,
                                 ocr_scale=cfg.docling_ocr_scale, ocr_engine=cfg.docling_ocr_engine)
    while True:
        conn = db.connect(cfg.database_url)
        client = _client(cfg)
        try:
            counts = convert_files(conn, client, converter, tmp_dir=cfg.tmp_dir,
                                   max_bytes=cfg.max_file_mb << 20, limit=limit)
            log.info("Umwandlung: %s", counts)
        except FetchError as exc:
            log.warning("Ratsinfo bremst (%s), Pause", exc)
        except Exception:  # Dienst soll weiterlaufen
            log.exception("Umwandlung fehlgeschlagen")
        finally:
            client.close()
            conn.close()
        if once:
            return 0
        time.sleep(cfg.convert_idle_minutes * 60)


def _embed_client(cfg: Config):
    from .embed import EmbeddingClient

    if not cfg.openrouter_api_key:
        raise SystemExit("OPENROUTER_API_KEY fehlt")
    return EmbeddingClient(cfg.openrouter_api_key, cfg.embed_model, base_url=cfg.embed_base_url,
                           dimensions=cfg.embed_dim if cfg.embed_send_dim else None)


def embed_daemon(cfg: Config, once: bool = False, limit: int | None = None) -> int:
    from .embed import chunk_pending_files, embed_pending

    conn = db.connect(cfg.database_url)
    try:
        db.ensure_chunk_schema(conn, cfg.embed_dim)
    finally:
        conn.close()
    client = _embed_client(cfg)
    try:
        while True:
            conn = db.connect(cfg.database_url)
            try:
                files = 0
                while n := chunk_pending_files(conn, limit=200):
                    files += n
                tokens = client.tokens
                done = embed_pending(conn, client, batch=cfg.embed_batch, limit=limit)
                log.info("Einbettung: %d Dateien zerlegt, %d Abschnitte eingebettet, %d Tokens",
                         files, done, client.tokens - tokens)
            except Exception:  # Dienst soll weiterlaufen
                log.exception("Einbettung fehlgeschlagen")
                if once:
                    return 1
            finally:
                conn.close()
            if once:
                return 0
            time.sleep(cfg.embed_idle_minutes * 60)
    finally:
        client.close()


def search_cmd(cfg: Config, question: str, k: int) -> int:
    from .embed import search

    client = _embed_client(cfg)
    try:
        with db.connect(cfg.database_url) as conn:
            for i, h in enumerate(search(conn, client, question, k=k), start=1):
                ctx = h.get("ctx") or {}
                title = " · ".join(str(x) for x in (ctx.get("kind"), ctx.get("parent_title"),
                                                     ctx.get("reference"), ctx.get("date")) if x)
                print(f"{i}. [{h['score']:.4f} v={h['vec_rank']} t={h['text_rank']}] {title}")
                print(f"   {ctx.get('file_name') or ''}, S. {h['page']}  {h['link'] or ''}")
                print("   " + " ".join(h["text"].split())[:300])
    finally:
        client.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="ratsync")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_add = sub.add_parser("add-source")
    p_add.add_argument("name")
    p_add.add_argument("url")
    p_run = sub.add_parser("run")
    p_run.add_argument("--full", action="store_true")
    p_run.add_argument("--files-limit", type=int)
    sub.add_parser("status")
    sub.add_parser("daemon")
    p_conv = sub.add_parser("convert")
    p_conv.add_argument("--once", action="store_true")
    p_conv.add_argument("--limit", type=int)
    p_emb = sub.add_parser("embed")
    p_emb.add_argument("--once", action="store_true")
    p_emb.add_argument("--limit", type=int)
    p_search = sub.add_parser("search")
    p_search.add_argument("question")
    p_search.add_argument("-k", type=int, default=8)
    args = parser.parse_args(argv)
    cfg = Config()

    if args.cmd == "add-source":
        with db.connect(cfg.database_url) as conn:
            print(db.ensure_source(conn, args.name, args.url))
        return 0
    if args.cmd == "run":
        return run_once(cfg, full=args.full, files_limit=args.files_limit)
    if args.cmd == "status":
        with db.connect(cfg.database_url) as conn:
            print(db.dumps(db.status_summary(conn)))
        return 0
    if args.cmd == "daemon":
        daemon(cfg)
    if args.cmd == "convert":
        return convert_daemon(cfg, once=args.once, limit=args.limit)
    if args.cmd == "embed":
        return embed_daemon(cfg, once=args.once, limit=args.limit)
    if args.cmd == "search":
        return search_cmd(cfg, args.question, args.k)
    return 0


if __name__ == "__main__":
    sys.exit(main())
