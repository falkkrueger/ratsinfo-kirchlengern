"""
Flask Backend für Ratsinfo Dashboard
- API Endpoints für alle Module
- Token-Verwaltung (sicher)
- Telegram Bot Integration
"""

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import psycopg2
import json
import os
from datetime import datetime

app = Flask(__name__, static_folder='dashboard')
CORS(app)

# Config
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_NAME = os.getenv('DB_NAME', 'ratsinfo')
DB_USER = os.getenv('DB_USER', 'ratsinfo')
DB_PASS = os.getenv('DB_PASS', 'ratsinfo')

def get_db():
    return psycopg2.connect(
        host=DB_HOST, database=DB_NAME,
        user=DB_USER, password=DB_PASS
    )

@app.route('/')
def index():
    return send_from_directory('dashboard', 'index.html')

@app.route('/api/stats')
def get_stats():
    """Gesamt-Statistiken"""
    try:
        conn = get_db()
        cur = conn.cursor()
        
        stats = {}
        
        # Meetings
        cur.execute("SELECT COUNT(*) FROM meetings")
        stats['meetings'] = cur.fetchone()[0]
        
        # Papers
        cur.execute("SELECT COUNT(*) FROM papers")
        stats['papers'] = cur.fetchone()[0]
        
        # Persons
        cur.execute("SELECT COUNT(*) FROM persons")
        stats['persons'] = cur.fetchone()[0]
        
        # Files
        cur.execute("SELECT COUNT(*) FROM files")
        stats['files'] = cur.fetchone()[0]
        
        # Applications
        cur.execute("SELECT COUNT(*) FROM applications")
        stats['applications'] = cur.fetchone()[0]
        
        # Applications by status
        cur.execute("""
            SELECT status, COUNT(*) 
            FROM applications 
            GROUP BY status
        """)
        for status, count in cur.fetchall():
            if status == 'angenommen':
                stats['accepted'] = count
            elif status == 'abgelehnt':
                stats['rejected'] = count
            elif status == 'in_beratung':
                stats['inReview'] = count
        
        # Success rate
        total_apps = stats.get('applications', 0)
        accepted = stats.get('accepted', 0)
        stats['successRate'] = round(accepted / total_apps * 100, 1) if total_apps > 0 else 0
        
        cur.close()
        conn.close()
        
        return jsonify(stats)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/meetings')
def get_meetings():
    """Alle Sitzungen"""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT m.id, m.name, m.date::text, m.location, 
                   COUNT(ai.id) as agenda_items
            FROM meetings m
            LEFT JOIN agenda_items ai ON m.id = ai.meeting_id
            GROUP BY m.id
            ORDER BY m.date DESC
            LIMIT 50
        """)
        meetings = []
        for row in cur.fetchall():
            meetings.append({
                'id': row[0],
                'name': row[1],
                'date': row[2],
                'location': row[3] or 'Rathaus',
                'agendaItems': row[4]
            })
        cur.close()
        conn.close()
        return jsonify(meetings)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/applications')
def get_applications():
    """Alle Anträge mit Details"""
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT a.id, a.reference_number, a.title, 
                   a.submitter, a.status, a.submission_date::text,
                   json_agg(json_build_object(
                       'body', ars.body_name,
                       'date', ars.meeting_date::text,
                       'decision', ars.decision
                   )) as stages
            FROM applications a
            LEFT JOIN application_review_stages ars ON a.id = ars.application_id
            GROUP BY a.id
            ORDER BY a.submission_date DESC
        """)
        apps = []
        for row in cur.fetchall():
            apps.append({
                'id': row[0],
                'referenceNumber': row[1],
                'title': row[2],
                'submitter': row[3],
                'status': row[4],
                'date': row[5],
                'stages': row[6] if row[6] != '[null]' else []
            })
        cur.close()
        conn.close()
        return jsonify(apps)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/sync/status')
def get_sync_status():
    """Sync-Status und Batch-Validierungen"""
    try:
        state_file = '/opt/ratsinfo/sync_state.json'
        if os.path.exists(state_file):
            with open(state_file, 'r') as f:
                state = json.load(f)
            return jsonify({
                'lastSync': state.get('last_successful_sync', 'Nie'),
                'batchesCompleted': state.get('batches_completed', 0),
                'documentsProcessed': state.get('documents_processed', 0),
                'validations': state.get('batch_validations', [])[-5:]  # Letzte 5
            })
        return jsonify({'lastSync': None, 'batchesCompleted': 0})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ===== TOKEN VERWALTUNG =====

TOKEN_FILE = '/opt/ratsinfo/.env'

@app.route('/api/config/telegram', methods=['GET'])
def get_telegram_config():
    """Aktuelle Telegram Konfig (Token maskiert)"""
    try:
        config = {}
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE, 'r') as f:
                for line in f:
                    if '=' in line and not line.startswith('#'):
                        key, val = line.strip().split('=', 1)
                        if 'TOKEN' in key:
                            # Token maskieren: xxx...xxx
                            config[key] = val[:3] + '...' + val[-3:] if len(val) > 10 else '***'
                        else:
                            config[key] = val
        return jsonify(config)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/config/telegram', methods=['POST'])
def update_telegram_config():
    """Token aktualisieren (nur POST vom Dashboard)"""
    try:
        data = request.json
        token = data.get('token')
        chat_id = data.get('chat_id')
        
        if not token or len(token) < 20:
            return jsonify({'error': 'Ungültiger Token'}), 400
        
        # Sichere Speicherung
        with open(TOKEN_FILE, 'w') as f:
            f.write(f"TELEGRAM_BOT_TOKEN={token}\n")
            if chat_id:
                f.write(f"TELEGRAM_CHAT_ID={chat_id}\n")
        
        os.chmod(TOKEN_FILE, 0o600)
        
        # Bot neu starten (optional)
        os.system('systemctl restart ratsinfo-telegram 2>/dev/null || true')
        
        return jsonify({'success': True, 'message': 'Token gespeichert'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/telegram/test', methods=['POST'])
def test_telegram():
    """Teste Telegram Verbindung"""
    try:
        import telegram
        
        # Token laden
        token = None
        if os.path.exists(TOKEN_FILE):
            with open(TOKEN_FILE, 'r') as f:
                for line in f:
                    if line.startswith('TELEGRAM_BOT_TOKEN='):
                        token = line.split('=', 1)[1].strip()
                        break
        
        if not token:
            return jsonify({'success': False, 'error': 'Kein Token konfiguriert'})
        
        bot = telegram.Bot(token=token)
        me = bot.get_me()
        
        return jsonify({
            'success': True,
            'bot_name': me.username,
            'bot_id': me.id
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080, debug=False)
