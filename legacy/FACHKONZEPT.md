# Fachkonzept: Ratsinfo-Kirchlengern Enhanced Sync System

## 1. Ausgangslage

### 1.1 Bestehende Situation

**🎉 WICHTIGE KORREKTUR: Kirchlengern bietet ECHTE OParl 1.1 API!**

- **System:** SD.NET RIM 4 (STERNBERG Software GmbH) - **MIT OParl 1.1 Support**
- **API-Endpoint:** `https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1/`
- **Format:** JSON-LD (OParl 1.1 Standard)
- **Aktueller Sync:** OParl-Client via `ratsinfo_oparl_daily.py` (nur Niederschriften)
- **Daten:** Nur Niederschriften (PDFs) - nicht alle Objekttypen genutzt
- **Speicherung:** Lokal + Google Drive
- **Frequenz:** Täglich 06:00 Uhr (Cronjob)
- **Infrastruktur:** OpenClaw-Workspace (wird abgelöst)

### 1.2 Probleme & Limitierungen
- Nur ein Dokumenttyp (Niederschriften)
- Keine Volltextsuche durch alle Dokumente
- Keine automatische Themen-Extraktion
- Keine Personen-Verfolgung
- Manuelle Auswertung für Fraktionsarbeit
- Abhängigkeit von Google Drive

---

## 2. Ziele

### 2.1 Primärziele
1. **Automatisierte Erfassung ALLER Dokumentarten** aus dem Ratsinformationssystem
2. **Volltextsuche** über alle Inhalte (inkl. PDFs)
3. **Automatische Monatsberichte** für SPD-Fraktionen
4. **Personenverfolgung:** Wer macht was im Rat?

### 2.2 Sekundärziele
- Unabhängigkeit von Google Drive
- Integration mit Paperless-ngx (DMS)
- Alarmfunktion bei relevanten Themen
- Archivierung über 10+ Jahre

---

## 3. Anforderungen

### 3.1 Funktionale Anforderungen

| ID | Anforderung | Priorität |
|----|-------------|-----------|
| F1 | Synchronisation aller Dokumenttypen (Niederschriften, Vorlagen, Anhänge, TOs) | MUST |
| F2 | OCR für gescannte PDFs | MUST |
| F3 | Volltextsuche über alle Dokumentinhalte | MUST |
| F4 | Semantische Suche ("ähnliche Dokumente") | SHOULD |
| F5 | Automatische Monatszusammenfassungen (KI) | MUST |
| F6 | Personen-Tracking (Aktivitäten, Netzwerke) | SHOULD |
| F7 | Schlagwort-Extraktion & Themen-Clustering | SHOULD |
| F8 | Alarm bei neuen Dokumenten zu definierten Themen | COULD |
| F9 | Telegram-Bot für Abfragen | COULD |
| F10 | Paperless-Integration | SHOULD |

### 3.2 Nicht-funktionale Anforderungen

| ID | Anforderung | Wert |
|----|-------------|------|
| NF1 | Verfügbarkeit | 99% (täglicher Sync) |
| NF2 | Wiederherstellbarkeit | PBS-Backup täglich |
| NF3 | Performance | Sync < 30 Minuten |
| NF4 | Datenschutz | DS-GVO konform (öffentliche Daten) |
| NF5 | Isolation | Eigener LXC (Container) |

---

## 4. Datenmodell

### 4.1 Entitäten

**Body (Körperschaft)**
- ID, Name, Kurzname, Website

**Meeting (Sitzung)**
- ID, Name, Gremium, Start/Ende, Ort
- Zugehörige TO, Niederschrift, Anhänge

**Paper (Vorlage)**
- ID, Titel, Art (Antrag/Anfrage/DS), Status
- Urheber (Person/Fraktion), Beantwortung
- Zugehörige Dateien

**Person**
- ID, Name, Vorname, Titel
- Fraktion, Gremien-Mitgliedschaften
- Ämter (Vorsitz, etc.)

**File (Datei)**
- ID, Filename, URL, Größe, MIME-Type
- OCR-Text, Embeddings, Checksum
- Zugehörigkeit (Meeting/Paper)

### 4.2 Beziehungen
- Meeting **hat** File (Niederschriften, TO)
- Meeting **hat** Paper (beschließt)
- Paper **hat** File (Anträge, Anlagen)
- Person **stellt** Paper
- Person **gehört an** Gremium/Fraktion

---

## 5. Architektur

### 5.1 Komponentendiagramm

```
┌─────────────────────────────────────────────────────────────┐
│                       Proxmox (proxleno)                     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  CT: ctRatsinfoSync (VMID: 125)                      │   │
│  │  ┌───────────────────────────────────────────────┐ │   │
│  │  │  App Layer (Python)                            │ │   │
│  │  │  ├─ scraper.py (HTML-Scraping)                 │ │   │
│  │  │  ├─ processor.py (OCR, NLP)                  │ │   │
│  │  │  ├─ embeddings.py (Vektorgenerierung)          │ │   │
│  │  │  └─ reporter.py (Monatsberichte)               │ │   │
│  │  └───────────────────────────────────────────────┘ │   │
│  │  │  DB Layer                                      │ │   │
│  │  │  ├─ SQLite (Metadaten)                        │ │   │
│  │  │  └─ ChromaDB (Vektoren)                       │ │   │
│  │  └───────────────────────────────────────────────┘ │   │
│  │  │  File Layer                                   │ │   │
│  │  │  └─ /data/ratsinfo/{YYYY}/{type}/            │ │   │
│  │  └───────────────────────────────────────────────┘ │   │
│  │  │  API Layer                                    │ │   │
│  │  │  ├─ FastAPI (REST-API)                        │ │   │
│  │  │  └─ Telegram Bot                              │ │   │
│  │  └───────────────────────────────────────────────┘ │   │
│  └─────────────────────────────────────────────────────┘   │
│  │                    │                                       │
│  │  ┌─────────────┐  │                                       │
│  │  │  PBS        │  │  Daily Backup                          │
│  │  │  Backup     │◄─┘                                       │
│  │  └─────────────┘                                          │
│  └────────────────────────────────────────────────────────────┘
│                    │                                         │
│  ┌─────────────────▼──────────────┐                        │
│  │   Externe Schnittstellen        │                        │
│  │   ├─ ratsinfomanagement.net    │                        │
│  │   ├─ Paperless-ngx (optional) │                        │
│  │   └─ Telegram                  │                        │
│  └────────────────────────────────┘                        │
└────────────────────────────────────────────────────────────┘
```

### 5.2 Technologie-Stack

| Schicht | Technologie | Begründung |
|---------|-------------|------------|
| LXC-OS | Ubuntu 24.04 LTS | Langzeitsupport, Python-Optimiert |
| Language | Python 3.12 | Bestehende Kenntnisse, viele Libraries |
| Scraping | ~~BeautifulSoup4 + requests~~ → **OParl-Client** | ~~HTML-Parsing~~ → JSON-LD API |
| OCR | Tesseract + pytesseract | Open Source, gut für Deutsch |
| PDF | pdfplumber + PyMuPDF | Native Text + Bild-Extraktion |
| NLP | Spacy (de_core_news_lg) | Named Entity Recognition |
| Embeddings | sentence-transformers | Lokales Modell, keine API-Kosten |
| Vektordb | ChromaDB | Einfach, Python-native |
| API | FastAPI | Modern, async, OpenAPI-Doku |
| Bot | python-telegram-bot | Bewährt, gut dokumentiert |
| Cron | Hermes Cronjobs | Zentrale Steuerung |

---

## 6. Schnittstellen

### 6.1 Externe Schnittstellen

**OParl 1.1 API (Kirchlengern)**
- **Basis:** `https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1/`
- **Hersteller:** STERNBERG Software GmbH (SD.NET RIM 4)
- **Version:** OParl 1.1
- **Objekttypen:** Body, Meeting, Paper, Person, Organization, File
- **Format:** JSON-LD (JSON for Linked Data)
- **Auth:** Keine Authentifizierung nötig (öffentliche Daten)
- **Pagination:** Via `?page` Parameter

**Wichtige Endpoints:**
```
/system          → System-Informationen
/body            → Körperschaft (Gemeinde)
/body/{id}/meeting     → Sitzungen (paginiert)
/body/{id}/paper       → Vorlagen (paginiert)
/body/{id}/person      → Mandatsträger
/body/{id}/organization → Gremien/Fraktionen
/meeting/{id}    → Eine Sitzung inkl. AgendaItems
/paper/{id}      → Eine Vorlage inkl. Anlagen
/file/{id}       → Datei-Metadaten + Download-URL
```

**Beispiel-Response (System):**
```json
{
  "id": "https://.../oparl/v1.1/system",
  "type": "https://schema.oparl.org/1.1/System",
  "oparlVersion": "https://schema.oparl.org/1.1/",
  "body": "https://.../oparl/v1.1/body",
  "name": "SD.NET RIM",
  "vendor": "https://www.sitzungsdienst.net/",
  "product": "https://www.sitzungsdienst.net/gremieninformationssystem/#oparl",
  "STERNBERG:RIMVersion": "26.1.2"
}
```

**Paperless-ngx (optional)**
- **Typ:** REST-API
- **Funktion:** Langfristiges PDF-Archiv
- **Auth:** Token-basiert

**Telegram Bot API**
- **Typ:** HTTP Polling
- **Funktion:** Benachrichtigungen + Abfragen

### 6.2 Interne Schnittstellen

**SQLite (Metadaten)**
- Schema: Normalisiert (3NF)
- Zugriff: SQLAlchemy ORM
- Backup: Teil von PBS

**ChromaDB (Vektoren)**
- Embeddings: 384-Dimensionen (all-MiniLM-L6-v2)
- Metadata: Verknüpfung zu SQLite-ID
- Persistence: Lokale Dateien

**File-System**
- Struktur: `/data/ratsinfo/{YYYY}/{MM}/{type}_{id}_{title}.pdf`
- Caching: Temp für Downloads

---

## 7. Sicherheit & Datenschutz

### 7.1 Datenschutz
- **Datenart:** Öffentliche Ratsunterlagen (keine personenbezogenen Daten im Sinne DSGVO)
- **Veröffentlicht:** Bereits auf ratsinfomanagement.net öffentlich
- **Speicherung:** Keine weiteren Datenschutzmaßnahmen nötig (aber: Respektvolles Scraping)

### 7.2 Technische Sicherheit
- **Isolierung:** LXC-Container (kein Zugriff auf andere Systeme)
- **Netzwerk:** VLAN 5 (isoliert)
- **Backup:** Täglich PBS, verschlüsselt
- **Updates:** Automatische Security-Updates via Unattended-Upgrades

---

## 8. Backup-Strategie

### 8.1 Backup-Plan

| Komponente | Frequenz | Methode | Ziel |
|------------|----------|---------|------|
| SQLite DB | Stündlich | File-Backup | PBS ct/125 |
| ChromaDB | Täglich | File-Backup | PBS ct/125 |
| PDF-Files | Täglich | Incremental | PBS ct/125 |
| Code | Bei Push | Git | GitHub |
| Config | Bei Änderung | Git | GitHub |

### 8.2 Vor Deployment-Backups
VOR jedem Deployment:
- Snapshot via PBS (ct/125 Snapshot)
- ODER: Full-Backup nach `/mnt/pve/Proxnap/ratsinfo-backup/`
- Git-Commit + Push

### 8.3 Wiederherstellung
- LXC neu erstellen
- Backup restoren
- pip install -r requirements.txt
- Service starten

---

## 9. Implementierungsplan

### Phase 1: Foundation (Woche 1-2)
- [ ] GitHub-Repo einrichten
- [ ] LXC erstellen (ctRatsinfoSync, proxleno)
- [ ] Backup-Strategie implementieren
- [ ] Datenbank-Schema erstellen
- [ ] Bestehenden Scraper portieren

### Phase 2: Dokumentarten (Woche 3-4)
- [ ] Meeting-Scraper (Niederschriften, TOs)
- [ ] Paper-Scraper (Vorlagen, Anträge)
- [ ] Person-Scraper (Mandatsträger)
- [ ] Gremium-Scraper (Ausschüsse)
- [ ] Migration: Alte Daten übernehmen

### Phase 3: Verarbeitung (Woche 5-6)
- [ ] PDF-Text-Extraktion
- [ ] OCR für gescannte PDFs
- [ ] Entity-Extraction (Spacy)
- [ ] Embedding-Generation (Transformers)

### Phase 4: Volltextsuche (Woche 7-8)
- [ ] ChromaDB einrichten
- [ ] Index aufbauen
- [ ] Such-API implementieren (FastAPI)
- [ ] Telegram-Integration

### Phase 5: Reporting (Woche 9-10)
- [ ] Monatsbericht-Generator (LLM)
- [ ] Personen-Tracking
- [ ] Statistiken/Dashboards
- [ ] Paperless-Integration

### Phase 6: Produktion (Woche 11-12)
- [ ] Load-Testing
- [ ] Doku vervollständigen
- [ ] Übergabe an Fraktion
- [ ] Altes System abschalten

---

## 10. Ressourcen

### 10.1 Hardware (LXC)
| Ressource | Wert |
|-----------|------|
| CPU | 2-4 Cores |
| RAM | 4 GB (OCR + Embeddings) |
| Disk | 100 GB (PDFs über 10 Jahre) |
| Net | VLAN 5, DHCP |

### 10.2 Software-Lizenzen
- **Alle Open Source:** Keine Lizenzkosten
- **Optional:** OpenAI API für Monatsberichte (~5€/Monat)

### 10.3 Personalkosten
- **Entwicklung:** ~60-80 Stunden
- **Wartung:** ~4 Stunden/Monat

---

## 11. Risiken & Mitigation

| Risiko | Wahrscheinlichkeit | Impact | Mitigation |
|--------|-------------------|--------|------------|
| OParl-API-Änderungen | Gering | Hoch | Version-Pinning, Monitoring |
| Rate-Limiting durch Server | Gering | Mittel | Respektvolle Delays (1-3s) |
| OCR-Qualität schlecht | Mittel | Mittel | Training, Hybrid-Ansatz |
| Speicherplatz voll | Gering | Hoch | Monitoring, Archivierung |
| ChromaDB Performance | Gering | Mittel | Index-Optimierung, Caching |

---

## 12. Erfolgskriterien

### 12.1 Acceptance Criteria
- [ ] Alle Dokumenttypen werden täglich synchronisiert
- [ ] Volltextsuche liefert Ergebnisse in < 2 Sekunden
- [ ] Monatsberichte werden automatisch generiert
- [ ] Personen-Tracking zeigt Aktivitäten korrekt
- [ ] Backups laufen täglich erfolgreich
- [ ] System läuft 30 Tage ohne Fehler

### 12.2 Key Performance Indicators
- **Sync-Dauer:** < 30 Minuten täglich
- **Such-Performance:** < 2 Sekunden Query-Time
- **Datenabdeckung:** > 95% aller Dokumente
- **Uptime:** > 99%

---

## 13. Offene Punkte

- [ ] Entscheidung: GitHub Public oder Private? - Private!
- [ ] Entscheidung: Optional OpenAI oder lokales LLM? - Lokales Ollama mit cloud-llm
- [ ] Entscheidung: Telegram-Bot Scope (nur Abfragen oder auch Broadcast?) - gern auch broadcast
- [ ] Abstimmung: Paperless-Integration priorisieren? - interessant, gerne prüfen
- [ ] Test: OCR-Qualität mit Tesseract auf Beispiel-PDFs - funzt in paperless auch gut, gerne machen

---

## 14. Anhänge

### A. GitHub-Repo Struktur

```
ratsinfo-kirchlengern/
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── deploy.yml
├── src/
│   ├── scraper/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── meetings.py
│   │   ├── papers.py
│   │   └── persons.py
│   ├── processor/
│   │   ├── __init__.py
│   │   ├── ocr.py
│   │   ├── nlp.py
│   │   └── embeddings.py
│   ├── database/
│   │   ├── __init__.py
│   │   ├── models.py
│   │   └── queries.py
│   ├── api/
│   │   ├── __init__.py
│   │   └── main.py
│   └── bot/
│       ├── __ini__.py
│       └── telegram.py
├── tests/
│   ├── test_scraper.py
│   └── test_processor.py
├── docs/
│   ├── architecture.md
│   └── api.md
├── data/
│   └── (gitignored, PDFs)
├── scripts/
│   ├── deploy.sh
│   └── backup.sh
├── requirements.txt
├── README.md
└── LICENSE
```

### B. Datenbank-Schema (ERD)

```sql
-- Vereinfachtes Schema
CREATE TABLE meetings (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    gremium TEXT,
    date_start DATETIME,
    date_end DATETIME,
    location TEXT,
    protocol_file_id TEXT,
    FOREIGN KEY (protocol_file_id) REFERENCES files(id)
);

CREATE TABLE papers (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    paper_type TEXT, -- 'Antrag', 'Anfrage', 'DS'
    status TEXT,
    created_by TEXT,
    FOREIGN KEY (created_by) REFERENCES persons(id)
);

CREATE TABLE persons (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    first_name TEXT,
    fraction TEXT,
    active BOOLEAN DEFAULT 1
);

CREATE TABLE files (
    id TEXT PRIMARY KEY,
    filename TEXT,
    file_path TEXT,
    file_size INT,
    mime_type TEXT,
    checksum TEXT,
    ocr_text TEXT,
    embedding_id TEXT,
    download_date DATETIME
);

CREATE TABLE paper_files (
    paper_id TEXT,
    file_id TEXT,
    PRIMARY KEY (paper_id, file_id),
    FOREIGN KEY (paper_id) REFERENCES papers(id),
    FOREIGN KEY (file_id) REFERENCES files(id)
);

-- Volltextsuche-Index
CREATE VIRTUAL TABLE files_search USING fts5(id, ocr_text);
```

---

**Autor:** Hermes Agent
**Datum:** 03.06.2026
**Version:** 1.0 - Entwurf
**Status:** Zur Review
