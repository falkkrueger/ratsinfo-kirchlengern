"""Phase 4: Abschnitte bilden, per OpenRouter einbetten, hybrid suchen.

Jede Datei wird je Seite in Abschnitte von etwa 1000 Zeichen zerlegt (an Markdown-
Überschriften und Absätzen, 150 Zeichen Überlappung). Vor dem Einbetten bekommt jeder
Abschnitt den Kontext seines Vorgangs (Vorlage/Sitzung, Datum, Aktenzeichen), damit die
Suche auch Fragen wie „Was wurde 2024 zum Radweg beschlossen?“ trifft. Die Quelle
(Link ins Ratsinfo, Seite) bleibt an jedem Abschnitt hängen.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Chunk:
    page: int
    chunk_no: int
    heading: str | None
    text: str


def split_page(markdown: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[tuple[str | None, str]]:
    """Zerlegt eine Seite in (Überschrift, Text)-Abschnitte."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    for line in markdown.splitlines():
        m = _HEADING.match(line.strip())
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    out: list[tuple[str | None, str]] = []
    for heading, lines in sections:
        body = "\n".join(lines).replace("<!-- image -->", "").strip()
        if not body and not heading:
            continue
        paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()] or [heading or ""]
        buf = ""
        for para in paras:
            while len(para) > size:  # überlange Absätze (große Tabellen) hart teilen
                cut = para.rfind("\n", 0, size)
                cut = cut if cut > size // 2 else size
                if buf:
                    out.append((heading, buf))
                    buf = ""
                out.append((heading, para[:cut].strip()))
                para = para[max(0, cut - overlap):].strip()
            if buf and len(buf) + len(para) + 2 > size:
                out.append((heading, buf))
                buf = buf[-overlap:].lstrip() + "\n\n" + para if overlap else para
            else:
                buf = f"{buf}\n\n{para}" if buf else para
        if buf.strip():
            out.append((heading, buf))
    return out


def make_chunks(pages: list[str]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for page_no, md in enumerate(pages, start=1):
        for i, (heading, text) in enumerate(split_page(md or "")):
            if len(text.strip()) >= 20:
                chunks.append(Chunk(page_no, i, heading, text.strip()))
    return chunks


def embedding_input(ctx: dict, chunk_heading: str | None, text: str) -> str:
    """Text, der eingebettet wird: Kontext des Vorgangs + Abschnitt."""
    head = [ctx.get("kind") or "", ctx.get("parent_title") or "", ctx.get("reference") or "",
            str(ctx.get("date") or ctx.get("file_date") or "")]
    lines = [" · ".join(h for h in head if h)]
    if ctx.get("file_name"):
        lines.append(f"Dokument: {ctx['file_name']}")
    if chunk_heading:
        lines.append(f"Abschnitt: {chunk_heading}")
    return "\n".join(line for line in lines if line) + "\n\n" + text


class EmbeddingClient:
    """OpenAI-kompatible Embeddings-API (OpenRouter)."""

    def __init__(self, api_key: str, model: str, base_url: str = "https://openrouter.ai/api/v1",
                 dimensions: int | None = None, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep, max_retries: int = 6):
        self.model = model
        self.dimensions = dimensions
        self._sleep = sleep
        self.max_retries = max_retries
        self.tokens = 0
        self.client = httpx.Client(base_url=base_url, timeout=120, transport=transport, headers={
            "Authorization": f"Bearer {api_key}",
            "HTTP-Referer": "https://github.com/falkkrueger/ratsinfo-kirchlengern",
            "X-Title": "Ratsinfo Kirchlengern",
        })

    def embed(self, texts: list[str]) -> list[list[float]]:
        body: dict = {"model": self.model, "input": texts}
        if self.dimensions:
            body["dimensions"] = self.dimensions
        wait = 10.0
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.client.post("/embeddings", json=body)
            except httpx.HTTPError as exc:
                if attempt == self.max_retries:
                    raise RuntimeError(f"Embedding-API nicht erreichbar: {exc}") from exc
                self._sleep(wait)
                wait = min(wait * 2, 600)
                continue
            if resp.status_code in (408, 429, 500, 502, 503, 504) and attempt < self.max_retries:
                log.warning("Embedding-API HTTP %s, warte %.0f s", resp.status_code, wait)
                self._sleep(wait)
                wait = min(wait * 2, 600)
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"Embedding-API HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            if "data" not in data:
                raise RuntimeError(f"Embedding-API ohne Daten: {str(data)[:300]}")
            self.tokens += (data.get("usage") or {}).get("prompt_tokens", 0) or 0
            items = sorted(data["data"], key=lambda d: d.get("index", 0))
            return [d["embedding"] for d in items]
        raise RuntimeError("Embedding-API: zu viele Wiederholungen")  # pragma: no cover

    def close(self) -> None:
        self.client.close()


def chunk_pending_files(conn, limit: int = 200) -> int:
    """Erzeugt Abschnitte für neue oder neu umgewandelte Dateien. Rückgabe: Anzahl Dateien."""
    from . import db

    rows = db.files_to_chunk(conn, limit)
    for row in rows:
        chunks = make_chunks(row["pages"] or [])
        ctx = {k: v for k, v in db.file_context(conn, row["source_id"], row["file_id"]).items()
               if v is not None}
        ctx.update({"file_name": row["file_name"], "file_url": row["access_url"],
                    "file_date": row["file_date"]})
        with conn.transaction():
            # entfernte/unbrauchbare Fassung: Zeitstempel -infinity, damit eine spätere
            # gültige Fassung wieder zerlegt wird
            version = row["converted_at"] if row["pages"] is not None else "-infinity"
            db.replace_chunks(conn, row["source_id"], row["file_id"], version, chunks, ctx)
    return len(rows)


def embed_pending(conn, client: EmbeddingClient, batch: int = 64, limit: int | None = None,
                  deadline: float | None = None) -> int:
    """Bettet Abschnitte ohne Vektor ein. Rückgabe: Anzahl eingebetteter Abschnitte."""
    from . import db

    done = 0
    while limit is None or done < limit:
        if deadline and time.monotonic() > deadline:
            break
        rows = db.chunks_to_embed(conn, batch)
        if not rows:
            break
        vectors = client.embed([embedding_input(r["ctx"] or {}, r["heading"], r["text"]) for r in rows])
        if len(vectors) != len(rows):
            raise RuntimeError(f"Embedding-API lieferte {len(vectors)} statt {len(rows)} Vektoren")
        with conn.transaction():
            for r, v in zip(rows, vectors):
                db.set_embedding(conn, r["id"], v, client.model)
        done += len(rows)
    return done


def search(conn, client: EmbeddingClient, question: str, k: int = 8, candidates: int = 40) -> list[dict]:
    """Hybride Suche: Vektor (Cosinus) + Volltext (deutsch), zusammengeführt per RRF."""
    from . import db

    vec = client.embed([question])[0]
    hits = db.hybrid_search(conn, vec, question, k=k, candidates=candidates)
    for h in hits:
        ctx = h.get("ctx") or {}
        h["link"] = ctx.get("web") or h.get("file_url")
        h["file_link"] = f"{h['file_url']}#page={h['page']}" if h.get("file_url") else None
    return hits
