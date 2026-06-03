"""OParl Application Sync

Integriert Anträge aus OParl API in den Antragstracker.
"""

import requests
import json
from datetime import datetime
from typing import List, Dict, Optional
from dataclasses import dataclass
import logging

from ..tracker.application import (
    Application, ApplicationStatus, ReviewStage, 
    DecisionType, ApplicationTracker
)

logger = logging.getLogger(__name__)


class OParlApplicationSync:
    """Synchronisiert Anträge aus OParl in die Datenbank"""
    
    BASE_URL = "https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1"
    
    def __init__(self, db_connection):
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "Ratsinfo-ApplicationSync/1.0"
        })
        self.db = db_connection
        self.tracker = ApplicationTracker(db_connection)
    
    def fetch_papers(self, body_id: str, paper_type: str = "Antrag") -> List[Dict]:
        """Lade Papers (Anträge) aus OParl"""
        logger.info(f"Lade Papers für Body {body_id}...")
        
        url = f"{self.BASE_URL}/{body_id}/papers"
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        
        data = resp.json()
        papers = data.get("data", [])
        
        # Filtere nach Typ
        if paper_type:
            papers = [p for p in papers if p.get("paperType") == paper_type]
        
        logger.info(f"{len(papers)} Papers gefunden")
        return papers
    
    def fetch_paper_details(self, paper_id: str) -> Dict:
        """Lade Details eines Papers"""
        url = f"{self.BASE_URL}/{paper_id}"
        resp = self.session.get(url, timeout=30)
        resp.raise_for_status()
        return resp.json()
    
    def extract_originator(self, paper: Dict) -> tuple:
        """Extrahiert Antragsteller aus Paper"""
        originator = paper.get("originator", [])
        
        if not originator:
            # Alternative: aus name ableiten
            return "organization", None, "Unbekannt"
        
        first = originator[0] if isinstance(originator, list) else originator
        
        # Prüfe ob Person oder Organisation
        if "person" in str(first).lower():
            return "person", first.get("id"), first.get("name", "Unbekannt")
        else:
            return "organization", None, first.get("name", "Unbekannt")
    
    def generate_reference_number(self, submitter: str, date_obj: datetime) -> str:
        """Generiere Referenznummer: PREFIX-JAHR-NNNN"""
        # Extrahiere Prefix aus Submitternamen
        if "SPD" in submitter.upper():
            prefix = "SPD"
        elif "CDU" in submitter.upper():
            prefix = "CDU"
        elif "GRÜNE" in submitter.upper() or "GRUENE" in submitter.upper():
            prefix = "GRU"
        elif "FDP" in submitter.upper():
            prefix = "FDP"
        elif "LINKE" in submitter.upper():
            prefix = "LIN"
        else:
            prefix = "SON"
        
        year = date_obj.year if date_obj else datetime.now().year
        
        # TODO: Sequenznummer aus DB holen
        sequence = 1  # Placeholder
        
        return f"{prefix}-{year}-{sequence:04d}"
    
    def map_oparl_to_application(self, paper: Dict, body_id: str) -> Application:
        """Konvertiert OParl Paper zu Application"""
        paper_id = paper.get("id", "")
        title = paper.get("name", "Unbekannt")
        
        # Antragsteller
        app_type, app_id, submitter = self.extract_originator(paper)
        
        # Datum
        date_str = paper.get("date", paper.get("created", ""))
        try:
            sub_date = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else datetime.now().date()
        except:
            sub_date = datetime.now().date()
        
        # Referenznummer
        ref_num = self.generate_reference_number(submitter, sub_date)
        
        # Status mapping
        oparl_status = paper.get("publishedDate")
        if oparl_status:
            status = ApplicationStatus.NEU
        else:
            status = ApplicationStatus.BERATUNG_AUSSTEHEND
        
        return Application(
            id=f"app_{paper_id.split('/')[-1]}",
            reference_number=ref_num,
            title=title,
            description=paper.get("text", ""),
            applicant_type=app_type,
            applicant_id=app_id,
            submitter_name=submitter,
            submitting_body_id=body_id,
            submission_date=sub_date,
            current_status=status,
            final_decision_text=None,
            implementation_status=None,
            related_paper_id=paper_id
        )
    
    def sync_applications(self, body_id: str) -> Dict:
        """Hauptmethode: Sync alle Anträge"""
        logger.info(f"Starte Application Sync für {body_id}")
        
        stats = {
            "fetched": 0,
            "created": 0,
            "updated": 0,
            "errors": 0
        }
        
        try:
            # Lade papers
            papers = self.fetch_papers(body_id, "Antrag")
            stats["fetched"] = len(papers)
            
            for paper in papers:
                try:
                    # Konvertiere zu Application
                    app = self.map_oparl_to_application(paper, body_id)
                    
                    # Speichere in DB
                    # TODO: Prüfe ob existiert, dann update, sonst create
                    self.tracker.create_application(app)
                    stats["created"] += 1
                    
                except Exception as e:
                    logger.error(f"Fehler bei Paper {paper.get('id')}: {e}")
                    stats["errors"] += 1
            
            logger.info(f"Sync abgeschlossen: {stats}")
            
        except Exception as e:
            logger.error(f"Sync fehlgeschlagen: {e}")
            stats["errors"] += 1
        
        return stats
    
    def sync_review_stages(self, application_id: str) -> List[ReviewStage]:
        """Sync Beratungsstände für einen Antrag"""
        # TODO: Implementiere Logik für Stages
        # - Lade zugehörige Meetings
        # - Extrahiere TO-Punkte
        # - Erstelle ReviewStage Einträge
        return []


def main():
    """CLI Entry Point"""
    import sys
    
    logging.basicConfig(level=logging.INFO)
    
    # Lade Body ID (Kirchlengern)
    body_id = "body_001"  # TODO: Dynamisch ermitteln
    
    # Verbindung zu DB (Mock für jetzt)
    db = None
    
    sync = OParlApplicationSync(db)
    result = sync.sync_applications(body_id)
    
    print(f"Sync Ergebnis: {json.dumps(result, indent=2)}")
    
    return 0 if result["errors"] == 0 else 1


if __name__ == "__main__":
    exit(main())