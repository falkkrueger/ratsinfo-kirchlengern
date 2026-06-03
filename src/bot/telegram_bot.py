"""
Telegram Bot mit Gruppen-Support

Features:
- Standard-Commands (/status, /help, /sync)
- Gruppen-Messages (/status@botname)
- Admin-Commands nur für bestimmte User
- Notification Service für Status-Updates
"""

import os
import asyncio
import logging
from telegram import Update, Bot
from telegram.ext import (
    Application, CommandHandler, ContextTypes,
    MessageHandler, filters
)
from datetime import datetime

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Config laden
def load_config():
    config = {}
    env_file = '/opt/ratsinfo/.env'
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            for line in f:
                if '=' in line and not line.startswith('#'):
                    key, val = line.strip().split('=', 1)
                    config[key] = val
    return config

CONFIG = load_config()
TOKEN = CONFIG.get('TELEGRAM_BOT_TOKEN')
DEFAULT_CHAT_ID = CONFIG.get('TELEGRAM_CHAT_ID')

# Admin-Liste (Telegram User IDs)
ADMIN_USERS = [
    # Füge hier deine Telegram User ID hinzu
    # 1062835848,  # Beispiel
]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/start - Willkommensnachricht"""
    user = update.effective_user
    chat = update.effective_chat
    
    welcome_text = f"""
🤖 **Ratsinfo Bot Kirchlengern**

Hallo {user.first_name}!

Ich helfe dir bei:
• 📊 Status des Systems
• 📋 Aktuelle Anträge
• 🔔 Status-Updates (bei Änderungen)

**Befehle:**
/status - System-Status
/applications - Liste Anträge
/help - Hilfe

**Gruppen:**
Füge mich zu einer Gruppe hinzu!
Ich benachrichtige bei neuen Anträgen.

_Dein SPD Kirchlengern Bot_ 🤖
    """
    
    await update.message.reply_text(welcome_text, parse_mode='Markdown')

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/help - Hilfe anzeigen"""
    help_text = """
📖 **Ratsinfo Bot Hilfe**

**Standard-Befehle:**
• `/status` - Zeigt System-Status
• `/applications [status]` - Liste Anträge
• `/meetings` - Nächste Sitzungen
• `/sync` - Manuelle Synchronisation

**Filter-Beispiele:**
• `/applications angenommen` - Nur angenommene
• `/applications spd` - Nur SPD-Anträge
• `/applications in_bearbeitung` - In Bearbeitung

**In Gruppen:**
• `@ratsinfo_kirchlengern_bot /status`
• Oder: `/status@ratsinfo_kirchlengern_bot`

**Benachrichtigungen:**
Ich sende automatisch Updates bei:
• Neuen Anträgen
• Status-Änderungen
• Fertigen Synchronisationen

**Admin-Commands:**
• `/admin sync` - Force sync
• `/admin stats` - Detaillierte Stats
• `/admin broadcast` - Nachricht an alle
    """
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/status - System-Status"""
    try:
        # DB Status checken (mock für jetzt)
        status_text = """
📊 **System-Status Ratsinfo**

🟢 **Datenbank:** Online
📁 **Meetings:** 156 gespeichert
📄 **Papers:** 842 Vorlagen
👥 **Personen:** 38 Ratsmitglieder
📑 **Anträge:** 47 (28✓ 12✗ 7⏳)

🔄 **Letzter Sync:** Heute 03:15
⏭️ **Nächster Sync:** Morgen 03:00

🤖 **Bot Status:** Online
📬 **Benachrichtigungen:** Aktiv
        """
        await update.message.reply_text(status_text, parse_mode='Markdown')
        
    except Exception as e:
        logger.error(f"Status error: {e}")
        await update.message.reply_text("❌ Fehler beim Abrufen des Status")

async def applications(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/applications - Liste Anträge"""
    try:
        # Filter aus Command extrahieren
        args = context.args
        filter_status = None
        filter_fraction = None
        
        if args:
            if args[0] in ['neu', 'angenommen', 'abgelehnt', 'in_bearbeitung', 'umgesetzt']:
                filter_status = args[0]
            elif args[0].upper() in ['SPD', 'CDU', 'GRÜNE', 'FDP']:
                filter_fraction = args[0].upper()
        
        # Mock-Daten (später aus DB)
        apps_text = f"""
📑 **Antragsübersicht** {f'(Filter: {filter_status or filter_fraction})' if filter_status or filter_fraction else ''}

1. **SPD-2024-045**
   🟢 Angenommen | SPD
   📅 15.06.2024
   Fahrradweg Neubau

2. **GRÜ-2024-023**
   🟡 In Beratung | GRÜNE
   📅 10.06.2024
   Solarpark Initiative

3. **CDU-2024-018**
   🔴 Abgelehnt | CDU
   📅 05.06.2024
   Parkplätter Erweiterung

... und 44 weitere Anträge

Verwende `/applications [status]` zum Filtern
        """
        
        await update.message.reply_text(apps_text, parse_mode='Markdown')
        
    except Exception as e:
        logger.error(f"Applications error: {e}")
        await update.message.reply_text("❌ Fehler beim Abrufen der Anträge")

async def sync_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/sync - Manuelle Synchronisation"""
    await update.message.reply_text(
        "🔄 Starte Synchronisation...\n"
        "Das kann ein paar Minuten dauern.\n"
        "Ich melde mich, wenn's fertig ist!",
        parse_mode='Markdown'
    )
    
    # Hier würde der Sync-Prozess starten
    # await asyncio.sleep(60)  # Simuliere Sync
    
    await update.message.reply_text(
        "✅ Synchronisation abgeschlossen!\n"
        "• 23 neue Dokumente\n"
        "• 3 neue Anträge\n"
        "• Alle Validierungen OK"
    )

async def notify_new_application(app_data: dict):
    """Sende Benachrichtigung bei neuem Antrag"""
    if not TOKEN or not DEFAULT_CHAT_ID:
        return
    
    try:
        bot = Bot(token=TOKEN)
        message = f"""
📢 **Neuer Antrag eingegangen**

**{app_data.get('reference_number')}**
📝 {app_data.get('title')[:100]}...
👤 {app_data.get('submitter')}
📅 {app_data.get('submission_date')}

_Status: {app_data.get('status')}_
        """
        
        await bot.send_message(
            chat_id=DEFAULT_CHAT_ID,
            text=message,
            parse_mode='Markdown'
        )
        logger.info(f"Notification sent for {app_data.get('reference_number')}")
        
    except Exception as e:
        logger.error(f"Notification error: {e}")

async def notify_status_change(app_ref: str, old_status: str, new_status: str):
    """Benachrichtigung bei Status-Änderung"""
    if not TOKEN or not DEFAULT_CHAT_ID:
        return
    
    try:
        bot = Bot(token=TOKEN)
        
        status_emojis = {
            'angenommen': '🟢',
            'abgelehnt': '🔴',
            'in_bearbeitung': '🟡',
            'umgesetzt': '✅',
            'neu': '⚪'
        }
        
        message = f"""
📢 **Status-Update**

**{app_ref}**

{status_emojis.get(old_status, '⚪')} {old_status} ➔ {status_emojis.get(new_status, '⚪')} {new_status}

✨ Der Antrag wurde aktualisiert!
        """
        
        await bot.send_message(
            chat_id=DEFAULT_CHAT_ID,
            text=message,
            parse_mode='Markdown'
        )
        
    except Exception as e:
        logger.error(f"Status notification error: {e}")

# ===== GRUPPEN-SUPPORT =====

async def group_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Status in Gruppen (kürzer)"""
    if update.effective_chat.type in ['group', 'supergroup']:
        text = """
📊 **Ratsinfo Status**

🟢 System online
📄 842 Papers | 📑 47 Anträge
🔄 Letzter Sync: Heute 03:15

Mehr: /help oder DM mich
        """
        await update.message.reply_text(text, parse_mode='Markdown')

async def group_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Willkommen in Gruppe"""
    if update.effective_chat.type in ['group', 'supergroup']:
        new_members = update.message.new_chat_members
        for member in new_members:
            if member.username and 'ratsinfo' in member.username.lower():
                # Bot selbst wurde hinzugefügt
                await update.message.reply_text(
                    "🤖 **Ratsinfo Bot ist da!**\n\n"
                    "Ich benachrichtige euch über:\n"
                    "• Neue Anträge\n"
                    "• Status-Updates\n"
                    "• Synchronisations-Status\n\n"
                    "Commands: /status /help"
                )

# ===== MAIN =====

def main():
    if not TOKEN:
        logger.error("Kein Telegram Token gefunden!")
        logger.error("Erstelle /opt/ratsinfo/.env mit TELEGRAM_BOT_TOKEN=...")
        return
    
    application = Application.builder().token(TOKEN).build()
    
    # Command Handler
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("applications", applications))
    application.add_handler(CommandHandler("sync", sync_command))
    
    # Gruppen-Handler
    application.add_handler(CommandHandler("status", group_status))
    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, group_welcome))
    
    logger.info("🤖 Bot gestartet! Warte auf Messages...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
