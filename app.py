"""IPS Multisite alpha 2: management and event-isolated player runtime."""
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

import pymysql
from flask import Flask, abort, g, jsonify, redirect, render_template, request, session
from i18n import translate
from layout import COLORS, event_layout, new_year_settings
from management import mutate
from release_info import RELEASES_URL, VERSION, available_update, version_key
from werkzeug.security import check_password_hash, generate_password_hash

RULES = {
    'request_limit': ('Maximaal aanvragen per bezoeker', 10, 1, 100),
    'request_window_minutes': ('Aanvraagperiode (minuten)', 15, 1, 1440),
    'downvote_limit': ('Maximaal downvotes per bezoeker', 3, 0, 100),
    'downvote_window_minutes': ('Downvoteperiode (minuten)', 15, 1, 1440),
    'selection_delay_seconds': ('Wachttijd na aanvraag (seconden)', 10, 0, 600),
    'repeat_cooldown_minutes': ('Herhaalblokkade na playback (minuten)', 60, 0, 10080),
    'nonpositive_expiry_minutes': ('Verzoek met nul/minstemmen vervalt na (minuten)', 30, 1, 1440),
    'freeze_seconds': ('Opvolger vastzetten voor einde (seconden)', 10, 1, 60),
    'priority_interval_minutes': ('Iedere zoveel minuten een voorrangspunt', 3, 1, 60),
    'fallback_max_minutes': ('Maximale fallbacktrackduur (minuten)', 34, 1, 240),
    'fallback_preview_count': ('Aantal fallbacknummers in vooruitblik', 3, 1, 10),
}
RESERVED = {'api', 'login', 'logout', 'admin', 'health', 'static', 'ips-pair', 'site', 'release-update'}
SCHEMA = [
    'CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)',
    'CREATE TABLE IF NOT EXISTS users (id VARCHAR(36) PRIMARY KEY, username VARCHAR(80) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL, global_admin INTEGER NOT NULL DEFAULT 0)',
    'CREATE TABLE IF NOT EXISTS sites (id VARCHAR(36) PRIMARY KEY, name VARCHAR(120) NOT NULL)',
    'CREATE TABLE IF NOT EXISTS site_domains (domain VARCHAR(253) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS events (id VARCHAR(36) PRIMARY KEY, site_id VARCHAR(36) NOT NULL, slug VARCHAR(64) NOT NULL, name VARCHAR(120) NOT NULL, settings TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, UNIQUE(site_id,slug), FOREIGN KEY(site_id) REFERENCES sites(id))',
    'CREATE TABLE IF NOT EXISTS site_defaults (site_id VARCHAR(36) PRIMARY KEY, event_id VARCHAR(36) NOT NULL, FOREIGN KEY(site_id) REFERENCES sites(id) ON DELETE CASCADE, FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)',
    'CREATE TABLE IF NOT EXISTS event_runtime (event_id VARCHAR(36) PRIMARY KEY, payload LONGTEXT NOT NULL, FOREIGN KEY(event_id) REFERENCES events(id))',
    'CREATE TABLE IF NOT EXISTS memberships (user_id VARCHAR(36) NOT NULL, scope_id VARCHAR(36) NOT NULL, role VARCHAR(10) NOT NULL, PRIMARY KEY(user_id,scope_id,role), FOREIGN KEY(user_id) REFERENCES users(id))',
    'CREATE TABLE IF NOT EXISTS monitor_devices (id VARCHAR(64) PRIMARY KEY, secret_hash VARCHAR(255) NOT NULL, name VARCHAR(120) NOT NULL, event_id VARCHAR(36), last_seen VARCHAR(32), metadata TEXT NOT NULL DEFAULT "{}", pending_command TEXT, ssh_password VARCHAR(120), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE SET NULL)',
]


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get('IPS_SECRET_KEY'),
                      ADMIN_URL=os.environ.get('IPS_ADMIN_URL'),
                      ADMIN_USERNAME=os.environ.get('IPS_ADMIN_USERNAME'),
                      ADMIN_PASSWORD=os.environ.get('IPS_ADMIN_PASSWORD'),
                      LANGUAGE=os.environ.get('IPS_LANGUAGE', 'nl'),
                      SQLITE_TEST_PATH=None, MAX_CONTENT_LENGTH=32768,
                      SESSION_COOKIE_NAME='ips_multisite_alpha',
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
    if config:
        app.config.update(config)
    language = app.config['LANGUAGE'].strip().lower()
    if language not in ('nl', 'en'):
        raise ValueError('IPS_LANGUAGE must be nl or en')
    app.jinja_env.globals.update(t=lambda text: translate(text, language), ips_language=language,
                                 ips_version=VERSION, ips_releases=RELEASES_URL)
    if not app.config['SECRET_KEY'] or len(app.config['SECRET_KEY']) < 32:
        raise ValueError('IPS_SECRET_KEY vereist (minimaal 32 tekens)')
    admin = urlsplit(app.config['ADMIN_URL'] or '')
    if admin.scheme not in ('http', 'https') or not admin.hostname or admin.username or admin.password or admin.query or admin.fragment:
        raise ValueError('IPS_ADMIN_URL moet een volledige http(s)-URL zijn')
    admin_path = admin.path.rstrip('/') or '/manage'
    if not re.fullmatch(r'/[a-zA-Z0-9_-]+', admin_path) or admin_path[1:] in RESERVED:
        raise ValueError('Gebruik één uniek beheerpad, bijvoorbeeld /manage')
    app.config['SESSION_COOKIE_SECURE'] = admin.scheme == 'https'
    admin_host = admin.netloc.lower()
    def connect():
        if app.config['SQLITE_TEST_PATH']:
            db = sqlite3.connect(app.config['SQLITE_TEST_PATH'])
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            return db
        return pymysql.connect(host=os.environ['IPS_DB_HOST'], port=int(os.environ.get('IPS_DB_PORT', '3306')),
                               database=os.environ['IPS_DB_NAME'], user=os.environ['IPS_DB_USER'],
                               password=os.environ['IPS_DB_PASSWORD'], charset='utf8mb4',
                               cursorclass=pymysql.cursors.DictCursor, autocommit=False, connect_timeout=10)
    def execute(db, sql, args=()):
        cursor = db.cursor()
        cursor.execute(sql if app.config['SQLITE_TEST_PATH'] else sql.replace('?', '%s'), args)
        return cursor
    def query(sql, args=(), one=False):
        cursor = execute(g.db, sql, args)
        return cursor.fetchone() if one else cursor.fetchall()

    @app.context_processor
    def theme_context():
        event = getattr(g, 'event', None)
        if event is None and getattr(g, 'site', None) and request.view_args and request.view_args.get('slug'):
            event = query('SELECT * FROM events WHERE site_id=? AND slug=?',
                          (g.site['id'], request.view_args['slug']), one=True)
        colors, show_qr = event_layout(json.loads(event['settings']) if event else {})
        return dict(layout_colors=colors, monitor_qr=show_qr, monitor_animation=bool(json.loads(event['settings']).get('layout', {}).get('monitor_animation', False)) if event else False, new_year=new_year_settings(json.loads(event['settings']) if event else {}))

    @app.route('/<slug>/layout', methods=['GET', 'POST'])
    def layout_settings(slug):
        if not g.site:
            abort(404)
        event = query('SELECT * FROM events WHERE site_id=? AND slug=?', (g.site['id'], slug), one=True)
        if not event:
            abort(404)
        if not g.user:
            return redirect('/'+slug+'/login')
        if not allowed(event=event):
            abort(403)
        settings = json.loads(event['settings'])
        if request.method == 'POST':
            action = request.form.get('action')
            if action in ('new_year_test', 'new_year_test_stop'):
                from datetime import datetime
                from zoneinfo import ZoneInfo
                from time import time
                layout = settings.setdefault('layout', {})
                if action == 'new_year_test':
                    stamp = int(time()*1000)
                    text = request.form.get('new_year_text', new_year_settings(settings)['text']).strip()
                    if len(text) > 160:
                        abort(400, 'Countdowntekst is te lang (maximaal 160 tekens).')
                    saved_countdown = new_year_settings(settings)
                    zone = ZoneInfo(saved_countdown['timezone'])
                    effect = request.form.get('new_year_effect', saved_countdown['effect'])
                    if effect not in ('light', 'original'):
                        abort(400)
                    greeting = request.form.get('new_year_greeting', saved_countdown['greeting']).strip() or 'HAPPY NEW YEAR'
                    subtitle = request.form.get('new_year_subtitle', saved_countdown['subtitle'])
                    if len(greeting) > 160 or (subtitle is not None and len(subtitle) > 160):
                        abort(400)
                    layout['new_year_test'] = dict(enabled=True, start=stamp, midnight=stamp+10000,
                                                   end=stamp+40000, year=datetime.now(zone).year+1, text=text,
                                                   greeting=greeting, effect=effect, showYear=saved_countdown['mode']=='annual',
                                                   secondaryText=subtitle.replace('{year}',str(datetime.now(zone).year+1)) if subtitle is not None else str(datetime.now(zone).year+1) if saved_countdown['mode']=='annual' else '')
                else:
                    layout.pop('new_year_test', None)
                cursor = execute(g.db, 'UPDATE events SET settings=?,revision=revision+1 WHERE id=? AND revision=?',
                                 (json.dumps(settings), event['id'], request.form.get('revision', '')))
                if cursor.rowcount != 1:
                    abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
                g.db.commit()
                return redirect(request.path+'?test='+('started' if action == 'new_year_test' else 'stopped'))
            colors = {}
            for key in COLORS:
                value = request.form.get(key, '')
                if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                    abort(400, 'Ongeldige kleur.')
                colors[key] = value
            countdown_text = request.form.get('new_year_text', '').strip()
            if len(countdown_text) > 160:
                abort(400, 'Countdowntekst is te lang (maximaal 160 tekens).')
            start = request.form.get('new_year_start', '23:30')
            if not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', start):
                abort(400, 'Ongeldige starttijd.')
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                minutes = int(request.form.get('new_year_minutes', '15'))
                if not 1 <= minutes <= 120:
                    raise ValueError()
                timezone = request.form.get('new_year_timezone', 'Europe/Amsterdam')
                ZoneInfo(timezone)
            except (ValueError, ZoneInfoNotFoundError):
                abort(400, 'Ongeldige duur of tijdzone.')
            mode = request.form.get('new_year_mode', 'annual')
            effect = request.form.get('new_year_effect', 'light')
            greeting = request.form.get('new_year_greeting', 'HAPPY NEW YEAR').strip() or 'HAPPY NEW YEAR'
            subtitle = request.form.get('new_year_subtitle')
            if subtitle is not None and len(subtitle) > 160:
                abort(400, 'Tweede regel is te lang.')
            begins = request.form.get('new_year_begins', '')
            target = request.form.get('new_year_target', '')
            if mode not in ('annual', 'custom') or effect not in ('light', 'original') or len(greeting) > 160:
                abort(400, 'Ongeldige countdowninstellingen.')
            if mode == 'custom':
                from datetime import datetime
                try:
                    dates = [datetime.strptime(value, '%Y-%m-%dT%H:%M') for value in (begins, target)]
                    # Reject nonexistent or ambiguous local times around daylight-saving changes.
                    from datetime import timezone as datetime_timezone
                    zone = ZoneInfo(timezone)
                    for date in dates:
                        if date.replace(tzinfo=zone).astimezone(datetime_timezone.utc).astimezone(zone).replace(tzinfo=None) != date:
                            raise ValueError()
                        if date.replace(tzinfo=zone, fold=0).utcoffset() != date.replace(tzinfo=zone, fold=1).utcoffset():
                            raise ValueError()
                    if dates[0] >= dates[1]:
                        raise ValueError()
                except ValueError:
                    abort(400, 'Kies geldige datums en een startmoment voor het doelmoment.')
            settings['layout'] = {**({'new_year_test': settings['layout']['new_year_test']} if settings.get('layout', {}).get('new_year_test') else {}), **colors, 'monitor_qr': request.form.get('monitor_qr') == 'yes',
                                  'monitor_animation': request.form.get('monitor_animation') == 'yes',
                                  'new_year': dict(enabled=request.form.get('new_year_enabled') == 'yes',
                                                   start=start, minutes=minutes, timezone=timezone, text=countdown_text,
                                                   mode=mode, begins=begins, target=target, greeting=greeting, effect=effect, subtitle=subtitle)}
            cursor = execute(g.db, 'UPDATE events SET settings=?,revision=revision+1 WHERE id=? AND revision=?',
                             (json.dumps(settings), event['id'], request.form.get('revision', '')))
            if cursor.rowcount != 1:
                abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
            g.db.commit()
            return redirect(request.path)
        return render_template('layout.html', event=event, csrf=session['csrf'], color_settings=COLORS)
    with app.app_context():
        db = connect()
        try:
            for sql in SCHEMA:
                execute(db, sql)
            columns = {column[0] for column in execute(db, 'SELECT * FROM monitor_devices LIMIT 0').description}
            for name, definition in (('metadata', "TEXT NOT NULL DEFAULT '{}'"), ('pending_command', 'TEXT'), ('ssh_password', 'VARCHAR(120)'), ('action_status', 'TEXT')):
                if name not in columns:
                    execute(db, 'ALTER TABLE monitor_devices ADD COLUMN '+name+' '+definition)
            versions = execute(db, 'SELECT version FROM schema_version').fetchall()
            if versions and any(row['version'] not in (1, 2, 3) for row in versions):
                raise ValueError('Niet ondersteunde schemaversie')
            if not versions:
                execute(db, 'INSERT INTO schema_version VALUES (3)')
            elif any(row['version'] in (1, 2) for row in versions):
                execute(db, 'UPDATE schema_version SET version=3 WHERE version IN (1,2)')
            if not execute(db, 'SELECT id FROM users WHERE global_admin=1').fetchone():
                username, password = app.config['ADMIN_USERNAME'], app.config['ADMIN_PASSWORD']
                if not username or not password or len(password) < 8:
                    raise ValueError('Eerste start vereist IPS_ADMIN_USERNAME en IPS_ADMIN_PASSWORD (minimaal 8 tekens)')
                execute(db, 'INSERT INTO users VALUES (?,?,?,1)', (str(uuid.uuid4()), username, generate_password_hash(password)))
            db.commit()
        finally:
            db.close()

    def allowed(event=None, site=None):
        if not g.user:
            return False
        if g.user['global_admin']:
            return True
        scope = site or (event['site_id'] if event else None)
        return bool(query('SELECT user_id FROM memberships WHERE user_id=? AND ((scope_id=? AND role=?) OR (scope_id=? AND role=?))',
                          (g.user['id'], scope, 'site', event['id'] if event else '', 'event'), one=True))
    def require_global():
        if not g.user or not g.user['global_admin']:
            abort(403)
    def page(title, **data):
        if data.get('login'):
            return render_template('login.html',event_name=g.site['name'] if getattr(g,'site',None) else 'IPS',back_url='/',csrf=session['csrf'],error=translate(data.get('message'),language))
        return render_template('page.html', title=title if data.get('event') else translate(title,language), rules=RULES, admin_path=admin_path,
                               csrf=session['csrf'], **data)
    @app.before_request
    def context():
        g.db = connect()
        g.user = query('SELECT * FROM users WHERE id=?', (session.get('user_id', ''),), one=True)
        session.setdefault('csrf', secrets.token_urlsafe(32))
        if request.path == '/health':
            return None
        # Proxy headers are deliberately not trusted. Preserve Host in your proxy.
        host = request.host.lower()
        g.site = query('SELECT sites.* FROM sites JOIN site_domains ON sites.id=site_domains.site_id WHERE domain=?', (host.split(':')[0],), one=True)
        device_api = request.path.startswith('/api/monitor/v1/')
        if host != admin_host and not g.site and not device_api:
            abort(404)
        if not device_api and (request.path == admin_path or request.path.startswith(admin_path + '/')) and host != admin_host:
            abort(404)
        if request.method == 'POST' and '/api/ips/v1/' not in request.path and '/api/monitor/v1/enroll' not in request.path and '/api/monitor/v1/' not in request.path and not secrets.compare_digest(request.headers.get('X-CSRF-Token', '') or request.form.get('csrf', ''), session['csrf']):
            abort(403)
    @app.teardown_request
    def close(error):
        db = g.pop('db', None)
        if db:
            db.rollback()
            db.close()
    @app.after_request
    def headers(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(409)
    def error(exc):
        if getattr(g,'bridge',None) and (request.form.get('_return')=='page' or '/upvote/' in request.path or '/downvote/' in request.path):
            g.runtime_failed=True
            session['jukebox_error']=exc.description
            return redirect('/'+g.event['slug']+'/')
        if request.accept_mimetypes.best == 'application/json':
            return jsonify(error=translate(exc.description,language)), exc.code
        return page('Actie niet uitgevoerd', message=exc.description), exc.code
    @app.get('/health')
    def health():
        query('SELECT 1')
        return {'status': 'ok', 'version': VERSION, 'playerSupported': True}

    def device_auth(device_id):
        from datetime import datetime, timezone
        device = query('SELECT * FROM monitor_devices WHERE id=?', (device_id,), one=True)
        supplied = request.headers.get('Authorization', '').removeprefix('Bearer ')
        if not device or not check_password_hash(device['secret_hash'], supplied):
            abort(401, 'Ongeldige schermkoppeling.')
        execute(g.db, 'UPDATE monitor_devices SET last_seen=? WHERE id=?',
                (datetime.now(timezone.utc).isoformat(timespec='seconds'), device_id))
        g.db.commit()
        return device

    @app.post('/api/monitor/v1/enroll')
    def monitor_enroll():
        data = request.get_json(silent=True) or {}
        device_id = data.get('id', '')
        name = data.get('name', 'Raspberry Pi monitor').strip()[:120]
        initial_password = data.get('initial_password', '')[:120]
        if not re.fullmatch(r'[a-f0-9]{32,64}', device_id) or not name:
            abort(400, 'Ongeldig apparaat-ID of naam.')
        device = query('SELECT * FROM monitor_devices WHERE id=?', (device_id,), one=True)
        if device:
            # Enrollment returns a new credential only for a not-yet-enrolled ID.
            abort(409, 'Dit apparaat is al gekoppeld.')
        secret = secrets.token_urlsafe(32)
        execute(g.db, 'INSERT INTO monitor_devices(id,secret_hash,name,event_id,last_seen,metadata,pending_command,ssh_password) VALUES (?,?,?,NULL,NULL,?,?,?)',
                (device_id, generate_password_hash(secret), name, json.dumps({}), None, initial_password or None))
        g.db.commit()
        return jsonify(id=device_id, secret=secret, command=None), 201

    @app.post('/api/monitor/v1/<device_id>/heartbeat')
    def monitor_heartbeat(device_id):
        device = device_auth(device_id)
        data = request.get_json(silent=True) or {}
        metadata = {k: str(data.get(k, ''))[:300] for k in ('hostname','model','serial','mac','ip','network','interface','os','os_version','monitor_version','arch','ram','updates')}
        execute(g.db, 'UPDATE monitor_devices SET metadata=? WHERE id=?', (json.dumps(metadata), device_id))
        command = json.loads(device['pending_command']) if device['pending_command'] else None
        status = json.loads(device['action_status'] or '{}')
        if status.get('type') == 'software_update' and status.get('state') == 'legacy':
            # Before alpha2 no target was stored; those jobs originated in alpha1.
            expected = version_key(status.get('target_version') or '0.2.18-alpha1')
            installed = version_key(metadata['monitor_version'])
            previous = version_key(status.get('previous_version', ''))
            if expected and installed and installed >= expected and (not previous or installed > previous):
                status.update(state='succeeded', message='Software-update bevestigd door geïnstalleerde monitorversie.',
                              updated_at=datetime.now(timezone.utc).isoformat())
                execute(g.db, 'UPDATE monitor_devices SET action_status=? WHERE id=? AND action_status=?',
                        (json.dumps(status), device_id, device['action_status']))
        if command and status.get('state') in ('running', 'succeeded', 'failed'):
            command = None
        elif command and status.get('state') == 'queued':
            status.update(state='sent', updated_at=datetime.now(timezone.utc).isoformat())
            execute(g.db, 'UPDATE monitor_devices SET action_status=? WHERE id=? AND action_status=?', (json.dumps(status), device_id, device['action_status']))
        g.db.commit()
        return jsonify(command=command)

    @app.post('/api/monitor/v1/<device_id>/command-result')
    def monitor_command_result(device_id):
        device = device_auth(device_id)
        data = request.get_json(silent=True) or {}
        status = json.loads(device['action_status'] or '{}')
        if data.get('id'):
            if data['id'] != status.get('id'):
                abort(409, 'Oude opdrachtstatus.')
            phase = data.get('state')
            if phase not in ('running', 'succeeded', 'failed'):
                abort(400)
            if status.get('state') in ('succeeded', 'failed'):
                return jsonify(ok=True)
            status.update(state=phase, message=str(data.get('message', ''))[:300],
                          updated_at=datetime.now(timezone.utc).isoformat())
        else:
            # Older agents only acknowledge dispatch; do not claim a completed upgrade.
            if not device['pending_command']:
                return jsonify(ok=True)
            status.update(state='legacy', message='Oude agent: uitvoering niet bevestigd.',
                          updated_at=datetime.now(timezone.utc).isoformat())
        terminal = status.get('state') in ('succeeded', 'failed', 'legacy')
        execute(g.db, 'UPDATE monitor_devices SET action_status=?,pending_command=? WHERE id=?',
                (json.dumps(status), None if terminal else device['pending_command'], device_id))
        g.db.commit()
        return jsonify(ok=True)

    @app.get('/api/monitor/v1/<device_id>/config')
    def monitor_config(device_id):
        device = device_auth(device_id)
        event = query('SELECT e.slug,e.site_id FROM events e WHERE e.id=?',
                      (device['event_id'] or '',), one=True)
        # Use the first registered host, supporting sites with multiple domains.
        if event:
            domain = query('SELECT domain FROM site_domains WHERE site_id=? ORDER BY domain LIMIT 1',
                           (event['site_id'],), one=True)
            slug = event['slug']
            host = domain['domain'] if domain else ''
        else:
            slug, host = '', ''
        return jsonify(event={'url': ('https://' if app.config['SESSION_COOKIE_SECURE'] else 'http://') + host + '/' + slug + '/monitor'} if host else None)

    @app.post('/api/monitor/v1/<device_id>/unenroll')
    def monitor_unenroll(device_id):
        device_auth(device_id)
        execute(g.db, 'DELETE FROM monitor_devices WHERE id=?', (device_id,))
        g.db.commit()
        return '', 204

    @app.get('/api/monitor/v1/software/<filename>')
    def monitor_software(filename):
        from flask import send_from_directory
        if filename == 'version':
            return jsonify(version=VERSION)
        if filename not in ('agent.py', 'launcher.py', 'jobs.py', 'setup.html', 'install.sh', 'update.sh'):
            abort(404)
        return send_from_directory(os.path.join(os.path.dirname(__file__), 'raspberry-pi'), filename, conditional=True)

    @app.get('/release-update')
    def release_update():
        return jsonify(version=available_update())
    def login():
        if request.method == 'POST':
            user = query('SELECT * FROM users WHERE username=?', (request.form.get('username', ''),), one=True)
            if not check_password_hash(user['password_hash'] if user else generate_password_hash('unused'), request.form.get('password', '')):
                return page('Aanmelden', login=True, message='Aanmelden mislukt.'), 401
            session.clear()
            session['user_id'] = user['id']
            return redirect(request.path)
        if g.user:
            if request.path=='/site/login':
                return redirect('/site/settings')
            if request.path.startswith(admin_path):
                return redirect(admin_path)
            return redirect(request.path.removesuffix('/login') + '/admin')
        return page('Aanmelden', login=True)
    app.add_url_rule(admin_path + '/login', 'global_login', login, methods=['GET', 'POST'])
    app.add_url_rule('/<slug>/login', 'event_login', lambda slug: login(), methods=['GET', 'POST'])
    app.add_url_rule('/site/login', 'site_login', login, methods=['GET', 'POST'])
    @app.post('/logout')
    def logout():
        session.clear()
        return redirect('/')
    @app.route(admin_path, methods=['GET', 'POST'])
    def manage():
        if not g.user:
            return redirect(admin_path + '/login')
        require_global()
        if request.method == 'POST':
            action = request.form.get('action')
            if mutate(action, execute, query):
                pass
            elif action == 'site':
                name = request.form.get('name', '').strip()
                domain = request.form.get('domain', '').strip().lower()
                if not name or len(name) > 120 or not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?', domain):
                    abort(400, 'Vul een naam en een hostnaam zonder schema, pad of poort in.')
                if query('SELECT domain FROM site_domains WHERE domain=?', (domain,), one=True):
                    abort(409, 'Dit domein is al gekoppeld.')
                site_id = str(uuid.uuid4())
                execute(g.db, 'INSERT INTO sites VALUES (?,?)', (site_id, name))
                execute(g.db, 'INSERT INTO site_domains VALUES (?,?)', (domain, site_id))
            elif action == 'user':
                name, password = request.form.get('username', '').strip(), request.form.get('password', '')
                if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', name) or len(password) < 8:
                    abort(400, 'Gebruikersnaam ongeldig of wachtwoord korter dan 8 tekens.')
                if query('SELECT id FROM users WHERE username=?', (name,), one=True):
                    abort(409, 'Gebruikersnaam bestaat al.')
                execute(g.db, 'INSERT INTO users VALUES (?,?,?,0)', (str(uuid.uuid4()), name, generate_password_hash(password)))
            elif action == 'grant':
                role, scope, user = (request.form.get(k, '') for k in ('role', 'scope', 'user'))
                table = {'site': 'sites', 'event': 'events'}.get(role)
                if not table or not query('SELECT id FROM users WHERE id=?', (user,), one=True) or not query('SELECT id FROM '+table+' WHERE id=?', (scope,), one=True):
                    abort(400, 'Ongeldige toewijzing.')
                if not query('SELECT user_id FROM memberships WHERE user_id=? AND scope_id=? AND role=?', (user, scope, role), one=True):
                    execute(g.db, 'INSERT INTO memberships VALUES (?,?,?)', (user, scope, role))
            elif action == 'monitor_assign':
                device_id, event_id = request.form.get('target', ''), request.form.get('event_id', '')
                if event_id and not query('SELECT id FROM events WHERE id=?', (event_id,), one=True):
                    abort(400, 'Kies een bestaand event.')
                if not query('SELECT id FROM monitor_devices WHERE id=?', (device_id,), one=True):
                    abort(404)
                execute(g.db, 'UPDATE monitor_devices SET event_id=?,name=? WHERE id=?',
                        (event_id or None, request.form.get('name', '').strip()[:120] or 'Raspberry Pi monitor', device_id))
            elif action == 'monitor_command':
                device_id, command = request.form.get('target',''), request.form.get('command','')
                if command not in ('os_update','software_update','reboot','hostname','password'):
                    abort(400, 'Ongeldige opdracht.')
                device = query('SELECT * FROM monitor_devices WHERE id=?', (device_id,), one=True)
                if not device:
                    abort(404)
                if device['pending_command']:
                    abort(409, 'Er staat al een opdracht klaar of er is een opdracht bezig.')
                payload = {'type': command, 'id': str(uuid.uuid4())}
                action_status = dict(id=payload['id'], type=command, state='queued',
                                     updated_at=datetime.now(timezone.utc).isoformat(), message='')
                if command == 'software_update':
                    action_status['target_version'] = VERSION
                    action_status['previous_version'] = json.loads(device['metadata'] or '{}').get('monitor_version', '')
                if command == 'hostname':
                    hostname = request.form.get('hostname','').strip().lower()
                    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}', hostname): abort(400, 'Ongeldige hostname.')
                    payload['value'] = hostname
                if command == 'password':
                    import random
                    words = ('pizza','auto','doos','weer','fiets','appel','maan','stoel','water','koffie','groen','zon','boek','raam','brood','kat')
                    password = '-'.join(secrets.choice(words) for _ in range(4))
                    payload['value'] = password
                    execute(g.db, 'UPDATE monitor_devices SET ssh_password=? WHERE id=?', (password, device_id))
                cursor = execute(g.db, 'UPDATE monitor_devices SET pending_command=?,action_status=? WHERE id=? AND pending_command IS NULL', (json.dumps(payload), json.dumps(action_status), device_id))
                if cursor.rowcount != 1:
                    abort(409, 'Er is al een opdracht bezig.')
            elif action == 'monitor_delete':
                if request.form.get('confirm') != 'yes':
                    abort(400, 'Bevestig het verwijderen expliciet.')
                execute(g.db, 'DELETE FROM monitor_devices WHERE id=?', (request.form.get('target', ''),))
            else:
                abort(400)
            g.db.commit()
            tab='screens' if action.startswith('monitor_') else 'rights' if action in ('grant','revoke') else 'users' if action.startswith('user') else 'events' if action.startswith('event') else 'sites'
            return redirect(admin_path+'?tab='+tab)
        sites = [dict(x) for x in query('SELECT * FROM sites ORDER BY name')]
        for site in sites:
            site['domains'] = '\n'.join(x['domain'] for x in query('SELECT domain FROM site_domains WHERE site_id=? ORDER BY domain', (site['id'],)))
        return page('Globaal beheer', management=True, sites=sites,
                    users=query('SELECT id,username,global_admin FROM users ORDER BY username'),
                    events=query('SELECT events.*,sites.name AS site_name FROM events JOIN sites ON sites.id=events.site_id ORDER BY sites.name,events.name'),
                    monitors=[dict(x) | {'metadata': json.loads(x['metadata'] or '{}'), 'pending_command': x['pending_command'], 'action_status': json.loads(x['action_status'] or '{}')} for x in query('SELECT d.*,e.name AS event_name,s.name AS site_name FROM monitor_devices d LEFT JOIN events e ON e.id=d.event_id LEFT JOIN sites s ON s.id=e.site_id ORDER BY d.name')],
                    memberships=query("SELECT m.*,u.username,COALESCE(s.name,e.name) AS scope_name,es.name AS event_site FROM memberships m JOIN users u ON u.id=m.user_id LEFT JOIN sites s ON m.role='site' AND s.id=m.scope_id LEFT JOIN events e ON m.role='event' AND e.id=m.scope_id LEFT JOIN sites es ON es.id=e.site_id"))
    @app.get(admin_path+'/screens-state')
    def screens_state():
        if not g.user or not g.user['global_admin']:
            abort(403)
        monitors = [dict(x) | {'metadata': json.loads(x['metadata'] or '{}'),
                              'action_status': json.loads(x['action_status'] or '{}')}
                    for x in query('SELECT d.*,e.name AS event_name FROM monitor_devices d LEFT JOIN events e ON e.id=d.event_id ORDER BY d.name')]
        events = query('SELECT e.*,s.name AS site_name FROM events e JOIN sites s ON s.id=e.site_id ORDER BY s.name,e.name')
        response = app.make_response(render_template('screens.html', monitors=monitors, events=events, csrf=session['csrf']))
        response.headers['Cache-Control'] = 'no-store'
        return response

    def set_default(site_id, event_id):
        if event_id:
            event=query('SELECT id FROM events WHERE id=? AND site_id=?', (event_id,site_id),one=True)
            if not event:
                abort(400,'Kies een event dat bij deze site hoort.')
        execute(g.db,'DELETE FROM site_defaults WHERE site_id=?',(site_id,))
        if event_id:
            execute(g.db,'INSERT INTO site_defaults VALUES (?,?)',(site_id,event_id))

    @app.route('/site/settings',methods=['GET','POST'])
    def site_settings():
        if not g.site:
            abort(404)
        if not g.user:
            return redirect('/site/login')
        if not allowed(site=g.site['id']):
            abort(403)
        if request.method=='POST':
            set_default(g.site['id'],request.form.get('default_event',''))
            g.db.commit()
            return redirect('/site/settings')
        selected=query('SELECT event_id FROM site_defaults WHERE site_id=?',(g.site['id'],),one=True)
        return page(translate('Sitebeheer',language)+' · '+g.site['name'],site_settings=True,
                    site_events=query('SELECT id,name FROM events WHERE site_id=? ORDER BY name',(g.site['id'],)),
                    default_event=selected['event_id'] if selected else '')

    @app.get('/')
    def index():
        selected=query('SELECT e.slug FROM site_defaults d JOIN events e ON e.id=d.event_id AND e.site_id=d.site_id WHERE d.site_id=?',(g.site['id'],),one=True) if g.site else None
        if selected:
            return redirect('/'+selected['slug']+'/')
        if not g.user:
            return page('Welkom', message='Open de directe link van je event.')
        events=query('SELECT * FROM events WHERE site_id=?', (g.site['id'],)) if g.site else []
        return page('Events', events=[e for e in events if allowed(event=e)], overview=True)
    @app.route('/<slug>/settings', methods=['GET', 'POST'])
    @app.route('/<slug>/admin', methods=['GET', 'POST'])
    def event_admin(slug):
        if not g.site:
            abort(404)
        event = query('SELECT * FROM events WHERE site_id=? AND slug=?', (g.site['id'], slug), one=True)
        if not g.user:
            return redirect('/'+slug+'/login')
        if not allowed(event=event, site=g.site['id']):
            abort(403)
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', slug) or slug in RESERVED or slug == admin_path[1:]:
            abort(400, 'Deze eventslug is gereserveerd of ongeldig.')
        if event and request.path.endswith('/admin') and request.method=='GET':
            return redirect('/'+slug+'/music')
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            if not name or len(name) > 120:
                abort(400, 'Eventnaam vereist, maximaal 120 tekens.')
            previous=json.loads(event['settings']) if event else {}
            settings = dict(previous)
            offline_text=request.form.get('offline_text',previous.get('offline_text','')).strip()
            if len(offline_text)>300:
                abort(400,'Offlinetekst mag maximaal 300 tekens bevatten.')
            settings['offline_text']=offline_text or 'Jukebox offline op dit moment'
            for key, (label, default, low, high) in RULES.items():
                try:
                    value = int(request.form.get(key, ''))
                except ValueError:
                    abort(400, label + ': vul een geheel getal in.')
                if not low <= value <= high:
                    abort(400, f'{label}: gebruik {low} t/m {high}.')
                settings[key] = value
            if not event:
                if request.form.get('confirm') != 'yes':
                    abort(400, 'Bevestig expliciet dat je dit event wilt aanmaken.')
                execute(g.db, 'INSERT INTO events VALUES (?,?,?,?,?,1)', (str(uuid.uuid4()), g.site['id'], slug, name, json.dumps(settings)))
            else:
                cursor = execute(g.db, 'UPDATE events SET name=?,settings=?,revision=revision+1 WHERE id=? AND revision=?',
                                 (name, json.dumps(settings), event['id'], request.form.get('revision', '')))
                if cursor.rowcount != 1:
                    abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
            g.db.commit()
            return redirect(request.path)
        return page(event['name'] if event else translate('Nieuw event',language)+': '+slug, event_form=True, event=event,
                    settings=json.loads(event['settings']) if event else {k:v[1] for k,v in RULES.items()})
    @app.get('/<slug>/')
    def public(slug):
        if not g.site:
            abort(404)
        event = query('SELECT * FROM events WHERE site_id=? AND slug=?', (g.site['id'], slug), one=True)
        if not event:
            abort(404)
        return app.view_functions['music'](slug)
    from runtime import install_runtime
    install_runtime(app, connect, execute, query, allowed, page)
    return app
