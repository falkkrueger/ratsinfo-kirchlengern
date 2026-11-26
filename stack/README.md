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
