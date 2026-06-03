# Ratsinfo-Kirchlengern Infrastructure

## LXC Container Konfiguration

### ctRatsinfoSync (VMID 125)

**Host:** proxleno (192.168.5.10)  
**Betriebssystem:** Ubuntu 24.04 LTS (noble)  
**Zweck:** Backend-Synchronisation und OCR-Verarbeitung

#### Hardware-Konfiguration
- **CPUs:** 2 Cores
- **RAM:** 2048 MB
- **Swap:** 512 MB
- **Storage:** 20 GB (local-zfs)
- **Network:** vmbr0 (DHCP)

#### Installierte Software
- **PostgreSQL 16** - Hauptdatenbank
  - postgresql-16
  - postgresql-client-16
  - postgresql-contrib-16
  - postgis (GIS-Erweiterung)
- **Python 3.12** - Laufzeitumgebung
  - python3.12
  - python3.12-venv
  - python3-pip
  - build-essential
  - libpq-dev (PostgreSQL-Adapter)
- **Tesseract OCR** - Texterkennung
  - tesseract-ocr
  - tesseract-ocr-deu (Deutsches Sprachmodell)
  - libtesseract-dev
  - poppler-utils
  - libpoppler-dev
- **Sonstige Tools**
  - git
  - curl
  - libmagic1 (Dateityp-Erkennung)

#### Datenbank-Konfiguration
- **Database:** ratsinfo
- **User:** ratsinfo
- **Password:** ratsinfo
- **Extensions:**
  - pg_trgm (Trigram-Suche)
  - postgis (Geodaten)

#### Setup durchführen
```bash
# Mit proxleno verbinden
ssh root@192.168.5.10

# LXC Template herunterladen (falls nicht vorhanden)
pveam update
pveam download local ubuntu-24.04-standard_24.04-1_amd64.tar.gz

# Setup-Script ausführen
cd /tmp/ratsinfo-dev/infrastructure/scripts
./setup_lxc_ubuntu2404.sh
```

#### PBS Backup
Vor Änderungen sollte ein Backup erstellt werden:
```bash
vzdump 125 --storage pbs-backup --mode snapshot
```

#### Netzwerk-Konfiguration
Der Container erhält eine IP via DHCP. Für statische Konfiguration:
```bash
pct set 125 --ipconfig0 ip=192.168.5.125/24,gw=192.168.5.1
```

#### Zugriff auf Container
```bash
# Via pct exec
pct exec 125 -- bash

# Via SSH (nach Key-Setup)
ssh ratsinfo@<container-ip>
```

