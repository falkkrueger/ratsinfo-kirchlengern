"""Tests für Phase 4: Abschnitte, Embedding-Client, hybride Suche.

Die DB-Tests brauchen TEST_DATABASE_URL mit installierter pgvector-Erweiterung.
"""
from __future__ import annotations

import json
import os
import pathlib

import httpx
import pytest

from ratsync import db
from ratsync.embed import (EmbeddingClient, chunk_pending_files, embed_pending, embedding_input,
                           make_chunks, search, split_page)

SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "db" / "init" / "001_schema.sql"
DIM = 8
VOCAB = ["radweg", "haushalt", "schule", "kita", "feuerwehr", "bebauungsplan", "beschluss", "2024"]


def fake_vector(text: str) -> list[float]:
    t = text.lower()
    v = [float(t.count(w)) for w in VOCAB]
    return v if any(v) else [0.01] * DIM


class FakeEmbeddings:
    def __init__(self, fail_first: int = 0):
        self.calls = 0
        self.fail_first = fail_first
        self.inputs: list[list[str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        if self.calls <= self.fail_first:
            return httpx.Response(429, json={"error": "rate limit"})
        body = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer test-key"
        self.inputs.append(body["input"])
        data = [{"index": i, "embedding": fake_vector(t)} for i, t in enumerate(body["input"])]
        return httpx.Response(200, json={"data": list(reversed(data)),
                                         "usage": {"prompt_tokens": 7 * len(data)}})


def make_client(fake: FakeEmbeddings) -> EmbeddingClient:
    return EmbeddingClient("test-key", "test/model", base_url="https://api.example/v1",
                           transport=httpx.MockTransport(fake), sleep=lambda s: None)


# --- ohne Datenbank ---------------------------------------------------------------

def test_split_page_headings_and_size():
    md = "# Beschluss\n\nDer Rat beschließt den Radweg.\n\n## Begründung\n\n" + ("Text " * 400)
    parts = split_page(md, size=500, overlap=50)
    assert parts[0] == ("Beschluss", "Der Rat beschließt den Radweg.")
    assert all(h == "Begründung" for h, _ in parts[1:])
    assert all(len(t) <= 500 for _, t in parts)
    assert len(parts) >= 4


def test_split_long_table_has_overlap():
    table = "\n".join(f"| Zeile {i} | Wert {i} |" for i in range(200))
    parts = split_page(table, size=400, overlap=60)
    assert len(parts) > 5
    assert all(len(t) <= 400 for _, t in parts)
    # Überlappung: Ende eines Abschnitts taucht am Anfang des nächsten auf
    assert parts[0][1][-20:].strip().split("\n")[-1] in parts[1][1]


def test_make_chunks_skips_tiny_and_image_markers():
    chunks = make_chunks(["<!-- image -->\n\nok", "# Titel\n\nEin ausreichend langer Absatz hier."])
    assert [(c.page, c.heading) for c in chunks] == [(2, "Titel")]


def test_embedding_input_has_context():
    ctx = {"kind": "Beschlussvorlage", "parent_title": "Radweg Lübbecker Straße",
           "reference": "VL/2024/017", "date": "2024-03-12", "file_name": "Vorlage.pdf"}
    s = embedding_input(ctx, "Beschluss", "Der Rat beschließt.")
    assert s.splitlines()[0] == "Beschlussvorlage · Radweg Lübbecker Straße · VL/2024/017 · 2024-03-12"
    assert "Dokument: Vorlage.pdf" in s and "Abschnitt: Beschluss" in s
    assert s.endswith("Der Rat beschließt.")


def test_client_retries_and_orders():
    fake = FakeEmbeddings(fail_first=2)
    client = make_client(fake)
    vecs = client.embed(["radweg", "schule schule"])
    assert vecs[0][0] == 1.0 and vecs[1][2] == 2.0
    assert fake.calls == 3 and client.tokens == 14


def test_client_raises_on_client_error():
    client = EmbeddingClient("k", "m", base_url="https://api.example/v1", sleep=lambda s: None,
                             transport=httpx.MockTransport(lambda r: httpx.Response(400, text="bad model")))
    with pytest.raises(RuntimeError, match="400"):
        client.embed(["x"])


# --- mit Datenbank (pgvector) ----------------------------------------------------

@pytest.fixture()
def conn():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL nicht gesetzt")
    c = db.connect(url)
    if not c.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'").fetchone():
        c.close()
        pytest.skip("pgvector nicht installiert")
    c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    c.execute(SCHEMA.read_text())
    db.ensure_markdown_schema(c)
    db.ensure_chunk_schema(c, DIM)
    yield c
    c.close()


def _obj(conn, sid, obj):
    db.upsert_object(conn, sid, obj, 1, embedded=False)


def _seed(conn):
    sid = db.ensure_source(conn, "Test", "https://ris.example/system")
    B = "https://ris.example/"
    _obj(conn, sid, {"id": B + "file/1", "type": "https://schema.oparl.org/1.1/File",
                     "name": "Vorlage Radweg", "accessUrl": B + "dl/1.pdf"})
    _obj(conn, sid, {"id": B + "file/2", "type": "https://schema.oparl.org/1.1/File",
                     "name": "Protokoll", "accessUrl": B + "dl/2.pdf"})
    _obj(conn, sid, {"id": B + "paper/1", "type": "https://schema.oparl.org/1.1/Paper",
                     "name": "Radweg Lübbecker Straße", "reference": "VL/2024/017",
                     "paperType": "Beschlussvorlage", "date": "2024-03-12", "web": B + "vorlage/1",
                     "mainFile": {"id": B + "file/1", "type": "https://schema.oparl.org/1.1/File"}})
    _obj(conn, sid, {"id": B + "meeting/1", "type": "https://schema.oparl.org/1.1/Meeting",
                     "name": "Rat", "start": "2024-04-01T18:00:00+02:00", "web": B + "sitzung/1",
                     "resultsProtocol": B + "file/2"})
    for fid, pages in ((B + "file/1", ["# Beschluss\n\nDer Rat beschließt den Radweg 2024 zu bauen.",
                                       "Kosten im Haushalt: 120.000 Euro für den Radweg."]),
                       (B + "file/2", ["# TOP 1 Schule\n\nDie Schule bekommt eine neue Mensa und Kita."])):
        db.save_markdown(conn, sid, fid, status="ok", source_sha256="x", engine="docling", ocr=None,
                         pages=pages, seconds=1.0)
    return sid, B


def test_chunk_embed_search(conn):
    sid, B = _seed(conn)
    assert chunk_pending_files(conn) == 2
    assert chunk_pending_files(conn) == 0  # nichts Neues
    st = {r["file_id"]: r for r in conn.execute("SELECT * FROM chunk_state").fetchall()}
    assert st[B + "file/1"]["ctx"]["parent_title"] == "Radweg Lübbecker Straße"
    assert st[B + "file/1"]["ctx"]["web"] == B + "vorlage/1"
    assert st[B + "file/2"]["ctx"]["kind"] == "Sitzung"
    assert st[B + "file/2"]["ctx"]["date"] == "2024-04-01"

    fake = FakeEmbeddings()
    client = make_client(fake)
    assert embed_pending(conn, client, batch=2) == 3
    assert "Radweg Lübbecker Straße" in fake.inputs[0][0]
    assert conn.execute("SELECT count(*) AS n FROM chunk WHERE embedding IS NULL").fetchone()["n"] == 0

    hits = search(conn, client, "Was wurde zum Radweg beschlossen?", k=3)
    assert hits[0]["link"] == B + "vorlage/1"
    assert hits[0]["file_link"].startswith(B + "dl/1.pdf#page=")
    assert hits[0]["text_rank"] is not None and hits[0]["vec_rank"] is not None
    assert db.status_summary(conn)["embeddings"][0]["embedded"] == 3


def test_rechunk_on_new_markdown_and_delete(conn):
    sid, B = _seed(conn)
    chunk_pending_files(conn)
    embed_pending(conn, make_client(FakeEmbeddings()))
    # neue Docling-Fassung → neu zerlegen, Vektoren weg
    conn.execute("UPDATE file_markdown SET converted_at = now() + interval '1 hour', "
                 "pages = ARRAY['Feuerwehr bekommt ein neues Fahrzeug, Beschluss einstimmig.'] "
                 "WHERE file_id = %s", (B + "file/1",))
    assert chunk_pending_files(conn) == 1
    rows = conn.execute("SELECT text, embedding FROM chunk WHERE file_id = %s", (B + "file/1",)).fetchall()
    assert len(rows) == 1 and rows[0]["embedding"] is None
    # Datei gelöscht → Abschnitte weg
    conn.execute("UPDATE oparl_object SET deleted = true WHERE id = %s", (B + "file/2",))
    assert chunk_pending_files(conn) == 1
    assert conn.execute("SELECT count(*) AS n FROM chunk WHERE file_id = %s",
                        (B + "file/2",)).fetchone()["n"] == 0


def test_dimension_mismatch(conn):
    with pytest.raises(RuntimeError, match="EMBED_DIM"):
        db.ensure_chunk_schema(conn, DIM + 1)


def test_cleared_file_is_not_selected_again(conn):
    sid, B = _seed(conn)
    chunk_pending_files(conn)
    conn.execute("UPDATE oparl_object SET deleted = true WHERE id = %s", (B + "file/2",))
    assert chunk_pending_files(conn) == 1
    assert chunk_pending_files(conn) == 0
    conn.execute("UPDATE oparl_object SET deleted = false WHERE id = %s", (B + "file/2",))
    assert chunk_pending_files(conn) == 1
