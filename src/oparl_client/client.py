"""
OParl API Client für Kirchlengern Ratsinfo

API-Endpunkte:
- /system                - Systeminformationen
- /body                  - Körperschaften (singular!)
- /body/{id}/meeting     - Sitzungen
- /body/{id}/agendaitem  - Tagesordnungspunkte
- /body/{id}/paper       - Drucksachen
- /body/{id}/file        - Dateien
- /body/{id}/organization- Gremien
- /body/{id}/person      - Personen
"""

import requests
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
from datetime import datetime
import json


@dataclass
class OParlConfig:
    """Konfiguration für OParl API"""
    base_url: str = "https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1"
    timeout: int = 30
    verify_ssl: bool = True


class OParlClient:
    """
    Client für die OParl API 1.1 von Kirchlengern
    
    Die Sternberg SD.NET RIM API verwendet Singular-Endpunkte:
    - /body statt /bodies
    - /body/1/meeting statt /meetings
    """
    
    def __init__(self, config: Optional[OParlConfig] = None):
        self.config = config or OParlConfig()
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'User-Agent': 'ctRatsinfoSync/1.0'
        })
    
    def _get(self, endpoint: str) -> Dict[str, Any]:
        """Führt einen GET-Request aus"""
        url = f"{self.config.base_url}/{endpoint}" if not endpoint.startswith('http') else endpoint
        response = self.session.get(
            url, 
            timeout=self.config.timeout,
            verify=self.config.verify_ssl
        )
        response.raise_for_status()
        return response.json()
    
    def _get_page(self, endpoint: str, page: int = 1) -> Dict[str, Any]:
        """Führt einen GET-Request mit Pagination aus"""
        separator = '' if '?' in endpoint else '?'
        url = f"{self.config.base_url}/{endpoint}{separator}page={page}" if not endpoint.startswith('http') else f"{endpoint}?page={page}"
        response = self.session.get(
            url, 
            timeout=self.config.timeout,
            verify=self.config.verify_ssl
        )
        response.raise_for_status()
        return response.json()
    
    def get_system(self) -> Dict[str, Any]:
        """
        Lädt Systeminformationen der OParl API
        """
        return self._get("system")
    
    def get_body(self) -> List[Dict[str, Any]]:
        """
        Lädt alle verfügbaren Körperschaften
        
        Returns:
            Liste der Körperschaften (Gemeinderat, Ausschüsse etc.)
        """
        response = self._get("body")
        return response.get('data', [])
    
    def get_body_detail(self, body_id: str = '1') -> Dict[str, Any]:
        """
        Lädt Details einer spezifischen Körperschaft
        """
        return self._get(f"body/{body_id}")
    
    def get_meetings(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """
        Lädt Sitzungen für einen Body
        
        Args:
            body_id: ID der Körperschaft (default: 1)
            page: Seitennummer für Pagination
            
        Returns:
            Dict mit data (Liste der Sitzungen), pagination, links
        """
        return self._get_page(f"body/{body_id}/meeting", page=page)
    
    def get_meetings_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """
        Lädt ALLE Sitzungen für einen Body (automatische Pagination)
        """
        all_meetings = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_meetings(body_id, page=page)
            all_meetings.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_meetings
    
    def get_meeting_detail(self, body_id: str, meeting_id: str) -> Dict[str, Any]:
        """Lädt Details einer spezifischen Sitzung"""
        return self._get(f"body/{body_id}/meeting/{meeting_id}")
    
    def get_agenda_items(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """
        Lädt Tagesordnungspunkte für einen Body
        """
        return self._get_page(f"body/{body_id}/agendaitem", page=page)
    
    def get_agenda_items_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """Lädt ALLE Tagesordnungspunkte (automatische Pagination)"""
        all_items = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_agenda_items(body_id, page=page)
            all_items.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_items
    
    def get_agenda_item_detail(self, body_id: str, agenda_item_id: str) -> Dict[str, Any]:
        """Lädt Details eines spezifischen Tagesordnungspunkts"""
        return self._get(f"body/{body_id}/agendaitem/{agenda_item_id}")
    
    def get_papers(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """
        Lädt Drucksachen für einen Body
        """
        return self._get_page(f"body/{body_id}/paper", page=page)
    
    def get_papers_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """Lädt ALLE Drucksachen (automatische Pagination)"""
        all_papers = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_papers(body_id, page=page)
            all_papers.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_papers
    
    def get_paper_detail(self, body_id: str, paper_id: str) -> Dict[str, Any]:
        """Lädt Details einer spezifischen Drucksache"""
        return self._get(f"body/{body_id}/paper/{paper_id}")
    
    def get_files(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """Lädt Dateien für einen Body"""
        return self._get_page(f"body/{body_id}/file", page=page)
    
    def get_files_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """Lädt ALLE Dateien (automatische Pagination)"""
        all_files = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_files(body_id, page=page)
            all_files.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_files
    
    def get_file_detail(self, body_id: str, file_id: str) -> Dict[str, Any]:
        """Lädt Details einer spezifischen Datei"""
        return self._get(f"body/{body_id}/file/{file_id}")
    
    def get_organizations(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """Lädt Gremien/Organisationen für einen Body"""
        return self._get_page(f"body/{body_id}/organization", page=page)
    
    def get_organizations_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """Lädt ALLE Organisationen (automatische Pagination)"""
        all_orgs = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_organizations(body_id, page=page)
            all_orgs.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_orgs
    
    def get_persons(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """Lädt Personen für einen Body"""
        return self._get_page(f"body/{body_id}/person", page=page)
    
    def get_persons_all(self, body_id: str = '1') -> List[Dict[str, Any]]:
        """Lädt ALLE Personen (automatische Pagination)"""
        all_persons = []
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            result = self.get_persons(body_id, page=page)
            all_persons.extend(result.get('data', []))
            
            pagination = result.get('pagination', {})
            total_pages = pagination.get('totalPages', 1)
            page += 1
            
        return all_persons
    
    def get_legislative_terms(self, body_id: str = '1', page: int = 1) -> Dict[str, Any]:
        """Lädt Wahlperioden für einen Body"""
        return self._get_page(f"body/{body_id}/legislativeterm", page=page)
    
    def download_file(self, download_url: str, output_path: str) -> None:
        """
        Lädt eine Datei herunter
        
        Args:
            download_url: Direkte Download-URL
            output_path: Speicherpfad
        """
        response = self.session.get(download_url, stream=True, timeout=60)
        response.raise_for_status()
        
        with open(output_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)


class OParlSyncStatus:
    """Verwaltet den Synchronisationsstatus"""
    
    def __init__(self, db_connection: Any = None):
        self.db = db_connection
        self.last_sync: Optional[datetime] = None
    
    def update_sync_timestamp(self, entity_type: str):
        """Aktualisiert den letzten Sync-Zeitpunkt"""
        self.last_sync = datetime.now()
        # TODO: Speichern in DB


def test_connection():
    """Testet die API-Verbindung"""
    client = OParlClient()
    
    print("=" * 60)
    print("OParl API Verbindungstest")
    print("=" * 60)
    
    try:
        # System Info
        print("\n📋 System-Informationen:")
        system = client.get_system()
        print(f"  Name: {system.get('name')}")
        print(f"  OParl Version: {system.get('oparlVersion')}")
        print(f"  Kontakt: {system.get('contactEmail', 'n/a')}")
        
        # Body (singular!)
        print("\n🏛️  Körperschaften (Body):")
        bodies = client.get_body()
        for body in bodies:
            print(f"  - {body.get('name')} (ID: {body.get('id')})")
            
            # Pagination info
            print(f"    ↳ Organization: {body.get('organization')}")
            print(f"    ↳ Meetings: {body.get('meeting')}")
            print(f"    ↳ Papers: {body.get('paper')}")
            print(f"    ↳ Files: {body.get('file')}")
        
        if bodies:
            # Test meeting fetch
            body_id = bodies[0].get('@id', '').split('/')[-1] or '1'
            print(f"\n📅 Sitzungen für Body {body_id} (Seite 1):")
            meetings_data = client.get_meetings(body_id=body_id)
            meetings = meetings_data.get('data', [])
            pagination = meetings_data.get('pagination', {})
            
            print(f"  Gefunden: {pagination.get('totalElements', '?')} Sitzungen (Seite {pagination.get('currentPage', 1)}/{pagination.get('totalPages', 1)})")
            
            for meeting in meetings[:3]:  # Zeige erst 3
                name = meeting.get('name', 'Unbekannt').strip() or '(kein Titel)'
                print(f"  - {name} (Start: {meeting.get('start', 'n/a')})")
        
        print("\n✅ Verbindungstest erfolgreich!")
        return True
        
    except requests.exceptions.RequestException as e:
        print(f"\n❌ Fehler bei der Verbindung: {e}")
        return False


if __name__ == "__main__":
    test_connection()
