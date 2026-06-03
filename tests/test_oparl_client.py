"""
Tests für den OParl Client
Run: python3 tests/test_oparl_client.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

import requests
from oparl_client.client import OParlClient, OParlConfig, test_connection


def test_default_config():
    """Test für OParlConfig Default-Werte"""
    config = OParlConfig()
    assert config.base_url == "https://kirchlengern.ratsinfomanagement.net/webservice/oparl/v1.1"
    assert config.timeout == 30
    assert config.verify_ssl is True
    print("✓ test_default_config passed")


def test_custom_config():
    """Test für OParlConfig Custom-Werte"""
    config = OParlConfig(
        base_url="https://custom.example.com/oparl",
        timeout=60,
        verify_ssl=False
    )
    assert config.base_url == "https://custom.example.com/oparl"
    assert config.timeout == 60
    assert config.verify_ssl is False
    print("✓ test_custom_config passed")


def test_client_initialization():
    """Test für OParlClient Initialisierung"""
    client = OParlClient()
    assert client.config is not None
    print("✓ test_client_initialization passed")


def test_get_system():
    """Testet die System-Abfrage"""
    client = OParlClient()
    system = client.get_system()
    
    assert 'name' in system
    assert 'oparlVersion' in system
    print(f"✓ test_get_system passed - System: {system.get('name')}")
    return system


def test_get_body():
    """Testet die Body-Abfrage (singular!)"""
    client = OParlClient()
    bodies = client.get_body()
    
    assert isinstance(bodies, list)
    assert len(bodies) > 0
    print(f"✓ test_get_body passed - Found {len(bodies)} body(s)")
    
    for body in bodies:
        print(f"  - {body.get('name')} (ID: {body.get('id', body.get('@id', 'n/a'))})")
    
    return bodies


def test_get_meetings():
    """Testet die Meetings-Abfrage mit Pagination"""
    client = OParlClient()
    
    # Meetings für Body 1 laden
    result = client.get_meetings(body_id='1')
    
    assert 'data' in result
    assert 'pagination' in result
    
    meetings = result.get('data', [])
    pagination = result.get('pagination', {})
    
    print(f"✓ test_get_meetings passed - Found {pagination.get('totalElements', '?')} meetings (page 1/{pagination.get('totalPages', 1)})")
    
    for meeting in meetings[:3]:
        name = meeting.get('name', '').strip() or '(kein Titel)'
        print(f"  - {name} ({meeting.get('start', 'unknown')})")
    
    return meetings


def test_get_papers():
    """Testet die Papers-Abfrage"""
    client = OParlClient()
    
    result = client.get_papers(body_id='1')
    papers = result.get('data', [])
    pagination = result.get('pagination', {})
    
    print(f"✓ test_get_papers passed - Found {pagination.get('totalElements', '?')} papers (page 1/{pagination.get('totalPages', 1)})")
    
    for paper in papers[:3]:
        print(f"  - [{paper.get('reference', 'n/a')}] {paper.get('name', 'unnamed')[:50]}...")
    
    return papers


def test_get_files():
    """Testet die Files-Abfrage"""
    client = OParlClient()
    
    result = client.get_files(body_id='1')
    files = result.get('data', [])
    pagination = result.get('pagination', {})
    
    print(f"✓ test_get_files passed - Found {pagination.get('totalElements', '?')} files (page 1/{pagination.get('totalPages', 1)})")
    
    for f in files[:3]:
        print(f"  - {f.get('name', 'unnamed')} ({f.get('mimeType', 'n/a')})")
    
    return files


def test_get_organizations():
    """Testet die Organizations-Abfrage"""
    client = OParlClient()
    
    result = client.get_organizations(body_id='1')
    orgs = result.get('data', [])
    pagination = result.get('pagination', {})
    
    print(f"✓ test_get_organizations passed - Found {pagination.get('totalElements', '?')} organizations (page 1/{pagination.get('totalPages', 1)})")
    
    for org in orgs[:5]:
        print(f"  - {org.get('name', 'unnamed')} ({org.get('classification', 'n/a')})")
    
    return orgs


def run_all_tests():
    """Führt alle Tests aus"""
    print("\n🧪 Testing OParlClient\n")
    print("=" * 60)
    
    tests = [
        ("Configuration Tests", [
            test_default_config,
            test_custom_config,
            test_client_initialization,
        ]),
        ("API Tests", [
            test_get_system,
            test_get_body,
            test_get_meetings,
            test_get_papers,
            test_get_files,
            test_get_organizations,
        ]),
    ]
    
    results = []
    
    for group_name, test_funcs in tests:
        print(f"\n{group_name}")
        print("-" * 60)
        
        for test_func in test_funcs:
            try:
                test_func()
                results.append((test_func.__name__, True, None))
            except Exception as e:
                results.append((test_func.__name__, False, str(e)))
                print(f"  ❌ {test_func.__name__} FAILED: {e}")
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    passed = sum(1 for _, status, _ in results if status)
    failed = len(results) - passed
    
    for name, status, error in results:
        status_icon = "✅" if status else "❌"
        print(f"{status_icon} {name}")
        if error:
            print(f"   Error: {error}")
    
    print(f"\n{passed}/{len(results)} tests passed")
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
