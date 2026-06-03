"""Telegram Notification Service

Sendet Benachrichtigungen bei Status-Änderungen von Anträgen.
AT4: Telegram Benachrichtigungen
"""

import os
import logging
from typing import List, Dict, Optional
from datetime import datetime

# Telegram Bot versuchen zu importieren
try:
    from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.error import TelegramError
    TELEGRAM_AVAILABLE = True
except ImportError:
    TELEGRAM_AVAILABLE = False
    logging.warning("python-telegram-bot nicht installiert")

from ..tracker.application import Application, ApplicationStatus


logger = logging.getLogger(__name__)


class TelegramNotifier:
    """Sendet Telegram-Benachrichtigungen für Antrags-Events"""
    
    def __init__(self, bot_token: Optional[str] = None, chat_id: Optional[str] = None):
        self.bot_token = bot_token or os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
        
        self.bot = None
        if TELEGRAM_AVAILABLE and self.bot_token:
            try:
                self.bot = Bot(token=self.bot_token)
                logger.info("Telegram Bot initialisiert")
            except Exception as e:
                logger.error(f"Bot Initialisierung fehlgeschlagen: {e}")
        else:
            if not TELEGRAM_AVAILABLE:
                logger.warning("Telegram Library nicht verfügbar - Mock Mode")
            if not self.bot_token:
                logger.warning("Kein Bot Token - Notifications deaktiviert")
    
    def send_notification(self, message: str, parse_mode: str = "Markdown") -> bool:
        """Sende Benachrichtigung"""
        if not self.bot or not self.chat_id:
            logger.info(f"[MOCK] Telegram: {message[:100]}...")
            return True
        
        try:
            self.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode=parse_mode
            )
            logger.info("Telegram Benachrichtigung gesendet")
            return True
        except TelegramError as e:
            logger.error(f"Telegram Fehler: {e}")
            return False
        except Exception as e:
            logger.error(f"Unerwarteter Fehler: {e}")
            return False
    
    def notify_status_change(
        self, 
        application: Application, 
        old_status: ApplicationStatus,
        new_status: ApplicationStatus,
        decision_text: Optional[str] = None
    ):
        """Benachrichtige über Status-Änderung"""
        
        # Emoji Mapping
        status_emoji = {
            ApplicationStatus.NEU: "🆕",
            ApplicationStatus.IN_BERATUNG: "🗣️",
            ApplicationStatus.ANGENOMMEN: "✅",
            ApplicationStatus.ABGELEHNT: "❌",
            ApplicationStatus.VERTAGT: "⏸️",
            ApplicationStatus.UMGESETZT: "🎉"
        }
        
        emoji = status_emoji.get(new_status, "📋")
        
        message = f"""{emoji} *Status-Update: Antrag {application.reference_number}*

📄 {application.title}

🔀 Status-Änderung:
`{old_status.value}` ➜ `{new_status.value}`

👤 Antragsteller: {application.submitter_name}
📅 Eingereicht: {application.submission_date.strftime('%d.%m.%Y')}
"""
        
        if decision_text:
            message += f"\n📝 Beschluss: {decision_text[:200]}"
        
        message += "\n\n_[Ratsinfo Kirchlengern]_"
        
        return self.send_notification(message)
    
    def notify_new_application(self, application: Application):
        """Benachrichtige über neuen Antrag"""
        
        message = f"""🆕 *Neuer Antrag Eingegangen*

📄 {application.title}

🆔 Referenz: `{application.reference_number}`
👤 Eingereicht von: {application.submitter_name}
📅 Datum: {application.submission_date.strftime('%d.%m.%Y')}

_Status: Neu eingegangen_
"""
        
        return self.send_notification(message)
    
    def notify_daily_summary(self, applications: List[Application]):
        """Tägliche Zusammenfassung"""
        
        if not applications:
            return True
        
        # Gruppiere nach Status
        by_status = {}
        for app in applications:
            status = app.current_status.value
            by_status.setdefault(status, []).append(app)
        
        message = "📊 *Tägliche Antrags-Übersicht*\n\n"
        message += f"📁 _{len(applications)} Anträge insgesamt_\n\n"
        
        for status, apps in sorted(by_status.items()):
            emoji = {
                "neu": "🆕",
                "in_beratung": "🗣️",
                "angenommen": "✅",
                "abgelehnt": "❌"
            }.get(status, "📋")
            
            message += f"{emoji} *{status.replace('_', ' ').title()}* ({len(apps)})\n"
            for app in apps[:3]:  # Max 3 pro Status
                message += f"  • {app.reference_number}: {app.title[:30]}...\n"
            if len(apps) > 3:
                message += f"  ... und {len(apps) - 3} weitere\n"
            message += "\n"
        
        return self.send_notification(message)
    
    def notify_batch_complete(self, stats: Dict):
        """Benachrichtige über abgeschlossenen Sync"""
        
        message = f"""🔄 *Synchronisation Abgeschlossen*

📊 Ergebnis:
• {stats.get('fetched', 0)} Anträge gefunden
• {stats.get('created', 0)} neu erstellt
• {stats.get('updated', 0)} aktualisiert
• {stats.get('errors', 0)} Fehler

⏰ {datetime.now().strftime('%H:%M Uhr')}
"""
        
        return self.send_notification(message)


class NotificationManager:
    """Verwaltet alle Benachrichtigungen"""
    
    def __init__(self):
        self.telegram = TelegramNotifier()
        self.filters = {
            "fractions": os.getenv("NOTIFY_FRACTIONS", "SPD").split(","),
            "status_changes": os.getenv("NOTIFY_STATUS_CHANGES", "true").lower() == "true",
            "daily_summary": os.getenv("NOTIFY_DAILY", "true").lower() == "true"
        }
    
    def should_notify(self, application: Application) -> bool:
        """Prüfe ob Antrag Benachrichtigung auslösen soll"""
        
        # Fraktionen Filter
        if self.filters["fractions"]:
            submitter_upper = application.submitter_name.upper()
            for fraction in self.filters["fractions"]:
                if fraction.upper() in submitter_upper:
                    return True
            return False
        
        return True
    
    def on_status_change(
        self, 
        application: Application,
        old_status: ApplicationStatus,
        new_status: ApplicationStatus,
        decision_text: Optional[str] = None
    ):
        """Event Handler: Status-Änderung"""
        
        if not self.filters["status_changes"]:
            return
        
        if not self.should_notify(application):
            return
        
        self.telegram.notify_status_change(
            application, old_status, new_status, decision_text
        )
    
    def on_new_application(self, application: Application):
        """Event Handler: Neuer Antrag"""
        
        if not self.should_notify(application):
            return
        
        self.telegram.notify_new_application(application)
    
    def on_sync_complete(self, stats: Dict):
        """Event Handler: Sync abgeschlossen"""
        self.telegram.notify_batch_complete(stats)
    
    def send_daily_summary(self, applications: List[Application]):
        """Sende tägliche Zusammenfassung"""
        
        if not self.filters["daily_summary"]:
            return
        
        # Filtere nach konfigurierten Fraktionen
        filtered = [
            app for app in applications 
            if self.should_notify(app)
        ]
        
        self.telegram.notify_daily_summary(filtered)


def main():
    """CLI Test"""
    import sys
    from datetime import date
    
    logging.basicConfig(level=logging.INFO)
    
    # Test mit Mock
    notifier = NotificationManager()
    
    test_app = Application(
        id="test-123",
        reference_number="SPD-2024-001",
        title="Test Antrag für Radweg",
        description="Beschreibung...",
        applicant_type="organization",
        applicant_id=None,
        submitter_name="SPD Fraktion",
        submitting_body_id="body_001",
        submission_date=date(2024, 6, 10),
        current_status=ApplicationStatus.ANGENOMMEN,
        final_decision_text="Der Antrag wird einstimmig angenommen.",
        implementation_status=None,
        related_paper_id=None
    )
    
    print("🧪 Teste Benachrichtigungen...")
    
    # Test Status Change
    notifier.on_status_change(
        test_app,
        ApplicationStatus.IN_BERATUNG,
        ApplicationStatus.ANGENOMMEN,
        "Einstimmig angenommen"
    )
    
    # Test Daily Summary
    notifier.send_daily_summary([test_app])
    
    print("✅ Tests abgeschlossen (siehe Logs)")
    
    return 0


if __name__ == "__main__":
    exit(main())