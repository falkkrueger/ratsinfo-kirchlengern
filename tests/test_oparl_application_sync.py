"""Tests für OParl Application Sync"""

import pytest
from datetime import datetime
from src.oparl_application_sync import OParlApplicationSync


class TestOParlApplicationSync:
    """Test suite für OParl Application Sync"""
    
    def setup_method(self):
        """Setup für jeden Test"""
        # Mock DB connection
        self.sync = OParlApplicationSync(None)
    
    def test_extract_originator_person(self):
        """Extraktion Person als Antragsteller"""
        paper = {
            "originator": [{"id": "person_123", "name": "Max Mustermann"}]
        }
        
        app_type, app_id, name = self.sync.extract_originator(paper)
        
        assert app_type == "person"
        assert name == "Max Mustermann"
    
    def test_extract_originator_organization(self):
        """Extraktion Organisation als Antragsteller"""
        paper = {
            "originator": [{"name": "SPD Fraktion"}]
        }
        
        app_type, app_id, name = self.sync.extract_originator(paper)
        
        assert app_type == "organization"
        assert name == "SPD Fraktion"
    
    def test_generate_reference_number_spd(self):
        """Referenznummer für SPD-Antrag"""
        date = datetime(2024, 6, 15)
        
        ref = self.sync.generate_reference_number("SPD Fraktion", date)
        
        assert ref.startswith("SPD-2024-")
    
    def test_generate_reference_number_cdu(self):
        """Referenznummer für CDU-Antrag"""
        date = datetime(2024, 6, 15)
        
        ref = self.sync.generate_reference_number("CDU Fraktion", date)
        
        assert ref.startswith("CDU-2024-")
    
    def test_map_oparl_to_application(self):
        """Konvertierung Paper zu Application"""
        paper = {
            "id": "https://.../paper/123",
            "name": "Test Antrag",
            "date": "2024-06-15",
            "originator": [{"name": "SPD Fraktion"}]
        }
        
        app = self.sync.map_oparl_to_application(paper, "body_001")
        
        assert app.title == "Test Antrag"
        assert app.applicant_type == "organization"
        assert app.submitting_body_id == "body_001"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])