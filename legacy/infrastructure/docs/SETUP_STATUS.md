# Setup Status - Phase 1: LXC ctRatsinfoSync

## Erledigt ✅

### 1. Repository Setup
- **Ort:** `/tmp/ratsinfo-dev/` (geklont aus GitHub)
- **Branch:** main
- **Commit:** c858934

### 2. Erstellte Dateien
Alle Dateien im Repository unter `infrastructure/`:

```
infrastructure/
├── README.md                         # Dokumentation
├── docs/
│   └── SETUP_STATUS.md              # Diese Datei
├── scripts/
│   └── setup_lxc_ubuntu2404.sh     # Setup-Script (ausführbar)
└── ansible/
    ├── inventory.yml               # Ansible Inventory
    └── lxc_setup.yml             # Ansible Playbook
```

### 3. Committed und Pushed
Alle Änderungen wurden erfolgreich gepusht:
- Remote: github.com:falkkrueger/ratsinfo-kirchlengern.git
- Commit: feat(infra): Add LXC ctRatsinfoSync setup (VMID 125)

## Offen / Blockiert ⏳

### 1. LXC Container Erstellung
**Status:** BLOCKIERT - Proxmox nicht erreichbar  
**Host:** proxleno (192.168.5.10)  

Hochverfügbare Hosts im Subnetz:
- 192.168.5.3 (responsive)
- 192.168.5.4-9 (responsive)
- 192.168.5.16 (responsive)

Der ursprüngliche Host 192.168.5.10 antwortet nicht.

**Mögliche Alternativen:**
1. Überprüfen, ob proxleno eine andere IP hat
2. Prüfen über Proxmox-Web-UI (wenn anderer Pfad)
3. Via physischen Zugang oder alternativem Netzwerk

### 2. GitHub Issue #17 Update
**Status:** BLOCKIERT - Kein GitHub Token gefunden  

Der Token sollte unter `~/.hermes/secrets/github/token` vorhanden sein.

**Manueller Update-Text:**
```
## Phase 1 Update

### Erledigt
- [x] Repository konfiguriert
- [x] Setup-Scripts erstellt:
  - `setup_lxc_ubuntu2404.sh` - Haupt-Setup-Script
  - `ansible/inventory.yml` - Host-Konfiguration
  - `ansible/lxc_setup.yml` - Automatisiertes Playbook
- [x] Dokumentation erstellt in `infrastructure/README.md`

### Ausstehend (blockiert)
- [ ] LXC Container auf proxleno erstellen (VMID 125)
  - Blocker: Proxmox nicht erreichbar
- [ ] PBS Backup vor Durchführung
- [ ] Setup im Container ausführen
- [ ] Verifikation der Installation (PostgreSQL, Python, Tesseract)

### Nächste Schritte
1. Proxmox-Host verifizieren/erreichbar machen
2. LXC-Template herunterladen: `ubuntu-24.04-standard_24.04-1_amd64.tar.gz`
3. Setup-Script ausführen: `./infrastructure/scripts/setup_lxc_ubuntu2404.sh`
4. Nach erfolgreicher Erstellung: Phase 2 beginnen (Sync-Implementation)
```

## Technische Details

### Geplante Container-Konfiguration
| Parameter | Wert |
|-----------|------|
| VMID | 125 |
| Name | ctRatsinfoSync |
| Host | proxleno |
| OS | Ubuntu 24.04 LTS |
| CPU | 2 Cores |
| RAM | 2048 MB |
| Swap | 512 MB |
| Storage | 20 GB (local-zfs) |
| Network | vmbr0, DHCP |

### Geplante Software-Installation
1. **PostgreSQL 16** - Mit pg_trgm und postgis Extensions
2. **Python 3.12** - Mit pip, venv, dev-packages
3. **Tesseract OCR** - Mit deutschem Sprachmodell
4. **Tools** - Git, curl, build-essential, libpq-dev

### Datenbank-Setup
- DB: `ratsinfo`
- User: `ratsinfo`
- Passwort: `ratsinfo` (in Produktion ändern!)
- Extensions: pg_trgm, postgis

## Rollback-Plan
Vor jeder Änderung:
```bash
vzdump 125 --storage pbs-backup --mode snapshot
```

## Verifikation nach Setup
```bash
# Container-Status
pct status 125

# Container-Informationen
pct config 125
top

# Get-IP
pct exec 125 -- ip addr show eth0

# Software-Versionen
pct exec 125 -- tesseract --version
pct exec 125 -- python3.12 --version
pct exec 125 -- psql --version
pct exec 125 -- su - postgres -c "psql -c 'SELECT version();'"
```

---
**Letzte Aktualisierung:** 2024-03-03 (Dev-Backend Subagent)
**Sprint:** Sprint 1, Phase 1
**Story Points:** 3 (2 erledigt, 1 blockiert)
