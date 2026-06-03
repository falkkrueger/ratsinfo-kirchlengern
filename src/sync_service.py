"""
Ratsinfo Sync Service
Synchronisiert Daten von OParl API zu PostgreSQL
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import logging
from datetime import datetime
from typing import Optional, List, Dict, Any, TYPE_CHECKING
import json
import re

from oparl_client.client import OParlClient

if TYPE_CHECKING:
    from database.connection import DatabaseConnection

HAS_DB = False
DatabaseConnection = type(None)  # Type hint fallback

try:
    from database.models import (
        Body, Meeting, AgendaItem, Paper, File, 
        Organization, Person, LegislativeTerm, SyncStatus
    )
    from database.connection import DatabaseConnection as RealDBConnection
    DatabaseConnection = RealDBConnection
    HAS_DB = True
except ImportError as e:
    logger = logging.getLogger(__name__)
    logger.debug(f"Database module not available: {e}")


# Logging configuration
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class RatsinfoSync:
    """
    Synchronisationsservice für Ratsinfo-Daten
    """
    
    def __init__(self, db=None):
        self.client = OParlClient()
        self.db = db
        self.stats = {
            'created': 0,
            'updated': 0,
            'errors': 0
        }
    
    def get_sync_status(self) -> Dict[str, Any]:
        """Gibt aktuellen Sync-Status zurück"""
        system = self.client.get_system()
        body = self.client.get_body()
        stats = {
            'system_name': system.get('name'),
            'oparl_version': system.get('oparlVersion'),
            'bodies_count': len(body),
            'timestamp': datetime.now().isoformat()
        }
        
        if body:
            meetings = self.client.get_meetings(body_id='1')
            papers = self.client.get_papers(body_id='1')
            files = self.client.get_files(body_id='1')
            orgs = self.client.get_organizations(body_id='1')
            
            stats.update({
                'meetings_total': meetings.get('pagination', {}).get('totalElements', 0),
                'papers_total': papers.get('pagination', {}).get('totalElements', 0),
                'files_total': files.get('pagination', {}).get('totalElements', 0),
                'organizations_total': orgs.get('pagination', {}).get('totalElements', 0)
            })
        
        return stats
    
    def sync_system_info(self) -> Dict[str, Any]:
        """Synchronisiert System-Informationen"""
        logger.info("Syncing system info...")
        system_info = self.client.get_system()
        
        # Body count ermitteln
        bodies = self.client.get_body()
        system_info['body_count'] = len(bodies)
        
        logger.info(f"  ✓ System: {system_info.get('name')}")
        logger.info(f"  ✓ Found {len(bodies)} body(s)")
        
        return system_info
    
    def sync_bodies(self) -> List[Dict[str, Any]]:
        """Synchronisiert Körperschaften"""
        logger.info("Syncing bodies...")
        bodies = self.client.get_body()
        
        for body in bodies:
            logger.info(f"  ✓ Body: {body.get('name')}")
        
        return bodies
    
    def sync_meetings(self, body_id: str = '1') -> Dict[str, int]:
        """Synchronisiert Sitzungen mit Pagination"""
        logger.info(f"Syncing meetings for body {body_id}...")
        
        stats = {'fetched': 0, 'errors': 0}
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            try:
                result = self.client.get_meetings(body_id, page=page)
                meetings = result.get('data', [])
                pagination = result.get('pagination', {})
                
                stats['fetched'] += len(meetings)
                total_pages = pagination.get('totalPages', 1)
                
                if page == 1:
                    logger.info(f"  Total: {pagination.get('totalElements', '?')} meetings, {total_pages} pages")
                
                logger.debug(f"  Page {page}/{total_pages}: {len(meetings)} meetings")
                page += 1
                
            except Exception as e:
                logger.error(f"Error fetching page {page}: {e}")
                stats['errors'] += 1
                break
        
        logger.info(f"  ✓ Fetched {stats['fetched']} meetings")
        return stats
    
    def sync_papers(self, body_id: str = '1') -> Dict[str, int]:
        """Synchronisiert Drucksachen"""
        logger.info(f"Syncing papers for body {body_id}...")
        
        stats = {'fetched': 0, 'errors': 0}
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            try:
                result = self.client.get_papers(body_id, page=page)
                papers = result.get('data', [])
                pagination = result.get('pagination', {})
                
                stats['fetched'] += len(papers)
                total_pages = pagination.get('totalPages', 1)
                
                if page == 1:
                    logger.info(f"  Total: {pagination.get('totalElements', '?')} papers, {total_pages} pages")
                
                logger.debug(f"  Page {page}/{total_pages}: {len(papers)} papers")
                page += 1
                
            except Exception as e:
                logger.error(f"Error fetching page {page}: {e}")
                stats['errors'] += 1
                break
        
        logger.info(f"  ✓ Fetched {stats['fetched']} papers")
        return stats
    
    def sync_files(self, body_id: str = '1') -> Dict[str, int]:
        """Synchronisiert Dateien"""
        logger.info(f"Syncing files for body {body_id}...")
        
        stats = {'fetched': 0, 'errors': 0}
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            try:
                result = self.client.get_files(body_id, page=page)
                files = result.get('data', [])
                pagination = result.get('pagination', {})
                
                stats['fetched'] += len(files)
                total_pages = pagination.get('totalPages', 1)
                
                if page == 1:
                    logger.info(f"  Total: {pagination.get('totalElements', '?')} files, {total_pages} pages")
                
                logger.debug(f"  Page {page}/{total_pages}: {len(files)} files")
                page += 1
                
            except Exception as e:
                logger.error(f"Error fetching page {page}: {e}")
                stats['errors'] += 1
                break
        
        logger.info(f"  ✓ Fetched {stats['fetched']} files")
        return stats
    
    def sync_organizations(self, body_id: str = '1') -> Dict[str, int]:
        """Synchronisiert Gremien/Organisationen"""
        logger.info(f"Syncing organizations for body {body_id}...")
        
        stats = {'fetched': 0, 'errors': 0}
        
        page = 1
        total_pages = 1
        
        while page <= total_pages:
            try:
                result = self.client.get_organizations(body_id, page=page)
                orgs = result.get('data', [])
                pagination = result.get('pagination', {})
                
                stats['fetched'] += len(orgs)
                total_pages = pagination.get('totalPages', 1)
                
                if page == 1:
                    logger.info(f"  Total: {pagination.get('totalElements', '?')} organizations")
                
                for org in orgs:
                    logger.debug(f"    - {org.get('name')} ({org.get('classification')})")
                
                page += 1
                
            except Exception as e:
                logger.error(f"Error: {e}")
                stats['errors'] += 1
                break
        
        logger.info(f"  ✓ Fetched {stats['fetched']} organizations")
        return stats
    
    def sync_all(self, body_id: str = '1') -> Dict[str, Any]:
        """
        Führt vollständige Synchronisation durch
        """
        logger.info("=" * 60)
        logger.info("Starting full sync")
        logger.info("=" * 60)
        
        start_time = datetime.now()
        
        # System Info
        system_info = self.sync_system_info()
        
        # Bodies
        bodies = self.sync_bodies()
        
        # Organizations
        org_stats = self.sync_organizations(body_id)
        
        # Meetings
        meeting_stats = self.sync_meetings(body_id)
        
        # Papers
        paper_stats = self.sync_papers(body_id)
        
        # Files
        file_stats = self.sync_files(body_id)
        
        duration = (datetime.now() - start_time).total_seconds()
        
        summary = {
            'duration_seconds': duration,
            'system': system_info,
            'bodies': len(bodies),
            'organizations': org_stats['fetched'],
            'meetings': meeting_stats['fetched'],
            'papers': paper_stats['fetched'],
            'files': file_stats['fetched'],
            'total_fetched': org_stats['fetched'] + meeting_stats['fetched'] + paper_stats['fetched'] + file_stats['fetched'],
            'errors': org_stats['errors'] + meeting_stats['errors'] + paper_stats['errors'] + file_stats['errors']
        }
        
        logger.info("=" * 60)
        logger.info("Sync complete!")
        logger.info(f"Duration: {duration:.1f}s")
        logger.info(f"Total fetched: {summary['total_fetched']}")
        logger.info(f"Errors: {summary['errors']}")
        logger.info("=" * 60)
        
        return summary


def main():
    """CLI Entry Point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Ratsinfo OParl Sync Service')
    parser.add_argument('--command', choices=['status', 'sync', 'test'], default='status',
                       help='Command to execute')
    parser.add_argument('--body', default='1', help='Body ID (default: 1)')
    parser.add_argument('--verbose', '-v', action='store_true', help='Verbose output')
    
    args = parser.parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    sync = RatsinfoSync()
    
    if args.command == 'status':
        print("\n📊 Ratsinfo Sync Status\n")
        status = sync.get_sync_status()
        print(f"System:      {status.get('system_name')}")
        print(f"OParl:       {status.get('oparl_version')}")
        print(f"Bodies:      {status.get('bodies_count')}")
        print(f"Meetings:    {status.get('meetings_total', 'N/A')}")
        print(f"Papers:      {status.get('papers_total', 'N/A')}")
        print(f"Files:       {status.get('files_total', 'N/A')}")
        print(f"Organizations: {status.get('organizations_total', 'N/A')}")
        print(f"Timestamp:   {status.get('timestamp')}")
        
    elif args.command == 'sync':
        summary = sync.sync_all(args.body)
        
        print("\n📊 Sync Summary:")
        print(f"Duration:     {summary['duration_seconds']:.1f}s")
        print(f"Organizations: {summary['organizations']}")
        print(f"Meetings:     {summary['meetings']}")
        print(f"Papers:       {summary['papers']}")
        print(f"Files:        {summary['files']}")
        print(f"Total:        {summary['total_fetched']}")
        print(f"Errors:       {summary['errors']}")
        
    elif args.command == 'test':
        print("\n🧪 Running connection test...")
        from oparl_client.client import test_connection
        success = test_connection()
        sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
