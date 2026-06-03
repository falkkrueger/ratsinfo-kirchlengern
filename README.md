# Ratsinfo-Kirchlengern Enhanced Sync System

**Status:** 🟡 Fachkonzept zur Review  
**Nächster Schritt:** Review durch Projektowner  
**Go für Entwicklung:** ⏳ Ausstehend

---

## 📋 Übersicht

Dieses Repository enthält das Fachkonzept und später die Implementierung eines erweiterten Ratsinfo-Synchronisationssystems für die SPD-Fraktion Kirchlengern.

### 4 Hauptfeatures

1. **Alle Dokumentarten synchronisieren** - Von Niederschriften zu Vorlagen, Anhängen, TOs
2. **Kontextsensitive Volltextsuche** - OCR + semantische Suche über alle PDFs
3. **Monatliche Zusammenfassungen** - KI-generierte Berichte
4. **Personenverfolgung** - Tracking von Mandatsträger-Aktivitäten

### Technologie-Stack

- **Backend:** Python 3.12
- **OCR:** Tesseract
- **NLP:** Spacy (de_core_news_lg)
- **Vektordatenbank:** ChromaDB
- **API:** FastAPI
- **Infrastruktur:** LXC auf Proxmox (proxleno)

---

## 📖 Dokumentation

Das vollständige Fachkonzept findest du hier: **[FACHKONZEPT.md](FACHKONZEPT.md)**

---

## ⚙️ Anpassungs-Workflow

Solltest du Änderungen am Fachkonzept vornehmen wollen:

### Schritt 1: Datei öffnen
1. Gehe zu: https://github.com/falkkrueger/ratsinfo-kirchlengern/blob/main/FACHKONZEPT.md
2. Klicke oben rechts auf das **Stift-Symbol** 🖊️ ("Edit this file")

### Schritt 2: Änderungen vornehmen
1. Bearbeite den Text im Editor
2. Formatierung: Markdown (gleiche Syntax wie dieses Dokument)
3. Live-Vorschau unten

### Schritt 3: Commit (Speichern)
1. Scrolle nach unten zu "Commit changes..."
2. Fülle aus:
   - **Commit message** (Pflicht): Kurze Beschreibung der Änderung
     - ✅ Gut: "Anforderung F3 angepasst: Zeit < 2s statt < 5s"
     - ✅ Gut: "Zeitplan korrigiert: 10 Wochen statt 12"
   - **Extended description** (Optional): Detaillierte Erklärung
3. Wähle: **"Commit directly to the main branch"**
4. Klicke: **"Commit changes"**

### Nachverfolgung aller Änderungen
- Klicke auf **"History"** oben rechts (neben dem Stift)
- Sieh alle Änderungen chronologisch
- Klicke auf einen Commit um Details zu sehen
- Vergleiche Versionen mit "View blame"

---

## ✅ Review-Checkliste

- [ ] Sind alle Anforderungen vollständig?
- [ ] Stimmt die Priorisierung (MUST/SHOULD/COULD)?
- [ ] Ist der Zeitplan (12 Wochen) realistisch?
- [ ] Passt der Technologie-Stack?
- [ ] Sind offene Punkte geklärt?

**Nach deinem "GO":**
- ✅ Ich erstelle Branch `develop`
- ✅ Ich lege Tickets für alle 17 Tasks an
- ✅ Ich richte GitHub Projects Board ein
- ✅ Ich erstelle LXC auf proxleno
- ✅ Ich starte Entwicklung mit Subagenten

---

**Letzte Aktualisierung:** 03.06.2026 06:54  
**Autor:** Hermes Agent  
**Repository:** https://github.com/falkkrueger/ratsinfo-kirchlengern
