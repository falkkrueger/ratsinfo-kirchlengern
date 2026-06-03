"""Review Stage Tracker

Verfolgt Anträge durch verschiedene Gremien und deren Beratungen.
Implementiert AT3: Beratungsstand-Tracking.
"""

import requests
import logging
from datetime import datetime
from typing import List, Optional, Dict
from dataclasses import dataclass

from ..tracker.application import (
    Application, ApplicationStatus, ReviewStage, 
    DecisionType, ApplicationTracker
)

logger = logging.getLogger(__name__)


@dataclass
class MeetingInfo:
    """Informationen über eine Sitzung"""
    meeting_id: str
    body_id: str
    body_name: str
    date: datetime
    agenda_items: List[Dict]


class ReviewStageTracker:
    """Verfolgt Beratungsstände von Anträgen"""
    
    BASE_URL = "https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1"
    
    def __init__(self, db_connection):
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "Ratsinfo-ReviewStageTracker/1.0"
        })
        self.db = db_connection
        self.tracker = ApplicationTracker(db_connection)
    
    def fetch_meetings_for_paper(self, paper_id: str) -> List[MeetingInfo]:
        """Lade alle Sitzungen, die ein Paper behandeln"""
        logger.info(f"Suche Meetings für Paper {paper_id}...")
        
        meetings = []
        
        # Lade Paper Details
        paper_url = f"{self.BASE_URL}/{paper_id}"
        resp = self.session.get(paper_url, timeout=30)
        if resp.status_code != 200:
            return meetings
        
        paper_data = resp.json()
        
        # Paper kann in mehreren TOs erwähnt sein
        consultation = paper_data.get("consultation", [])
        
        for consult in consultation:
            meeting_id = consult.get("meeting")
            if meeting_id:
                meeting_info = self._fetch_meeting_details(meeting_id)
                if meeting_info:
                    # Filtere Agenda Items für dieses Paper
                    relevant_items = [
                        item for item in meeting_info.agenda_items
                        if paper_id in str(item.get("resolution")) or 
                           paper_id in str(item.get("consultation"))
                    ]
                    meeting_info.agenda_items = relevant_items
                    meetings.append(meeting_info)
        
        logger.info(f"{len(meetings)} relevante Meetings gefunden")
        return meetings
    
    def _fetch_meeting_details(self, meeting_id: str) -> Optional[MeetingInfo]:
        """Lade Details einer Sitzung"""
        try:
            url = f"{self.BASE_URL}/{meeting_id}"
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
            
            data = resp.json()
            
            # Datum parsen
            date_str = data.get("start")
            if date_str:
                meeting_date = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            else:
                meeting_date = datetime.now()
            
            # Agenda Items
            agenda = data.get("agendaItem", [])
            if isinstance(agenda, str):
                # Manchmal URL, dann laden
                agenda = []
            
            return MeetingInfo(
                meeting_id=meeting_id,
                body_id=data.get("organization", ""),
                body_name=data.get("name", "Unbekannt"),
                date=meeting_date,
                agenda_items=agenda
            )
            
        except Exception as e:
            logger.error(f"Fehler beim Laden Meeting {meeting_id}: {e}")
            return None
    
    def extract_decision(self, agenda_item: Dict) -> Optional[DecisionType]:
        """Extrahiere Entscheidung aus TO-Punkt"""
        resolution = agenda_item.get("resolution", "")
        result = agenda_item.get("result", "")
        
        # Mapping Text -> DecisionType
        text = f"{resolution} {result}".lower()
        
        if "vertagt" in text:
            return DecisionType.VERTAGT
        elif "abgelehnt" in text or "ablehnung" in text:
            return DecisionType.ABLEHNUNG
        elif "zugestimmt" in text or "angenommen" in text or "zustimmung" in text:
            return DecisionType.ZUSTIMMUNG
        elif "weitergeleitet" in text or "weiterleitung" in text:
            return DecisionType.WEITERLEITUNG
        elif "keine entscheidung" in text or "nicht beschlossen" in text:
            return DecisionType.KEINE_ENTSCHEIDUNG
        
        return None
    
    def map_to_review_stage(
        self, 
        application_id: str,
        meeting: MeetingInfo, 
        agenda_item: Dict,
        stage_number: int
    ) -> ReviewStage:
        """Konvertiere Meeting + Agenda Item zu ReviewStage"""
        
        decision = self.extract_decision(agenda_item)
        decision_text = agenda_item.get("resolutionText", "")
        
        # Prüfe auf Weiterleitung
        forwarded_to = None
        if decision == DecisionType.WEITERLEITUNG:
            # Extrahiere Ziel-Gremium aus Text
            # z.B. "Weiterleitung an den Gemeinderat"
            body_mentions = ["gemeinderat", "hauptausschuss", "bauausschuss"]
            for body in body_mentions:
                if body in decision_text.lower():
                    forwarded_to = body
                    break
        
        return ReviewStage(
            id=f"stage_{application_id}_{stage_number}",
            application_id=application_id,
            body_id=meeting.body_id,
            meeting_id=meeting.meeting_id,
            agenda_item_id=agenda_item.get("id"),
            stage_number=stage_number,
            stage_date=meeting.date.date(),
            decision=decision,
            decision_text=decision_text,
            forwarded_to_body_id=forwarded_to
        )
    
    def update_application_status(self, application_id: str, stages: List[ReviewStage]):
        """Aktualisiere Application Status basierend auf Stages"""
        if not stages:
            return
        
        # Sortiere nach stage_number
        stages.sort(key=lambda s: s.stage_number)
        
        # Letzte Entscheidung bestimmt Status
        last_stage = stages[-1]
        
        status_mapping = {
            DecisionType.ZUSTIMMUNG: ApplicationStatus.ANGENOMMEN,
            DecisionType.ABLEHNUNG: ApplicationStatus.ABGELEHNT,
            DecisionType.VERTAGT: ApplicationStatus.VERTAGT,
            DecisionType.WEITERLEITUNG: ApplicationStatus.IN_BERATUNG,
            DecisionType.KEINE_ENTSCHEIDUNG: ApplicationStatus.IN_BERATUNG
        }
        
        new_status = status_mapping.get(last_stage.decision, ApplicationStatus.IN_BERATUNG)
        
        self.tracker.update_status(application_id, new_status)
        
        logger.info(f"Status für {application_id}: {new_status.value}")
    
    def sync_review_stages(self, application_id: str, paper_id: str) -> List[ReviewStage]:
        """Hauptmethode: Sync alle Review Stages"""
        logger.info(f"Sync Review Stages für Application {application_id}...")
        
        stages = []
        
        try:
            # Lade Meetings für dieses Paper
            meetings = self.fetch_meetings_for_paper(paper_id)
            
            for idx, meeting in enumerate(meetings, 1):
                for agenda_item in meeting.agenda_items:
                    stage = self.map_to_review_stage(
                        application_id, meeting, agenda_item, idx
                    )
                    stages.append(stage)
                    
                    # Speichere in DB
                    self.tracker.add_review_stage(stage)
            
            # Update Application Status
            self.update_application_status(application_id, stages)
            
            logger.info(f"{len(stages)} Review Stages synchronisiert")
            
        except Exception as e:
            logger.error(f"Fehler beim Sync Review Stages: {e}")
        
        return stages
    
    def get_application_history(self, application_id: str) -> Dict:
        """Vollständige Historie eines Antrags"""
        stages = self.tracker.get_application_history(application_id)
        
        history = {
            "application_id": application_id,
            "total_stages": len(stages),
            "stages": []
        }
        
        for stage in stages:
            history["stages"].append({
                "stage_number": stage.stage_number,
                "date": stage.stage_date.isoformat(),
                "body_id": stage.body_id,
                "decision": stage.decision.value if stage.decision else None,
                "decision_text": stage.decision_text,
                "forwarded_to": stage.forwarded_to_body_id
            })
        
        return history


def main():
    """CLI Entry Point für Review Stage Sync"""
    import sys
    import json
    
    logging.basicConfig(level=logging.INFO)
    
    if len(sys.argv) < 3:
        print("Usage: python review_stage_tracker.py <application_id> <paper_id>")
        sys.exit(1)
    
    application_id = sys.argv[1]
    paper_id = sys.argv[2]
    
    # Mock DB
    db = None
    tracker = ReviewStageTracker(db)
    
    stages = tracker.sync_review_stages(application_id, paper_id)
    
    print(json.dumps({
        "application_id": application_id,
        "stages_synced": len(stages),
        "stages": [
            {
                "number": s.stage_number,
                "date": s.stage_date.isoformat(),
                "decision": s.decision.value if s.decision else None
            }
            for s in stages
        ]
    }, indent=2))
    
    return 0


if __name__ == "__main__":
    exit(main())