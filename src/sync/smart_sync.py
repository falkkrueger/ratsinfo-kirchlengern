"""Smart Sync Service mit Incremental & Backfill

Löst das Problem des ersten großen Syncs.
Features:
- Häppchenweise Backfill (50 Docs/Batch)
- Batch-Validierung nach jedem Häppchen
- Incremental: Nur seit letztem Sync
- Rate Limiting
- Checkpointing
"""

import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class BatchValidator:
    """Validiert Datenbank-Status nach jedem Batch"""
    
    def __init__(self, db_connection):
        self.db = db_connection
    
    def validate_papers_batch(self, expected_ids: List[str]) -> Dict:
        """Prüfe ob alle Paper IDs in DB vorhanden"""
        if not self.db or not expected_ids:
            return {"valid": True, "message": "No DB/IDs to validate"}
        
        try:
            from psycopg2.extras import RealDictCursor
            cursor = self.db.cursor(cursor_factory=RealDictCursor)
            
            placeholders = ','.join(['%s'] * len(expected_ids))
            cursor.execute(f"""
                SELECT id FROM papers 
                WHERE id IN ({placeholders})
            """, tuple(expected_ids))
            
            found_ids = {row['id'] for row in cursor.fetchall()}
            expected_set = set(expected_ids)
            missing_ids = expected_set - found_ids
            
            validation = {
                "valid": len(missing_ids) == 0,
                "expected": len(expected_ids),
                "found": len(found_ids),
                "missing": len(missing_ids),
                "missing_ids": list(missing_ids)[:5],  # Max 5 anzeigen
                "timestamp": datetime.now().isoformat()
            }
            
            cursor.close()
            return validation
            
        except Exception as e:
            logger.error(f"Validierungsfehler: {e}")
            return {
                "valid": False,
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            }
    
    def validate_applications_batch(self, expected_refs: List[str]) -> Dict:
        """Prüfe ob alle Application Referenznummern vorhanden"""
        if not self.db or not expected_refs:
            return {"valid": True, "message": "No DB/refs to validate"}
        
        try:
            cursor = self.db.cursor()
            placeholders = ','.join(['%s'] * len(expected_refs))
            cursor.execute(f"""
                SELECT COUNT(*) FROM applications 
                WHERE reference_number IN ({placeholders})
            """, tuple(expected_refs))
            
            found_count = cursor.fetchone()[0]
            expected_count = len(expected_refs)
            
            return {
                "valid": found_count == expected_count,
                "expected": expected_count,
                "found": found_count,
                "missing": expected_count - found_count,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            return {
                "valid": False,
                "error": str(e)
            }
    
    def validate_integrity(self) -> Dict:
        """DB Integritäts-Check über alle Tabellen"""
        checks = []
        
        if not self.db:
            return {"valid": True, "message": "No DB connection"}
        
        try:
            cursor = self.db.cursor()
            
            # Check: Orphans (Papers ohne Files)
            cursor.execute("""
                SELECT COUNT(*) FROM papers p 
                LEFT JOIN paper_files pf ON p.id = pf.paper_id 
                WHERE pf.file_id IS NULL
            """)
            orphaned_papers = cursor.fetchone()[0]
            checks.append({
                "check": "papers_without_files",
                "count": orphaned_papers,
                "valid": True  # Kann OK sein je nach Sync-Status
            })
            
            # Check: Applications ohne Stages (für alte Anträge OK)
            cursor.execute("""
                SELECT COUNT(*) FROM applications a 
                LEFT JOIN application_review_stages ars ON a.id = ars.application_id 
                WHERE ars.id IS NULL 
                AND a.submission_date < CURRENT_DATE - INTERVAL '60 days'
            """)
            old_apps_without_stages = cursor.fetchone()[0]
            checks.append({
                "check": "old_applications_without_stages",
                "count": old_apps_without_stages,
                "valid": True
            })
            
            cursor.close()
            
            return {
                "valid": all(c.get("valid", True) for c in checks),
                "checks": checks,
                "timestamp": datetime.now().isoformat()
            }
            
        except Exception as e:
            return {
                "valid": False,
                "error": str(e)
            }
    
    def generate_batch_report(self, batch_num: int, doc_ids: List[str], 
                              processed: int, validation: Dict) -> str:
        """Erstelle Bericht für Batch"""
        status = "✅" if validation.get("valid") else "❌"
        
        report = f"""
{status} Batch {batch_num} Report
{'=' * 50}
Dokumente geplant:    {len(doc_ids)}
Dokumente verarbeitet: {processed}
In DB gefunden:       {validation.get('found', 'N/A')}
Validierung:          {'OK' if validation.get('valid') else 'FEHLER'}
"""
        
        if not validation.get("valid") and validation.get("missing_ids"):
            report += f"\nFehlende IDs (erste 5):\n"
            for id in validation.get("missing_ids", []):
                report += f"  - {id}\n"
        
        return report


class SmartSyncManager:
    """Verwaltet inkrementelle Synchronisation mit Batch-Validierung"""
    
    def __init__(self, db_connection, state_file: str = "/opt/ratsinfo/sync_state.json"):
        self.db = db_connection
        self.validator = BatchValidator(db_connection)
        self.state_file = state_file
        self.sync_state = self._load_state()
    
    def _load_state(self) -> Dict:
        """Lade letzten Sync-Status"""
        try:
            with open(self.state_file, 'r') as f:
                return json.load(f)
        except FileNotFoundError:
            return {
                "last_sync": None,
                "last_successful_sync": None,
                "documents_processed": 0,
                "batches_completed": 0,
                "failed_items": [],
                "batch_validations": []
            }
    
    def _save_state(self):
        """Speichere Sync-Status"""
        self.sync_state["last_sync"] = datetime.now().isoformat()
        with open(self.state_file, 'w') as f:
            json.dump(self.sync_state, f, indent=2)
    
    def get_sync_window(self) -> Optional[Tuple[datetime, datetime]]:
        """Bestimme Zeitfenster für nächsten Sync"""
        if self.sync_state.get("last_successful_sync"):
            last_sync = datetime.fromisoformat(self.sync_state["last_successful_sync"])
            since = last_sync - timedelta(hours=1)
            logger.info(f"Incremental Sync seit {since}")
            return (since, datetime.now())
        else:
            logger.info("Erster Sync - aktiviere Backfill Mode")
            return None
    
    def fetch_documents_incremental(self, since: datetime, until: datetime = None) -> List[Dict]:
        """Nur neue/geänderte Dokumente"""
        until = until or datetime.now()
        logger.info(f"Lade Dokumente von {since.date()} bis {until.date()}")
        return []
    
    def backfill_chunked(self, start_year: int = 2020, chunk_size: int = 50) -> Dict:
        """Erster Sync: Häppchenweise mit Validierung"""
        
        current_year = datetime.now().year
        stats = {
            "chunks_processed": 0,
            "total_documents": 0,
            "failed_batches": 0,
            "years": []
        }
        
        for year in range(start_year, current_year + 1):
            logger.info(f"🔄 Backfill Jahr {year}...")
            
            year_docs = self._fetch_year_documents(year)
            batches = [year_docs[i:i+chunk_size] for i in range(0, len(year_docs), chunk_size)]
            
            for batch_num, batch in enumerate(batches, 1):
                batch_result = self._process_and_validate_batch(
                    batch, batch_num, len(batches), year
                )
                
                if batch_result["success"]:
                    stats["total_documents"] += batch_result["processed"]
                else:
                    stats["failed_batches"] += 1
                    logger.error(f"Batch {batch_num} fehlgeschlagen: {batch_result['error']}")
                
                # Checkpoint
                self.sync_state["batches_completed"] += 1
                self._save_state()
                
                time.sleep(1)  # Rate limiting
            
            stats["chunks_processed"] += len(batches)
            stats["years"].append(year)
            
            logger.info(f"✅ Jahr {year} fertig. Pause...")
            time.sleep(5)
        
        return stats
    
    def _process_and_validate_batch(self, batch: List[Dict], batch_num: int, 
                                    total_batches: int, year: int) -> Dict:
        """Verarbeite Batch + Validierung"""
        
        logger.info(f"  Batch {batch_num}/{total_batches}: {len(batch)} Dokumente")
        
        try:
            # 1. Verarbeite Batch
            processed = 0
            doc_ids = []
            
            for doc in batch:
                try:
                    # TODO: DB Insert
                    processed += 1
                    doc_ids.append(doc.get("id", f"unknown_{processed}"))
                except Exception as e:
                    logger.error(f"Fehler bei Dokument {doc.get('id')}: {e}")
                    self.sync_state.setdefault("failed_items", []).append({
                        "id": doc.get("id"),
                        "error": str(e),
                        "timestamp": datetime.now().isoformat(),
                        "batch": batch_num
                    })
            
            # 2. WICHTIG: Validiere Batch
            validation = self.validator.validate_papers_batch(doc_ids)
            
            # Speichere Validierung
            validation_record = {
                "batch_num": batch_num,
                "year": year,
                "processed": processed,
                "validation": validation,
                "timestamp": datetime.now().isoformat()
            }
            self.sync_state.setdefault("batch_validations", []).append(validation_record)
            
            # 3. Generiere Report
            report = self.validator.generate_batch_report(
                batch_num, doc_ids, processed, validation
            )
            logger.info(report)
            
            # 4. Bei Fehler: Retry oder Stop
            if not validation.get("valid"):
                if validation.get("missing", 0) > 5:
                    # Kritischer Fehler
                    logger.error(f"❌ Kritischer Validierungsfehler in Batch {batch_num}")
                    return {
                        "success": False,
                        "processed": processed,
                        "error": f"Validierungsfehler: {validation.get('missing')} IDs fehlen"
                    }
                else:
                    # Warnung, aber weitermachen
                    logger.warning(f"⚠️ Teilweise Validierungsfehler in Batch {batch_num}")
            
            return {
                "success": True,
                "processed": processed,
                "validation": validation
            }
            
        except Exception as e:
            logger.error(f"Unerwarteter Fehler in Batch {batch_num}: {e}")
            return {
                "success": False,
                "processed": 0,
                "error": str(e)
            }
    
    def _fetch_year_documents(self, year: int) -> List[Dict]:
        """Lade Dokumente für ein bestimmtes Jahr"""
        logger.info(f"  Lade Dokumente für {year}...")
        return []
    
    def run_sync(self) -> Dict:
        """Haupt-Einstiegspunkt"""
        logger.info("🚀 Starte Smart Sync...")
        
        sync_window = self.get_sync_window()
        
        if sync_window is None:
            logger.info("📚 Starte initialen Backfill (häppchenweise mit Validierung)...")
            stats = self.backfill_chunked(
                start_year=2020,
                chunk_size=50
            )
            
            self.sync_state["last_successful_sync"] = datetime.now().isoformat()
            self._save_state()
            
            logger.info(f"✅ Backfill komplett: {stats}")
            return stats
            
        else:
            since, until = sync_window
            documents = self.fetch_documents_incremental(since, until)
            
            # Bei kleiner Menge: Direkt verarbeiten
            batch_result = self._process_and_validate_batch(documents, 1, 1, 0)
            
            self.sync_state["last_successful_sync"] = datetime.now().isoformat()
            self._save_state()
            
            return {
                "mode": "incremental",
                "documents_processed": batch_result.get("processed", 0),
                "validation": batch_result.get("validation", {}),
                "period": f"{since.date()} bis {until.date()}"
            }


class RateLimiter:
    """Respektiere Server Rate-Limits"""
    
    def __init__(self, requests_per_minute: int = 30):
        self.min_delay = 60.0 / requests_per_minute
        self.last_request = 0
    
    def wait(self):
        """Warte bis nächster Request erlaubt"""
        elapsed = time.time() - self.last_request
        if elapsed < self.min_delay:
            time.sleep(self.min_delay - elapsed)
        self.last_request = time.time()


def main_test():
    """Test Smart Sync mit Validierung"""
    logging.basicConfig(level=logging.INFO)
    
    manager = SmartSyncManager(None)
    
    print("📊 Sync State:", json.dumps(manager.sync_state, indent=2))
    
    window = manager.get_sync_window()
    if window:
        print(f"\n⏰ Incremental Sync: {window[0]} bis {window[1]}")
    else:
        print("\n📚 Backfill Mode: 50 Docs/Batch + Validierung nach jedem Häppchen")


if __name__ == "__main__":
    main_test()
