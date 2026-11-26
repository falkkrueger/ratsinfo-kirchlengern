#!/bin/bash
# LXC ctRatsinfoSync Setup Script für Ubuntu 24.04
# VMID: 125
# Host: proxleno
set -euo pipefail

LXC_HOST="${LXC_HOST:-192.168.5.10}"
VMID="${VMID:-125}"
CT_NAME="ctRatsinfoSync"
TEMPLATE="local:vztmpl/ubuntu-24.04-standard_24.04-1_amd64.tar.gz"
STORAGE="${STORAGE:-local-zfs}"
ROOTFS_SIZE="${ROOTFS_SIZE:-20G}"
MEMORY="${MEMORY:-2048}"
SWAP="${SWAP:-512}"
CPUS="${CPUS:-2}"
BRIDGE="${BRIDGE:-vmbr0}"
IP_CONFIG="${IP_CONFIG:-dhcp}"

echo "=== LXC ctRatsinfoSync Setup ==="

# Proxmox prüfen
echo "[1/7] Verbinde mit Proxmox..."
ssh root@$LXC_HOST "pveversion" || exit 1

# LXC Container erstellen
echo "[2/7] Erstelle LXC Container..."
ssh root@$LXC_HOST "pct create $VMID $TEMPLATE --hostname $CT_NAME --storage $STORAGE --rootfs $STORAGE:$ROOTFS_SIZE --memory $MEMORY --swap $SWAP --cores $CPUS --net0 name=eth0,bridge=$BRIDGE,ip=$IP_CONFIG --features nesting=1 --unprivileged 0 --onboot 1"

echo "[3/7] Starte Container..."
ssh root@$LXC_HOST "pct start $VMID"
sleep 3

echo "[4/7] Setup im Container läuft..."
ssh root@$LXC_HOST "pct exec $VMID -- bash -c '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq && apt-get upgrade -y -q
    apt-get install -y -q curl wget gnupg2 lsb-release ca-certificates
    
    # PostgreSQL 16
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/keyrings/postgresql-keyring.gpg
    echo "deb [signed-by=/usr/share/keyrings/postgresql-keyring.gpg] http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list
    apt-get update -qq
    apt-get install -y -q postgresql-16 postgresql-client-16 postgresql-contrib-16 postgis
    
    # Python 3.12
    apt-get install -y -q python3.12 python3.12-venv python3-pip python3-dev build-essential libpq-dev
    
    # Tesseract OCR
    apt-get install -y -q tesseract-ocr tesseract-ocr-deu libtesseract-dev poppler-utils libpoppler-dev libmagic1
    
    # PostgreSQL konfigurieren
    systemctl enable postgresql
    systemctl start postgresql
    
    su - postgres -c "psql -c \"CREATE USER ratsinfo WITH PASSWORD 'ratsinfo' CREATEDB;\""
    su - postgres -c "psql -c \"CREATE DATABASE ratsinfo OWNER ratsinfo;\""
    su - postgres -c "psql -d ratsinfo -c \"CREATE EXTENSION IF NOT EXISTS pg_trgm;\""
    su - postgres -c "psql -d ratsinfo -c \"CREATE EXTENSION IF NOT EXISTS postgis;\""
    
    echo "=== Software installiert ==="
    tesseract --version | head -1
    python3.12 --version
    psql --version | head -1
'"

echo "=== Setup abgeschlossen ==="
