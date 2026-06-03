"""
SQLAlchemy ORM Models für OParl Daten
"""

from datetime import datetime, date
from typing import Optional, List
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Date, Boolean, 
    ForeignKey, BigInteger, create_engine, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import declarative_base, relationship, Session
from sqlalchemy.sql import func

Base = declarative_base()


class SyncStatus(Base):
    """Verwaltet den Synchronisationsstatus"""
    __tablename__ = 'sync_status'
    
    id = Column(Integer, primary_key=True)
    entity_type = Column(String(50), nullable=False, unique=True)
    last_sync_timestamp = Column(DateTime(timezone=True))
    records_synced = Column(Integer, default=0)
    records_updated = Column(Integer, default=0)
    records_deleted = Column(Integer, default=0)
    sync_duration_ms = Column(Integer, default=0)
    status = Column(String(20), default='pending')
    error_message = Column(Text)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())


class SystemInfo(Base):
    """System-Informationen der OParl API"""
    __tablename__ = 'system_info'
    
    id = Column(Integer, primary_key=True)
    oparl_version = Column(String(100), nullable=False)
    name = Column(String(255), nullable=False)
    contact_email = Column(String(255))
    contact_name = Column(String(255))
    website = Column(String(1000))
    vendor = Column(String(255))
    product = Column(String(255))
    body_count = Column(Integer, default=0)
    raw_json = Column(JSONB)
    fetched_at = Column(DateTime(timezone=True), default=func.now())
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())


class Body(Base):
    """Körperschaften (Gemeinde, Gemeinderat, etc.)"""
    __tablename__ = 'bodies'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    name = Column(String(500), nullable=False)
    short_name = Column(String(100))
    contact_name = Column(String(255))
    contact_email = Column(String(255))
    location_ort = Column(String(255))
    location_street = Column(String(255))
    location_plz = Column(String(20))
    website = Column(String(1000))
    license = Column(String(255))
    license_valid_since = Column(Date)
    rgs = Column(String(20))  # Regionalschlüssel
    ags = Column(String(20))  # Amtlicher Gemeindeschlüssel
    classification = Column(String(100))
    parent_body_id = Column(Integer, ForeignKey('bodies.id'), nullable=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))
    
    # Relationships
    parent = relationship("Body", remote_side="Body.id")
    meetings = relationship("Meeting", back_populates="body")
    papers = relationship("Paper", back_populates="body")


class LegislativeTerm(Base):
    """Wahlperioden"""
    __tablename__ = 'legislative_terms'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False)
    body_id = Column(Integer, ForeignKey('bodies.id'), nullable=False)
    name = Column(String(255), nullable=False)
    term_start = Column(Date)
    term_end = Column(Date)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    
    __table_args__ = (UniqueConstraint('external_id', 'body_id', name='uq_legislative_term'),)


class Organization(Base):
    """Gremien und Ausschüsse"""
    __tablename__ = 'organizations'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False)
    body_id = Column(Integer, ForeignKey('bodies.id'), nullable=False)
    name = Column(String(500), nullable=False)
    short_name = Column(String(100))
    organization_type = Column(String(100))  # Rat, Ausschuss, Beirat
    classification = Column(String(100))
    start_date = Column(Date)
    end_date = Column(Date)
    parent_organization_id = Column(Integer, ForeignKey('organizations.id'), nullable=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    
    __table_args__ = (UniqueConstraint('external_id', 'body_id', name='uq_org_body'),)


class Meeting(Base):
    """Sitzungen"""
    __tablename__ = 'meetings'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    body_id = Column(Integer, ForeignKey('bodies.id'), nullable=False)
    organization_id = Column(Integer, ForeignKey('organizations.id'), nullable=True)
    name = Column(String(500), nullable=False)
    meeting_number = Column(String(50))
    start_date = Column(DateTime(timezone=True))
    end_date = Column(DateTime(timezone=True))
    duration_minutes = Column(Integer)
    location_room = Column(String(255))
    location_street = Column(String(255))
    location_city = Column(String(255))
    location_zip = Column(String(20))
    invitation_sent = Column(Date)
    results_published = Column(Boolean, default=False)
    verbatim_protocol_published = Column(Boolean, default=False)
    cancelled = Column(Boolean, default=False)
    cancelled_reason = Column(Text)
    legislative_term_id = Column(Integer, ForeignKey('legislative_terms.id'), nullable=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))
    
    # Relationships
    body = relationship("Body", back_populates="meetings")
    agenda_items = relationship("AgendaItem", back_populates="meeting")


class AgendaItem(Base):
    """Tagesordnungspunkte"""
    __tablename__ = 'agenda_items'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    meeting_id = Column(Integer, ForeignKey('meetings.id'), nullable=False)
    parent_item_id = Column(Integer, ForeignKey('agenda_items.id'), nullable=True)
    number = Column(String(50))
    name = Column(String(1000), nullable=False)
    resolution_text = Column(Text)
    public = Column(Boolean, default=True)
    consultation_type = Column(String(50))
    result = Column(String(100))
    sort_order = Column(Integer, default=0)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))
    
    # Relationships
    meeting = relationship("Meeting", back_populates="agenda_items")
    papers = relationship(
        "Paper",
        secondary="agenda_item_papers",
        back_populates="agenda_items"
    )


class AgendaItemPaper(Base):
    """Junction Tabelle: Tagesordnungspunkte ↔ Drucksachen"""
    __tablename__ = 'agenda_item_papers'
    
    id = Column(Integer, primary_key=True)
    agenda_item_id = Column(Integer, ForeignKey('agenda_items.id'), nullable=False)
    paper_id = Column(Integer, ForeignKey('papers.id'), nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now())
    
    __table_args__ = (UniqueConstraint('agenda_item_id', 'paper_id', name='uq_agenda_paper'),)


class Paper(Base):
    """Drucksachen (Anträge, Anfragen, Protokolle)"""
    __tablename__ = 'papers'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    body_id = Column(Integer, ForeignKey('bodies.id'), nullable=False)
    paper_type = Column(String(100), nullable=False)
    name = Column(Text, nullable=False)
    reference = Column(String(100))
    date = Column(Date)
    content = Column(Text)
    summary = Column(Text)
    resolved = Column(Boolean, default=False)
    resolution_date = Column(Date)
    page_count = Column(Integer)
    word_count = Column(Integer)
    legislative_term_id = Column(Integer, ForeignKey('legislative_terms.id'), nullable=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))
    
    # Relationships
    body = relationship("Body", back_populates="papers")
    files = relationship("File", back_populates="paper")
    agenda_items = relationship(
        "AgendaItem",
        secondary="agenda_item_papers",
        back_populates="papers"
    )


class File(Base):
    """Dateien und Dokumente"""
    __tablename__ = 'files'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    name = Column(String(500), nullable=False)
    file_name = Column(String(500))
    mime_type = Column(String(100))
    size_bytes = Column(BigInteger)
    size_human = Column(String(50))
    access_url = Column(Text)
    download_url = Column(Text)
    file_type = Column(String(50))
    ocr_status = Column(String(20), default='pending')
    ocr_text = Column(Text)
    ocr_text_search = Column(TSVECTOR)
    ocr_date = Column(DateTime(timezone=True))
    local_path = Column(String(1000))
    checksum = Column(String(64))
    related_to_type = Column(String(50))
    related_to_id = Column(Integer)
    paper_id = Column(Integer, ForeignKey('papers.id'), nullable=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))
    
    # Relationships
    paper = relationship("Paper", back_populates="files")
    
    __table_args__ = (
        Index('ix_files_related', 'related_to_type', 'related_to_id'),
        Index('ix_files_ocr_status', 'ocr_status'),
    )


class Person(Base):
    """Personen/Ratsmitglieder"""
    __tablename__ = 'persons'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255), nullable=False, unique=True)
    body_id = Column(Integer, ForeignKey('bodies.id'))
    first_name = Column(String(255))
    last_name = Column(String(255), nullable=False)
    title = Column(String(50))
    profession = Column(String(255))
    email = Column(String(255))
    phone = Column(String(50))
    party = Column(String(100))
    party_history = Column(JSONB)
    street = Column(String(255))
    postal_code = Column(String(20))
    locality = Column(String(255))
    birth_date = Column(Date)
    birth_place = Column(String(255))
    deceased = Column(Boolean, default=False)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))


class Membership(Base):
    """Mitgliedschaften in Gremien"""
    __tablename__ = 'memberships'
    
    id = Column(Integer, primary_key=True)
    external_id = Column(String(255))
    person_id = Column(Integer, ForeignKey('persons.id'), nullable=False)
    organization_id = Column(Integer, ForeignKey('organizations.id'), nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date)
    role = Column(String(100), default='Mitglied')
    voting_right = Column(Boolean, default=True)
    raw_json = Column(JSONB)
    created_at = Column(DateTime(timezone=True), default=func.now())
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    deleted_at = Column(DateTime(timezone=True))


class Keyword(Base):
    """Schlagwörter/Tags"""
    __tablename__ = 'keywords'
    
    id = Column(Integer, primary_key=True)
    keyword = Column(String(255), nullable=False, unique=True)
    usage_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=func.now())


class SyncLog(Base):
    """Detailliertes Sync-Logging"""
    __tablename__ = 'sync_log'
    
    id = Column(Integer, primary_key=True)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(String(255))
    operation = Column(String(20), nullable=False)
    old_values = Column(JSONB)
    new_values = Column(JSONB)
    error_message = Column(Text)
    synced_at = Column(DateTime(timezone=True), default=func.now())


# Erstelle Engine
engine = None


def init_engine(database_url: str):
    """Initialisiert die Datenbank-Engine"""
    global engine
    engine = create_engine(database_url)
    return engine


def create_tables():
    """Erstellt alle Tabellen"""
    if engine is None:
        raise ValueError("Engine not initialized. Call init_engine() first.")
    Base.metadata.create_all(engine)


def get_session() -> Session:
    """Gibt eine neue Session zurück"""
    if engine is None:
        raise ValueError("Engine not initialized. Call init_engine() first.")
    return Session(engine)
