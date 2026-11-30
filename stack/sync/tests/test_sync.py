"""Tests gegen eine nachgebaute OParl-Schnittstelle (httpx.MockTransport).

Die Integrationstests brauchen eine leere PostgreSQL-Datenbank in TEST_DATABASE_URL.
"""
from __future__ import annotations

import datetime as dt
import os
import pathlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pymupdf
import pytest

from ratsync import db
from ratsync.http import FetchError, ThrottledClient
from ratsync.oparl import embedded_objects, object_hash, page_items, short_type, with_query
from ratsync.sync import sync_files, sync_objects

BASE = "https://ris.example/oparl/v1.1"
T = "https://schema.oparl.org/1.1/"
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "db" / "init" / "001_schema.sql"


def _pdf_bytes(text: str | None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


class FakeOParl:
    """Kleine OParl-Schnittstelle mit 2 Seiten Papers und eingebetteten Dateien."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail_429 = 0
        self.paper_name = "Antrag Radweg"
        self.include_paper_2 = True
        self.person_404_when_unchanged = False

    def paper(self, n: int) -> dict:
        return {
            "id": f"{BASE}/paper/{n}", "type": T + "Paper", "name": self.paper_name if n == 1 else f"Vorlage {n}",
            "reference": f"2026/{n}", "modified": "2026-11-20T18:00:00+01:00",
            "web": f"https://ris.example/vorgang/{n}",
            "mainFile": {"id": f"{BASE}/file/{n}", "type": T + "File", "name": f"Datei {n}",
                         "mimeType": "application/pdf", "accessUrl": f"https://ris.example/files/{n}.pdf",
                         "modified": "2026-11-20T18:00:00+01:00"},
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(url)
        if self.fail_429:
            self.fail_429 -= 1
            return httpx.Response(429, headers={"Retry-After": "1"})
        path = urlsplit(url).path
        q = parse_qs(urlsplit(url).query)
        page = int(q.get("page", ["1"])[0])
        j = lambda data: httpx.Response(200, json=data, headers={"content-type": "application/json"})
        if path.endswith("/system"):
            return j({"id": f"{BASE}/system", "type": T + "System", "body": f"{BASE}/body",
                      "oparlVersion": T})
        if path.endswith("/body"):
            return j({"data": [{"id": f"{BASE}/body/1", "type": T + "Body", "name": "Testgemeinde",
                                "paper": f"{BASE}/body/1/paper", "person": f"{BASE}/body/1/person",
                                "legislativeTermList": f"{BASE}/body/1/legislativeterm",
                                "locationList": f"{BASE}/body/1/location"}],
                      "links": {}})
        if path.endswith("/body/1/paper"):
            if page == 1:
                return j({"data": [self.paper(1)], "links": {"next": with_query(url, page="2")}})
            return j({"data": [self.paper(2)] if self.include_paper_2 else [], "links": {}})
        if path.endswith("/body/1/location"):
            if "modified_since" in q:
                return httpx.Response(400, text="Bad Request")
            return j({"data": [{"id": f"{BASE}/location/1", "type": T + "Location", "description": "Rathaus"}],
                      "links": {}})
        if path.endswith("/body/1/legislativeterm"):
            return j([])  # SD.NET RIM liefert leere Listen als nacktes Array
        if path.endswith("/body/1/person"):
            if "modified_since" in q and self.person_404_when_unchanged:
                return httpx.Response(404, json={"error": "Die angeforderte Ressource wurde nicht gefunden.",
                                                 "code": 802}, headers={"content-type": "application/json"})
            return j({"data": [{"id": f"{BASE}/person/1", "type": T + "Person", "name": "Erika Muster"}],
                      "links": {}})
        if path.endswith("/files/1.pdf"):
            return httpx.Response(200, content=_pdf_bytes("Beschluss zum Radweg an der Hauptstrasse"),
                                  headers={"content-type": "application/pdf"})
        if path.endswith("/files/2.pdf"):
            return httpx.Response(200, content=_pdf_bytes(None), headers={"content-type": "application/pdf"})
        return httpx.Response(404)


def make_client(fake: FakeOParl) -> ThrottledClient:
    return ThrottledClient("test", min_interval=0, timeout=5, max_retries=3,
                           transport=httpx.MockTransport(fake.handler), sleep=lambda s: None)


# --- reine Hilfsfunktionen ------------------------------------------------------

def test_short_type_and_embedded():
    fake = FakeOParl()
    p = fake.paper(1)
    assert short_type(p["type"]) == "Paper"
    assert short_type("https://example.org/x") is None
    assert [e["id"] for e in embedded_objects(p)] == [f"{BASE}/file/1"]


def test_hash_is_order_independent():
    assert object_hash({"a": 1, "b": 2}) == object_hash({"b": 2, "a": 1})


def test_with_query_keeps_existing_params():
    url = with_query("https://x/list?page=2", modified_since="2026-01-01T00:00:00+01:00")
    q = parse_qs(urlsplit(url).query)
    assert q["page"] == ["2"] and q["modified_since"] == ["2026-01-01T00:00:00+01:00"]


def test_page_items_tolerates_bare_arrays():
    assert page_items([]) == ([], None)
    assert page_items({"data": [], "links": {"next": "https://x/2"}}) == ([], "https://x/2")
    obj = {"id": "https://x/1", "type": T + "Paper"}
    assert page_items(obj) == ([obj], None)


def test_client_retries_on_429():
    fake = FakeOParl()
    fake.fail_429 = 2
    client = make_client(fake)
    assert client.get_json(f"{BASE}/system")["type"].endswith("System")
    assert client.delayed and client.requests == 3


def test_client_rejects_html():
    client = ThrottledClient("t", 0, 5, 0, transport=httpx.MockTransport(
        lambda r: httpx.Response(200, text="<html>WAF</html>", headers={"content-type": "text/html"})),
        sleep=lambda s: None)
    with pytest.raises(FetchError):
        client.get_json("https://x/system")


def test_throttle_waits_between_requests():
    waits: list[float] = []
    now = [0.0]
    client = ThrottledClient("t", 2.5, 5, 0, transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={}, headers={"content-type": "application/json"})),
        sleep=lambda s: (waits.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0])
    now[0] = 100.0
    client.get_json("https://x/a")
    client.get_json("https://x/b")
    assert waits and abs(waits[-1] - 2.5) < 1e-6


# --- Integration mit PostgreSQL -------------------------------------------------

@pytest.fixture()
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL nicht gesetzt")
    c = db.connect(url)
    c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    c.execute(SCHEMA.read_text())
    yield c
    c.close()


def test_full_then_incremental_sync(conn, tmp_path):
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    client = make_client(fake)

    run1 = db.start_run(conn, sid, "objects", None)
    stats, problems = sync_objects(conn, client, source, run1, None)
    assert problems == []
    counts = {r["type"]: r["active"] for r in conn.execute("SELECT * FROM v_counts").fetchall()}
    assert counts == {"System": 1, "Body": 1, "Paper": 2, "Person": 1, "File": 2, "Location": 1}
    # eingebettete Datei ist als embedded markiert
    assert conn.execute("SELECT embedded FROM oparl_object WHERE id = %s", (f"{BASE}/file/1",)).fetchone()["embedded"]

    # Dateien: Text auslesen, leere Seite als OCR-Kandidat
    fstats = sync_files(conn, client, source, run1, max_bytes=10 << 20, tmp_dir=str(tmp_path))
    rows = {r["file_id"]: r for r in conn.execute("SELECT * FROM file_text").fetchall()}
    assert rows[f"{BASE}/file/1"]["status"] == "ok"
    assert "Radweg" in rows[f"{BASE}/file/1"]["pages"][0]
    assert rows[f"{BASE}/file/2"]["status"] == "needs_ocr"
    assert list(tmp_path.iterdir()) == []  # PDFs wurden gelöscht
    assert fstats.total["file_ok"] == 2

    # Zweiter Lauf: unverändert, nichts Neues; Dateien werden nicht erneut geladen
    calls_before = len(fake.calls)
    run2 = db.start_run(conn, sid, "objects", None)
    stats2, _ = sync_objects(conn, client, source, run2, dt.datetime(2026, 11, 19, tzinfo=dt.timezone.utc))
    assert stats2.total["created"] == 0 and stats2.total["updated"] == 0
    assert any("modified_since" in c for c in fake.calls[calls_before:])
    sync_files(conn, client, source, run2, max_bytes=10 << 20, tmp_dir=str(tmp_path))
    assert not any(c.endswith(".pdf") for c in fake.calls[calls_before:])

    # Änderung an Paper 1 wird erkannt
    fake.paper_name = "Antrag Radweg (geändert)"
    run3 = db.start_run(conn, sid, "objects", None)
    stats3, _ = sync_objects(conn, client, source, run3, None)
    assert stats3.by_type["Paper"]["updated"] == 1

    # Vollabgleich: Paper 2 verschwindet aus der Liste -> als gelöscht markiert
    fake.include_paper_2 = False
    run4 = db.start_run(conn, sid, "objects", None)
    stats4, _ = sync_objects(conn, client, source, run4, None)
    assert stats4.by_type["Paper"]["deleted"] == 1
    assert conn.execute("SELECT count(*) AS n FROM v_paper").fetchone()["n"] == 1


def test_resume_from_cursor(conn):
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    run = db.start_run(conn, sid, "objects", None)
    # Simuliert Abbruch nach Seite 1: Cursor zeigt auf Seite 2
    db.set_cursor(conn, sid, f"{BASE}/body/1/paper", f"{BASE}/body/1/paper?page=2", None, run)
    sync_objects(conn, make_client(fake), source, run, None)
    paper_calls = [c for c in fake.calls if "/paper" in c]
    assert paper_calls == [f"{BASE}/body/1/paper?page=2"]
    assert db.get_cursor(conn, sid, f"{BASE}/body/1/paper")["next_url"] is None


# --- Phase 3: Umwandlung (Docling durch Fake ersetzt) ---------------------------

class FakeConverter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []

    def convert(self, path, force_ocr, page_count):
        from ratsync.convert import Converted
        self.calls.append((path, force_ocr))
        if force_ocr:
            return Converted(pages=["# Gescannt\n\nDer Rat beschließt den Haushalt 2026."], ocr="full")
        return Converted(pages=["# Beschluss\n\n| A | B |\n|---|---|\n| 1 | 2 |"], ocr="auto")


def test_guess_extension():
    from ratsync.convert import guess_extension
    assert guess_extension("application/pdf", "x") == ".pdf"
    assert guess_extension(None, "Anlage.DOCX") == ".docx"


def test_convert_files(conn, tmp_path):
    from ratsync.convert import convert_files
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    client = make_client(fake)
    run = db.start_run(conn, sid, "objects", None)
    sync_objects(conn, client, source, run, None)
    sync_files(conn, client, source, run, max_bytes=10 << 20, tmp_dir=str(tmp_path))
    db.finish_run(conn, run, "success", {})

    conv = FakeConverter()
    counts = convert_files(conn, client, conv, tmp_dir=str(tmp_path), max_bytes=10 << 20)
    assert counts == {"ok": 2, "empty": 0, "low_quality": 0, "unavailable": 0, "error": 0}
    # Scan (needs_ocr) zuerst und mit voller OCR
    assert conv.calls[0][1] is True and conv.calls[1][1] is False
    rows = {r["file_id"]: r for r in conn.execute("SELECT * FROM file_markdown").fetchall()}
    assert "| A | B |" in rows[f"{BASE}/file/1"]["pages"][0]
    assert rows[f"{BASE}/file/2"]["ocr"] == "full"
    assert list(tmp_path.iterdir()) == []
    # Zweiter Durchlauf: nichts mehr zu tun
    assert convert_files(conn, client, conv, tmp_dir=str(tmp_path), max_bytes=10 << 20) == \
        {"ok": 0, "empty": 0, "low_quality": 0, "unavailable": 0, "error": 0}
    st = db.status_summary(conn)
    assert {r["status"]: r["n"] for r in st["markdown"]} == {"ok": 2}


def test_convert_pauses_while_sync_runs(conn, tmp_path):
    from ratsync.convert import convert_files
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    db.start_run(conn, sid, "objects", None)  # läuft noch
    pauses = []

    def pause():
        pauses.append(1)
        conn.execute("UPDATE sync_run SET status = 'success'")

    convert_files(conn, make_client(FakeOParl()), FakeConverter(), tmp_dir=str(tmp_path),
                  max_bytes=1 << 20, pause=pause)
    assert pauses == [1]


def test_convert_stops_after_error_streak(conn, tmp_path, monkeypatch):
    from ratsync import convert
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    client = make_client(fake)
    run = db.start_run(conn, sid, "objects", None)
    sync_objects(conn, client, source, run, None)
    sync_files(conn, client, source, run, max_bytes=10 << 20, tmp_dir=str(tmp_path))
    db.finish_run(conn, run, "success", {})

    class Broken:
        def convert(self, *a, **k):
            raise PermissionError("kaputt")

    monkeypatch.setattr(convert, "MAX_CONSECUTIVE_ERRORS", 2)
    with pytest.raises(RuntimeError):
        convert.convert_files(conn, client, Broken(), tmp_dir=str(tmp_path), max_bytes=10 << 20)


WORDS = {"zu", "erkennen", "mit", "etwas", "diese", "der", "rat", "ausschuss", "empfiehlt", "die",
         "annahme", "wirtschaftsplan", "nah", "wärme", "versorgung", "beschlussvorlage", "nach",
         "gemeinde", "umsatzerlöse", "beschließt", "den", "haushalt"}


def test_text_quality_flags_ocr_garbage():
    from ratsync.convert import Converted, text_quality
    garbage = ["Zu erkeunev M;t etwas Q Zuu cliese+ <!-- image -->", "| 5 | % | 8 | ;; | ~ 3 |"]
    mirrored = ["## UN 09 ELL § yoru yexyoNBowsBunieyeg Jap SessN|YOSAEUIERSD 'uobeNeG 013 Sap uon op"]
    good = ["## Wirtschaftsplan 2025\n\n| Umsatzerlöse | 1.234.567 | 12,5 % |\n\n"
            "Der Ausschuss empfiehlt die Annahme. Nahwärmeversorgung der Gemeinde."]
    assert text_quality(garbage, WORDS) < 0.5 < text_quality(good, WORDS)
    assert text_quality(mirrored, WORDS) < 0.3
    assert text_quality(["Nahwärmeversorgung"], WORDS) == 1.0  # Zusammensetzung
    assert Converted(pages=garbage, ocr="auto").status == "ok"   # nur OCR-Ergebnisse werden bewertet
    assert Converted(pages=["<!-- image -->"], ocr="full").status == "empty"


def test_detect_rotation_parses_osd(monkeypatch):
    import subprocess
    from ratsync import convert

    class R:
        stdout = b"Page number: 0\nOrientation in degrees: 180\nRotate: 180\nOrientation confidence: 7.2\n"

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())
    assert convert.detect_rotation(b"png") == 180
    R.stdout = b"Rotate: 90\nOrientation confidence: 0.4\n"
    assert convert.detect_rotation(b"png") == 0  # zu unsicher


def test_fix_orientation_rotates_pages(tmp_path, monkeypatch):
    from ratsync import convert
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf_bytes("x"))
    monkeypatch.setattr(convert, "detect_rotation", lambda png: 180)
    assert convert.fix_orientation(str(path)) == [180]
    with pymupdf.open(str(path)) as doc:
        assert doc[0].rotation == 180


def test_scan_fallback_tries_all_orientations(tmp_path, monkeypatch):
    from ratsync import convert
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf_bytes("x"))
    monkeypatch.setattr(convert, "detect_rotation", lambda png: 180)  # OSD irrt sich
    seen = []

    class Fake(convert.DoclingConverter):
        def __init__(self):
            pass

        def _convert(self, p, force_ocr, page_count):
            with pymupdf.open(p) as doc:
                rot = doc[0].rotation
            seen.append(rot)
            # nur die um 90° gedrehte Fassung ist lesbar, die OSD-Fassung leer
            text = {180: "", 90: "Der Rat beschließt den Haushalt"}.get(rot, "M;t Q ~ 3")
            return convert.Converted(pages=[text], ocr="full")

    res = Fake().convert(str(path), True, 1)
    assert res.pages == ["Der Rat beschließt den Haushalt"]
    assert seen[0] == 180 and 90 in seen
    assert not (tmp_path / "scan.pdf.orig").exists()


def test_modified_since_404_means_no_changes(conn):
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    client = make_client(fake)
    sync_objects(conn, client, source, db.start_run(conn, sid, "objects", None), None)
    fake.person_404_when_unchanged = True
    run = db.start_run(conn, sid, "objects", None)
    stats, problems = sync_objects(conn, client, source, run, dt.datetime(2026, 11, 28, tzinfo=dt.timezone.utc))
    assert problems == []  # 404 (person) und 400 (location) bei modified_since sind kein Fehler
    assert conn.execute("SELECT count(*) AS n FROM v_person").fetchone()["n"] == 1


def test_unavailable_file_does_not_count_as_error(conn, tmp_path):
    from ratsync.convert import convert_files
    fake = FakeOParl()
    sid = db.ensure_source(conn, "Test", f"{BASE}/system")
    source = {"id": sid, "url": f"{BASE}/system", "name": "Test"}
    client = make_client(fake)
    run = db.start_run(conn, sid, "objects", None)
    sync_objects(conn, client, source, run, None)
    sync_files(conn, client, source, run, max_bytes=10 << 20, tmp_dir=str(tmp_path))
    db.finish_run(conn, run, "success", {})
    orig = fake.handler

    def empty_html(request):
        if str(request.url).endswith(".pdf"):
            return httpx.Response(200, content=b"", headers={"content-type": "text/html"})
        return orig(request)

    client2 = ThrottledClient("test", min_interval=0, timeout=5, max_retries=0,
                              transport=httpx.MockTransport(empty_html), sleep=lambda s: None)
    counts = convert_files(conn, client2, FakeConverter(), tmp_dir=str(tmp_path), max_bytes=10 << 20)
    assert counts["unavailable"] == 2 and counts["error"] == 0
