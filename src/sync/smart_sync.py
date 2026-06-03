"""Smart Sync Service mit Incremental & Backfill

Löst das Problem des ersten großen Syncs.
"""

import json
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class SmartSyncManager:
    """Verwaltet inkrementelle Synchronisation"""
    
    def __init__(self, db_connection, state_file: str = "/opt/ratsinfo/sync_state.json"):
        self.db = db_connection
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
                "failed_items": []
            }
    
    def _save_state(self):
        """Speichere Sync-Status"""
        self.sync_state["last_sync"] = datetime.now().isoformat()
        with open(self.state_file, 'w') as f:
            json.dump(self.sync_state, f, indent=2)
    
    def get_sync_window(self) -> tuple:
        """Bestimme Zeitfenster für nächsten Sync"""
        if self.sync_state["last_successful_sync"]:
            # Incremental: Nur seit letztem Sync
            last_sync = datetime.fromisoformat(self.sync_state["last_successful_sync"])
            since = last_sync - timedelta(hours=1)  # 1h Puffer
            logger.info(f"Incremental Sync seit {since}")
            return (since, datetime.now())
        else:
            # First sync: Häppchenweise
            logger.info("Erster Sync - aktiviere Backfill Mode")
            return None  # Signal für Backfill
    
    def fetch_documents_incremental(self, since: datetime, until: datetime = None) -> List[Dict]:
        """Nur neue/geänderte Dokumente"""
        until = until or datetime.now()
        
        # OParl Filter: date >= since
        logger.info(f"Lade Dokumente von {since.date()} bis {until.date()}")
        
        # TODO: OParl Query mit Date Filter
        # /papers?created__gt=since
        
        return []  # Placeholder
    
    def backfill_chunked(self, start_year: int = 2020, chunk_size: int = 100) -> Dict:
        """Erster Sync: Häppchenweise von Jahr zu Jahr"""
        
        current_year = datetime.now().year
        stats = {
            "chunks_processed": 0,
            "total_documents": 0,
            "years": []
        }
        
        for year in range(start_year, current_year + 1):
            logger.info(f"🔄 Backfill Jahr {year}...")
            
            # Pro Jahr: Max chunk_size Dokumente pro Batch
            year_docs = self._fetch_year_documents(year)
            
            batches = [year_docs[i:i+chunk_size] for i in range(0, len(year_docs), chunk_size)]
            
            for batch_num, batch in enumerate(batches, 1):
                logger.info(f"  Batch {batch_num}/{len(batches)}: {len(batch)} Dokumente")
                
                # Verarbeite Batch
                processed = self._process_batch(batch)
                stats["total_documents"] += processed
                
                # Checkpoint nach jedem Batch
                self.sync_state["batches_completed"] += 1
                self._save_state()
                
                # Rate-Limiting: 1 Sekunde Pause
                time.sleep(1)
            
            stats["chunks_processed"] += len(batches)
            stats["years"].append(year)
            
            # Nach jedem Jahr: Pause
            logger.info(f"✅ Jahr {year} fertig. Pause...")
            time.sleep(5)
        
        return stats
    
    def _fetch_year_documents(self, year: int) -> List[Dict]:
        """Lade Dokumente für ein bestimmtes Jahr"""
        # TODO: Implementiere OParl Query mit Jahr-Filter
        # /papers?date__year=year
        logger.info(f"  Lade Dokumente für {year}...")
        return []  # Placeholder
    
    def _process_batch(self, documents: List[Dict]) -> int:
        """Verarbeite einen Batch"""
        processed = 0
        for doc in documents:
            try:
                # Speichere in DB
                # TODO: DB Insert
                processed += 1
            except Exception as e:
                logger.error(f"Fehler bei Dokument {doc.get('id')}: {e}")
                self.sync_state["failed_items"].append({
                    "id": doc.get("id"),
                    "error": str(e),
                    "timestamp": datetime.now().isoformat()
                })
        
        return processed
    
    def run_sync(self) -> Dict:
        """Haupt-Einstiegspunkt"""
        logger.info("🚀 Starte Smart Sync...")
        
        sync_window = self.get_sync_window()
        
        if sync_window is None:
            # Backfill Mode
            logger.info("📚 Starte initialen Backfill (häppchenweise)...")
            stats = self.backfill_chunked(
                start_year=2020,
                chunk_size=50  # Nur 50 Dokumente pro Batch
            )
            
            # Markiere als erfolgreich
            self.sync_state["last_successful_sync"] = datetime.now().isoformat()
            self._save_state()
            
            logger.info(f"✅ Backfill komplett: {stats}")
            return stats
            
        else:
            # Incremental Mode
            since, until = sync_window
            documents = self.fetch_documents_incremental(since, until)
            
            # Verarbeite (keine Batches nötig bei kleiner Menge)
            processed = self._process_batch(documents)
            
            self.sync_state["last_successful_sync"] = datetime.now().isoformat()
            self._save_state()
            
            result = {
                "mode": "incremental",
                "documents_processed": processed,
                "period": f"{since.date()} bis {until.date()}"
            }
            
            logger.info(f"✅ Incremental Sync: {processed} Dokumente")
            return result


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
    """Test Smart Sync"""
    logging.basicConfig(level=logging.INFO)
    
    manager = SmartSyncManager(None)
    
    # Zeige aktuellen Status
    print("📊 Sync State:", json.dumps(manager.sync_state, indent=2))
    
    # Zeige Sync Window
    window = manager.get_sync_window()
    if window:
        print(f"\n⏰ Incremental Sync: {window[0]} bis {window[1]}")
    else:
        print("\n📚 Backfill Mode: Häppchenweise von 2020 bis heute")


if __name__ == "__main__":
    main_test()