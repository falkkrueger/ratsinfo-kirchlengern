-- Ratsinfo-RAG: Grundschema (Phase 1)
-- Alle OParl-Objekte werden unverändert als JSONB gespeichert (oparl_object).
-- Abfragefreundliche Sichten (v_*) liegen darüber. Jede Zeile gehört zu genau einer Quelle.

CREATE TABLE IF NOT EXISTS source (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    kind          TEXT NOT NULL CHECK (kind IN ('oparl', 'folder', 'upload')),
    url           TEXT,                       -- OParl-System-URL oder Ordner
    visibility    TEXT NOT NULL DEFAULT 'public' CHECK (visibility IN ('public', 'party', 'faction')),
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS oparl_object (
    source_id     INTEGER NOT NULL REFERENCES source(id) ON DELETE CASCADE,
    id            TEXT NOT NULL,              -- OParl-ID (URL)
    type          TEXT NOT NULL,              -- Kurzname, z. B. 'Paper', 'File'
    modified      TIMESTAMPTZ,
    deleted       BOOLEAN NOT NULL DEFAULT FALSE,
    data          JSONB NOT NULL,
    hash          TEXT NOT NULL,              -- sha256 über das kanonische JSON
    first_seen    TIMESTAMPTZ NOT NULL DEFAULT now(),
    fetched_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_run INTEGER,                    -- für den Vollabgleich (gelöschte Objekte)
    embedded      BOOLEAN NOT NULL DEFAULT FALSE, -- nur eingebettet gesehen, nie als Listeneintrag
    PRIMARY KEY (source_id, id)
);
CREATE INDEX IF NOT EXISTS oparl_object_type_idx ON oparl_object (source_id, type);
CREATE INDEX IF NOT EXISTS oparl_object_modified_idx ON oparl_object (modified);

-- Volltext je Datei. Das PDF selbst wird nach dem Auslesen gelöscht.
CREATE TABLE IF NOT EXISTS file_text (
    source_id     INTEGER NOT NULL,
    file_id       TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('ok', 'needs_ocr', 'error', 'skipped')),
    sha256        TEXT,
    bytes         BIGINT,
    mime_type     TEXT,
    page_count    INTEGER,
    pages         TEXT[],                     -- Text je Seite, Index 1 = Seite 1
    empty_pages   INTEGER[],                  -- Seiten ohne Textebene (OCR-Kandidaten)
    file_modified TIMESTAMPTZ,                -- 'modified' der File-Entität beim Auslesen
    extracted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts      INTEGER NOT NULL DEFAULT 1,
    error         TEXT,
    PRIMARY KEY (source_id, file_id),
    FOREIGN KEY (source_id, file_id) REFERENCES oparl_object(source_id, id) ON DELETE CASCADE
);

-- Fortsetzungspunkte je Liste, damit ein abgebrochener Lauf genau dort weitermacht.
CREATE TABLE IF NOT EXISTS sync_cursor (
    source_id     INTEGER NOT NULL REFERENCES source(id) ON DELETE CASCADE,
    list_url      TEXT NOT NULL,              -- Basis-URL der Liste
    next_url      TEXT,                       -- nächste abzurufende Seite (NULL = fertig)
    since         TIMESTAMPTZ,                -- verwendetes modified_since
    run_id        INTEGER,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source_id, list_url)
);

CREATE TABLE IF NOT EXISTS sync_run (
    id            SERIAL PRIMARY KEY,
    source_id     INTEGER REFERENCES source(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,              -- 'objects', 'files', 'full'
    status        TEXT NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'delayed', 'error', 'aborted')),
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    since         TIMESTAMPTZ,
    requests      INTEGER NOT NULL DEFAULT 0,
    created       INTEGER NOT NULL DEFAULT 0,
    updated       INTEGER NOT NULL DEFAULT 0,
    unchanged     INTEGER NOT NULL DEFAULT 0,
    deleted       INTEGER NOT NULL DEFAULT 0,
    files_ok      INTEGER NOT NULL DEFAULT 0,
    files_error   INTEGER NOT NULL DEFAULT 0,
    counts        JSONB NOT NULL DEFAULT '{}'::jsonb,   -- je Typ: neu/geändert
    message       TEXT
);

CREATE TABLE IF NOT EXISTS sync_error (
    id            SERIAL PRIMARY KEY,
    run_id        INTEGER REFERENCES sync_run(id) ON DELETE CASCADE,
    at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    url           TEXT,
    message       TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Sichten für Abfragen und Portal
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_paper AS
SELECT o.source_id, o.id, o.data->>'name' AS name, o.data->>'reference' AS reference,
       (o.data->>'date')::date AS date, o.data->>'paperType' AS paper_type,
       o.data->>'web' AS web, o.data->'mainFile'->>'id' AS main_file_id, o.modified
FROM oparl_object o WHERE o.type = 'Paper' AND NOT o.deleted;

CREATE OR REPLACE VIEW v_meeting AS
SELECT o.source_id, o.id, o.data->>'name' AS name,
       (o.data->>'start')::timestamptz AS start, (o.data->>'end')::timestamptz AS "end",
       o.data->>'web' AS web, o.data->'organization' AS organizations, o.modified
FROM oparl_object o WHERE o.type = 'Meeting' AND NOT o.deleted;

CREATE OR REPLACE VIEW v_organization AS
SELECT o.source_id, o.id, o.data->>'name' AS name, o.data->>'classification' AS classification,
       o.data->>'organizationType' AS organization_type, o.data->>'web' AS web
FROM oparl_object o WHERE o.type = 'Organization' AND NOT o.deleted;

CREATE OR REPLACE VIEW v_person AS
SELECT o.source_id, o.id, o.data->>'name' AS name, o.data->>'familyName' AS family_name,
       o.data->>'givenName' AS given_name, o.data->>'web' AS web
FROM oparl_object o WHERE o.type = 'Person' AND NOT o.deleted;

CREATE OR REPLACE VIEW v_file AS
SELECT o.source_id, o.id, o.data->>'name' AS name, o.data->>'mimeType' AS mime_type,
       (o.data->>'date')::date AS date, o.data->>'accessUrl' AS access_url,
       o.data->>'downloadUrl' AS download_url, o.modified,
       t.status AS text_status, t.page_count, t.extracted_at
FROM oparl_object o
LEFT JOIN file_text t ON t.source_id = o.source_id AND t.file_id = o.id
WHERE o.type = 'File' AND NOT o.deleted;

-- Übersicht je Quelle und Typ (für die Statusseite)
CREATE OR REPLACE VIEW v_counts AS
SELECT s.name AS source, o.type, count(*) FILTER (WHERE NOT o.deleted) AS active,
       count(*) FILTER (WHERE o.deleted) AS deleted, max(o.fetched_at) AS last_fetched
FROM oparl_object o JOIN source s ON s.id = o.source_id
GROUP BY s.name, o.type;
