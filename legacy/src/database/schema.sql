-- PostgreSQL Schema für OParl 1.1 Daten von Kirchlengern Ratsinfo
-- Unterstützt alle OParl-Entitäten: System, Body, Meeting, AgendaItem, Paper, File

-- =============================================================================
-- Extension
-- =============================================================================
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- Sync-Status
-- =============================================================================
CREATE TABLE IF NOT EXISTS sync_status (
    id SERIAL PRIMARY KEY,
    entity_type VARCHAR(50) NOT NULL UNIQUE, -- 'system', 'body', 'meeting', 'agenda_item', 'paper', 'file'
    last_sync_timestamp TIMESTAMP WITH TIME ZONE,
    records_synced INTEGER DEFAULT 0,
    records_updated INTEGER DEFAULT 0,
    records_deleted INTEGER DEFAULT 0,
    sync_duration_ms INTEGER DEFAULT 0,
    status VARCHAR(20) DEFAULT 'pending', -- 'pending', 'running', 'success', 'error'
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- =============================================================================
-- System-Informationen
-- =============================================================================
CREATE TABLE IF NOT EXISTS system_info (
    id SERIAL PRIMARY KEY,
    oparl_version VARCHAR(100) NOT NULL,
    name VARCHAR(255) NOT NULL,
    contact_email VARCHAR(255),
    contact_name VARCHAR(255),
    website VARCHAR(1000),
    vendor VARCHAR(255),
    product VARCHAR(255),
    body_count INTEGER DEFAULT 0,
    -- OParl System Fields
    raw_json JSONB,
    fetched_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- =============================================================================
-- Bodies (Körperschaften)
-- =============================================================================
CREATE TABLE IF NOT EXISTS bodies (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE, -- OParl @id
    name VARCHAR(500) NOT NULL,
    short_name VARCHAR(100),
    -- Contact
    contact_name VARCHAR(255),
    contact_email VARCHAR(255),
    -- Locations
    location_ort VARCHAR(255),
    location_street VARCHAR(255),
    location_plz VARCHAR(20),
    -- Metadata
    website VARCHAR(1000),
    license VARCHAR(255),
    license_valid_since DATE,
    rgs VARCHAR(20), -- Regionalschlüssel
    ags VARCHAR(20), -- Amtlicher Gemeindeschlüssel
    -- OParl Specific
    classification VARCHAR(100), -- z.B. "Stadt", "Gemeinde"
    -- Relationships
    parent_body_id INTEGER REFERENCES bodies(id) ON DELETE SET NULL,
    -- Raw data
    raw_json JSONB,
    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE -- Soft delete
);

CREATE INDEX idx_bodies_external_id ON bodies(external_id);
CREATE INDEX idx_bodies_name ON bodies(name);
CREATE INDEX idx_bodies_ags ON bodies(ags) WHERE ags IS NOT NULL;

-- =============================================================================
-- Legislative Terms (Wahlperioden)
-- =============================================================================
CREATE TABLE IF NOT EXISTS legislative_terms (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL,
    body_id INTEGER NOT NULL REFERENCES bodies(id) ON DELETE CASCADE,
    name VARCHAR(255) NOT NULL, -- z.B. "Wahlperiode 2020-2026"
    term_start DATE,
    term_end DATE,
    raw_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT unique_legislative_term_body UNIQUE (external_id, body_id)
);

-- =============================================================================
-- Organizations/Committees (Gremien/Ausschüsse)
-- =============================================================================
CREATE TABLE IF NOT EXISTS organizations (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL,
    body_id INTEGER NOT NULL REFERENCES bodies(id) ON DELETE CASCADE,
    name VARCHAR(500) NOT NULL,
    short_name VARCHAR(100),
    organization_type VARCHAR(100), -- z.B. "Rat", "Ausschuss", "Beirat"
    classification VARCHAR(100),
    start_date DATE,
    end_date DATE,
    -- Relationships
    parent_organization_id INTEGER REFERENCES organizations(id) ON DELETE SET NULL,
    raw_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT unique_org_body UNIQUE (external_id, body_id)
);

-- =============================================================================
-- Meetings (Sitzungen)
-- =============================================================================
CREATE TABLE IF NOT EXISTS meetings (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE,
    body_id INTEGER NOT NULL REFERENCES bodies(id) ON DELETE CASCADE,
    organization_id INTEGER REFERENCES organizations(id) ON DELETE SET NULL,
    -- Basic Info
    name VARCHAR(500) NOT NULL,
    meeting_number VARCHAR(50),
    -- Schedule
    start_date TIMESTAMP WITH TIME ZONE,
    end_date TIMESTAMP WITH TIME ZONE,
    duration_minutes INTEGER,
    -- Location
    location_room VARCHAR(255),
    location_street VARCHAR(255),
    location_city VARCHAR(255),
    location_zip VARCHAR(20),
    -- Participation
    invitation_sent DATE,
    results_published BOOLEAN DEFAULT FALSE,
    verbatim_protocol_published BOOLEAN DEFAULT FALSE,
    -- Administrative
    cancelled BOOLEAN DEFAULT FALSE,
    cancelled_reason TEXT,
    -- Legislative Term
    legislative_term_id INTEGER REFERENCES legislative_terms(id) ON DELETE SET NULL,
    -- Raw data
    raw_json JSONB,
    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_meetings_body ON meetings(body_id);
CREATE INDEX idx_meetings_start_date ON meetings(start_date);
CREATE INDEX idx_meetings_organization ON meetings(organization_id);

-- =============================================================================
-- Agenda Items (Tagesordnungspunkte)
-- =============================================================================
CREATE TABLE IF NOT EXISTS agenda_items (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE,
    meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
    parent_item_id INTEGER REFERENCES agenda_items(id) ON DELETE SET NULL,
    -- Content
    number VARCHAR(50), -- z.B. "1.2", "2.1"
    name VARCHAR(1000) NOT NULL, -- Bezeichnung
    resolution_text TEXT, -- Beschlusstext
    -- State
    public BOOLEAN DEFAULT TRUE,
    consultation_type VARCHAR(50), -- "öffentlich", "nicht öffentlich"
    result VARCHAR(100), -- "angenommen", "abgelehnt", "vertagt"
    -- Order
    sort_order INTEGER DEFAULT 0,
    -- Raw data
    raw_json JSONB,
    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_agenda_items_meeting ON agenda_items(meeting_id);
CREATE INDEX idx_agenda_items_number ON agenda_items(number);

-- =============================================================================
-- Papers (Drucksachen)
-- =============================================================================
CREATE TABLE IF NOT EXISTS papers (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE,
    body_id INTEGER NOT NULL REFERENCES bodies(id) ON DELETE CASCADE,
    -- Content
    paper_type VARCHAR(100) NOT NULL, -- "Antrag", "Anfrage", "Beschlussvorlage", "Protokoll", etc.
    name TEXT NOT NULL, -- Titel
    reference VARCHAR(100), -- Aktenzeichen / Ratsnummer
    -- Dates
    date DATE, -- Datum der Vorlage/Eingang
    -- Content Details
    content TEXT,
    summary TEXT, -- KI-generierte Zusammenfassung
    -- Status
    resolved BOOLEAN DEFAULT FALSE,
    resolution_date DATE,
    -- Metadata
    page_count INTEGER,
    word_count INTEGER,
    -- Legislative Term
    legislative_term_id INTEGER REFERENCES legislative_terms(id) ON DELETE SET NULL,
    -- Raw data
    raw_json JSONB,
    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_papers_body ON papers(body_id);
CREATE INDEX idx_papers_type ON papers(paper_type);
CREATE INDEX idx_papers_date ON papers(date);
CREATE INDEX idx_papers_reference ON papers(reference) WHERE reference IS NOT NULL;

-- Full-text search
CREATE INDEX idx_papers_fulltext ON papers USING gin(to_tsvector('german', name || ' ' || COALESCE(content, '')));

-- =============================================================================
-- Agenda Items <-> Papers (Many-to-Many)
-- =============================================================================
CREATE TABLE IF NOT EXISTS agenda_item_papers (
    id SERIAL PRIMARY KEY,
    agenda_item_id INTEGER NOT NULL REFERENCES agenda_items(id) ON DELETE CASCADE,
    paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT unique_agenda_item_paper UNIQUE (agenda_item_id, paper_id)
);

CREATE INDEX idx_agenda_item_papers_paper ON agenda_item_papers(paper_id);

-- =============================================================================
-- Paper Relations (Verwandte Drucksachen)
-- =============================================================================
CREATE TABLE IF NOT EXISTS paper_relations (
    id SERIAL PRIMARY KEY,
    source_paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    target_paper_id INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    relation_type VARCHAR(50), -- "folgt", "beantwortet", "ergänzt", etc.
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    CONSTRAINT unique_paper_relation UNIQUE (source_paper_id, target_paper_id)
);

-- =============================================================================
-- Files (Dateien/Dokumente)
-- =============================================================================
CREATE TABLE IF NOT EXISTS files (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE,
    -- Content
    name VARCHAR(500) NOT NULL,
    file_name VARCHAR(500),
    mime_type VARCHAR(100),
    -- Size
    size_bytes BIGINT,
    size_human VARCHAR(50),
    -- URLs
    access_url TEXT, -- OParl-URL
    download_url TEXT, -- Direkter Download
    -- Type
    file_type VARCHAR(50), -- "main", "attachment", "protocol"
    -- OCR
    ocr_status VARCHAR(20) DEFAULT 'pending', -- 'pending', 'processing', 'completed', 'failed'
    ocr_text TEXT, -- Extrahierter Text aus PDF
    ocr_text_search tsvector, -- Volltextindex
    ocr_date TIMESTAMP WITH TIME ZONE,
    -- Processing
    local_path VARCHAR(1000), -- Pfad im Dateisystem
    checksum VARCHAR(64), -- SHA-256
    -- Relationships (polymorphic - kann zu paper oder meeting gehören)
    related_to_type VARCHAR(50), -- 'paper', 'meeting', 'agenda_item'
    related_to_id INTEGER,
    -- Original paper reference (from OParl)
    paper_id INTEGER REFERENCES papers(id) ON DELETE SET NULL,
    -- Raw data
    raw_json JSONB,
    -- Timestamps
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_files_paper ON files(paper_id) WHERE paper_id IS NOT NULL;
CREATE INDEX idx_files_ocr_status ON files(ocr_status);
CREATE INDEX idx_files_ocr_text ON files USING gin(ocr_text_search);
CREATE INDEX idx_files_related ON files(related_to_type, related_to_id);

-- =============================================================================
-- Persons (Personen)
-- =============================================================================
CREATE TABLE IF NOT EXISTS persons (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255) NOT NULL UNIQUE,
    body_id INTEGER REFERENCES bodies(id) ON DELETE SET NULL,
    -- Personal
    first_name VARCHAR(255),
    last_name VARCHAR(255) NOT NULL,
    title VARCHAR(50),
    profession VARCHAR(255),
    -- Contact
    email VARCHAR(255),
    phone VARCHAR(50),
    -- Party/Fraktion
    party VARCHAR(100),
    party_history JSONB, -- [{"party": "...", "from": "...", "to": "..."}]
    -- Location
    street VARCHAR(255),
    postal_code VARCHAR(20),
    locality VARCHAR(255),
    -- Birth
    birth_date DATE,
    birth_place VARCHAR(255),
    -- Status
    deceased BOOLEAN DEFAULT FALSE,
    -- Raw data
    raw_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_persons_party ON persons(party) WHERE party IS NOT NULL;
CREATE INDEX idx_persons_body ON persons(body_id);

-- =============================================================================
-- Memberships (Mitgliedschaften)
-- =============================================================================
CREATE TABLE IF NOT EXISTS memberships (
    id SERIAL PRIMARY KEY,
    external_id VARCHAR(255),
    person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    organization_id INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    -- Period
    start_date DATE NOT NULL,
    end_date DATE,
    -- Role
    role VARCHAR(100) NOT NULL DEFAULT 'Mitglied', -- "Vorsitzende", "Stellvertreter", etc.
    voting_right BOOLEAN DEFAULT TRUE,
    -- Raw data
    raw_json JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    deleted_at TIMESTAMP WITH TIME ZONE
);

CREATE INDEX idx_memberships_person ON memberships(person_id);
CREATE INDEX idx_memberships_org ON memberships(organization_id);

-- =============================================================================
-- Keywords / Tags
-- =============================================================================
CREATE TABLE IF NOT EXISTS keywords (
    id SERIAL PRIMARY KEY,
    keyword VARCHAR(255) NOT NULL UNIQUE,
    usage_count INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Junction tables
CREATE TABLE IF NOT EXISTS paper_keywords (
    paper_id INTEGER REFERENCES papers(id) ON DELETE CASCADE,
    keyword_id INTEGER REFERENCES keywords(id) ON DELETE CASCADE,
    PRIMARY KEY (paper_id, keyword_id)
);

CREATE TABLE IF NOT EXISTS agenda_item_keywords (
    agenda_item_id INTEGER REFERENCES agenda_items(id) ON DELETE CASCADE,
    keyword_id INTEGER REFERENCES keywords(id) ON DELETE CASCADE,
    PRIMARY KEY (agenda_item_id, keyword_id)
);

-- =============================================================================
-- Sync Log (Detailliertes Logging)
-- =============================================================================
CREATE TABLE IF NOT EXISTS sync_log (
    id SERIAL PRIMARY KEY,
    entity_type VARCHAR(50) NOT NULL,
    entity_id VARCHAR(255),
    operation VARCHAR(20) NOT NULL, -- 'created', 'updated', 'deleted', 'error'
    old_values JSONB,
    new_values JSONB,
    error_message TEXT,
    synced_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_sync_log_entity ON sync_log(entity_type, entity_id);
CREATE INDEX idx_sync_log_time ON sync_log(synced_at);

-- =============================================================================
-- Views
-- =============================================================================

-- Aktive Sitzungen mit Tagesordnungspunkten
CREATE OR REPLACE VIEW meetings_with_agenda_count AS
SELECT 
    m.*,
    COUNT(ai.id) as agenda_item_count
FROM meetings m
LEFT JOIN agenda_items ai ON ai.meeting_id = m.id AND ai.deleted_at IS NULL
WHERE m.deleted_at IS NULL
GROUP BY m.id;

-- Drucksachen mit Dateien
CREATE OR REPLACE VIEW papers_with_files AS
SELECT 
    p.*,
    COUNT(f.id) as file_count,
    STRING_AGG(f.name, '; ') as file_names
FROM papers p
LEFT JOIN files f ON f.paper_id = p.id AND f.deleted_at IS NULL
WHERE p.deleted_at IS NULL
GROUP BY p.id;

-- OParl-Objekte-Übersicht
CREATE OR REPLACE VIEW oparl_object_counts AS
SELECT 
    'bodies' as entity_type, COUNT(*) as count FROM bodies WHERE deleted_at IS NULL
UNION ALL SELECT 'meetings', COUNT(*) FROM meetings WHERE deleted_at IS NULL
UNION ALL SELECT 'agenda_items', COUNT(*) FROM agenda_items WHERE deleted_at IS NULL
UNION ALL SELECT 'papers', COUNT(*) FROM papers WHERE deleted_at IS NULL
UNION ALL SELECT 'files', COUNT(*) FROM files WHERE deleted_at IS NULL
UNION ALL SELECT 'organizations', COUNT(*) FROM organizations
UNION ALL SELECT 'persons', COUNT(*) FROM persons WHERE deleted_at IS NULL;

-- =============================================================================
-- Functions
-- =============================================================================

-- Auto-update für updated_at
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Triggers für updated_at
CREATE TRIGGER update_bodies_updated_at BEFORE UPDATE ON bodies 
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_meetings_updated_at BEFORE UPDATE ON meetings 
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_papers_updated_at BEFORE UPDATE ON papers 
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_files_updated_at BEFORE UPDATE ON files 
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_agenda_items_updated_at BEFORE UPDATE ON agenda_items 
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- OCR Text Search Update
CREATE OR REPLACE FUNCTION update_ocr_search_vector()
RETURNS TRIGGER AS $$
BEGIN
    NEW.ocr_text_search = to_tsvector('german', COALESCE(NEW.ocr_text, ''));
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_ocr_search BEFORE INSERT OR UPDATE ON files
    FOR EACH ROW EXECUTE FUNCTION update_ocr_search_vector();

-- =============================================================================
-- Initial Data
-- =============================================================================

INSERT INTO sync_status (entity_type) VALUES 
    ('system'), ('bodies'), ('meetings'), ('agenda_items'), 
    ('papers'), ('files'), ('persons'), ('organizations')
ON CONFLICT (entity_type) DO NOTHING;

