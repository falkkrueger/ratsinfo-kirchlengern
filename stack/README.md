# Ratsinfo-RAG – Stack

Phase 1: PostgreSQL (mit pgvector für später) und der OParl-Sync `ratsync`.

## Was der Sync macht

- Ruft alle Entitäten einer OParl-1.1-Schnittstelle ab (System, Body, Gremien, Personen,
  Mitgliedschaften, Sitzungen, TOPs, Vorlagen, Beratungen, Dateien, Orte, Wahlperioden) und
  speichert sie unverändert als JSONB in `oparl_object`, je Quelle (`source`).
- Auch nur eingebettete Objekte (z. B. Anlagen einer Vorlage) werden erfasst.
- Seriell und gedrosselt (Standard 2,5 s zwischen Anfragen), bei HTTP 429/5xx exponentielles Warten.
- Fortsetzungspunkt je Liste (`sync_cursor`): ein abgebrochener Lauf macht genau dort weiter.
- Täglich (`DAILY_AT`, Standard 02:00) nur Änderungen über `modified_since`
  (letzter erfolgreicher Lauf minus 24 h), sonntags Vollabgleich inkl. gelöschter Objekte.
- Dateien: PDF laden, Text je Seite in `file_text` speichern, PDF sofort löschen.
  Seiten ohne Textebene werden als OCR-Kandidaten markiert (`needs_ocr`, Phase 3).
- Jeder Lauf steht in `sync_run`, Fehler in `sync_error`.

## Betrieb

```bash
cp .env.example .env            # POSTGRES_PASSWORD setzen: openssl rand -hex 24
docker compose up -d --build    # startet DB und Sync; ohne bisherigen Lauf beginnt sofort der Erstabzug
docker compose logs -f sync
docker compose run --rm sync status
docker compose run --rm sync add-source "Kreis Herford" https://…/oparl/v1.1/system
```

Datenbank-Backup:

```bash
docker compose exec -T db pg_dump -U ratsinfo -Fc ratsinfo > ratsinfo-$(date +%F).dump
```

Umzug auf einen anderen Host: Dump erstellen, Repository und `.env` kopieren,
`docker compose up -d db`, `pg_restore` einspielen, dann `docker compose up -d`.

## Tests

```bash
cd sync && pip install -e '.[test]'
TEST_DATABASE_URL=postgresql://… pytest -q   # braucht eine leere Test-Datenbank
```

## Phase 3: Docling (Markdown und OCR)

Der Dienst `docling` lädt jede bereits ausgelesene Datei erneut, wandelt sie mit
Docling in Markdown um (Tabellen im genauen Modus, OCR Deutsch/Englisch; Scans mit
voller Seiten-OCR) und speichert das Markdown je Seite in `file_markdown`. Die Datei
wird danach gelöscht. Scans und Nicht-PDFs kommen zuerst dran.

- Läuft nur auf der CPU (`DOCLING_CPUS`, Standard 4 Kerne; `DOCLING_MEM_LIMIT`, Standard 4 GB).
- Pausiert, solange ein Sync-Lauf aktiv ist, damit nie zwei Prozesse das Ratsinfo abfragen.
- Stand: `docker compose run --rm sync status` (Abschnitt `markdown`).
- Probelauf: `docker compose run --rm docling convert --once --limit 3`.

## Phase 4: Abschnitte, Einbettungen, hybride Suche

Der Dienst `embed` zerlegt jedes Docling-Markdown je Seite in Abschnitte von etwa 1000 Zeichen
(Tabelle `chunk`, Fortschritt in `chunk_state`). Jeder Abschnitt wird zusammen mit dem Kontext
seines Vorgangs (Vorlage/Sitzung/TOP, Aktenzeichen, Datum, Dateiname) über OpenRouter eingebettet
(`EMBED_MODEL`, Standard `baai/bge-m3`, 1024 Dimensionen). Neue oder neu umgewandelte Dateien werden
automatisch nachgezogen; gelöschte verschwinden aus dem Index.

Suche: Vektor (Cosinus, HNSW) plus deutscher Volltext, zusammengeführt per Reciprocal Rank Fusion.
Jeder Treffer trägt den Link ins Ratsinfo (`ctx.web`) und den Link aufs Dokument mit Seite.

    docker compose up -d --build embed
    docker compose exec embed ratsync search "Was wurde 2024 zum Radweg beschlossen?"
    docker compose exec db psql -U ratsinfo -c "SELECT * FROM v_embed_status"

Modellwechsel: `EMBED_MODEL`/`EMBED_DIM` ändern, `TRUNCATE chunk_state CASCADE`, Dienst neu bauen.
