"""Global administration and login routes. Global context provides CSRF checks."""
import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timezone

from flask import abort, g, jsonify, redirect, request, session
from management import mutate
from release_info import VERSION, available_update
from werkzeug.security import check_password_hash, generate_password_hash


def install_admin(app, query, execute, allowed, require_global, page, admin_path):
    from device_records import adapters
    query,execute=adapters(query,execute)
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
            elif action == 'monitor_wifi_add':
                ssid = request.form.get('ssid', '').strip()
                password = request.form.get('password', '')
                if not ssid or len(ssid.encode('utf-8')) > 32 or any(ord(char) < 32 or ord(char) == 127 for char in ssid):
                    abort(400, 'Ongeldige Wi-Fi-naam (SSID).')
                if password and not (8 <= len(password.encode('utf-8')) <= 63 or (len(password) == 64 and re.fullmatch(r'[a-fA-F0-9]{64}', password))):
                    abort(400, 'Wi-Fi-wachtwoord moet 8–63 tekens bevatten of 64 hexadecimale tekens zijn.')
                if query('SELECT id FROM monitor_wifi_networks WHERE ssid=?', (ssid,), one=True):
                    abort(409, 'Dit Wi-Fi-netwerk staat al in de lijst.')
                execute(g.db, 'INSERT INTO monitor_wifi_networks(id,ssid,password,hidden,revision) VALUES (?,?,?,?,1)',
                        (str(uuid.uuid4()), ssid, password, int(request.form.get('hidden') == 'yes')))
            elif action == 'monitor_wifi_update':
                network_id = request.form.get('target', '')
                network = query('SELECT * FROM monitor_wifi_networks WHERE id=?', (network_id,), one=True)
                if not network:
                    abort(404)
                ssid = request.form.get('ssid', '').strip()
                password = request.form.get('password', '')
                if not ssid or len(ssid.encode('utf-8')) > 32 or any(ord(char) < 32 or ord(char) == 127 for char in ssid):
                    abort(400, 'Ongeldige Wi-Fi-naam (SSID).')
                if password and not (8 <= len(password.encode('utf-8')) <= 63 or (len(password) == 64 and re.fullmatch(r'[a-fA-F0-9]{64}', password))):
                    abort(400, 'Wi-Fi-wachtwoord moet 8–63 tekens bevatten of 64 hexadecimale tekens zijn.')
                if query('SELECT id FROM monitor_wifi_networks WHERE ssid=? AND id<>?', (ssid, network_id), one=True):
                    abort(409, 'Dit Wi-Fi-netwerk staat al in de lijst.')
                if request.form.get('clear_password') == 'yes':
                    password = ''
                elif not password:
                    password = network['password']
                execute(g.db, 'UPDATE monitor_wifi_networks SET ssid=?,password=?,hidden=?,revision=revision+1 WHERE id=?',
                        (ssid, password, int(request.form.get('hidden') == 'yes'), network_id))
            elif action == 'monitor_wifi_delete':
                if request.form.get('confirm') != 'yes':
                    abort(400, 'Bevestig het verwijderen van het Wi-Fi-netwerk expliciet.')
                execute(g.db, 'DELETE FROM monitor_wifi_networks WHERE id=?', (request.form.get('target', ''),))
            elif action == 'monitor_command':
                device_id, command = request.form.get('target',''), request.form.get('command','')
                if command not in ('os_update','software_update','reboot','shutdown','hostname','password'):
                    abort(400, 'Ongeldige opdracht.')
                if command == 'shutdown' and request.form.get('confirm_shutdown') != 'yes':
                    abort(400, 'Bevestig het uitschakelen expliciet.')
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
        wifi_revision_rows = query('SELECT id,revision FROM monitor_wifi_networks ORDER BY id')
        wifi_revision = hashlib.sha256(json.dumps([(row['id'], int(row['revision'])) for row in wifi_revision_rows], separators=(',', ':')).encode()).hexdigest()[:16]
        return page('Globaal beheer', management=True, sites=sites,
                    users=query('SELECT id,username,global_admin FROM users ORDER BY username'),
                    events=query('SELECT events.*,sites.name AS site_name FROM events JOIN sites ON sites.id=events.site_id ORDER BY sites.name,events.name'),
                    monitors=[dict(x) | {'metadata': json.loads(x['metadata'] or '{}'), 'pending_command': x['pending_command'], 'action_status': json.loads(x['action_status'] or '{}')} for x in query('SELECT d.*,e.name AS event_name,s.name AS site_name FROM monitor_devices d LEFT JOIN events e ON e.id=d.event_id LEFT JOIN sites s ON s.id=e.site_id ORDER BY d.name')],
                    wifi_networks=query("SELECT id,ssid,hidden,CASE WHEN password='' THEN 0 ELSE 1 END AS has_password FROM monitor_wifi_networks ORDER BY ssid"),
                    wifi_revision=wifi_revision,
                    memberships=query("SELECT m.*,u.username,COALESCE(s.name,e.name) AS scope_name,es.name AS event_site FROM memberships m JOIN users u ON u.id=m.user_id LEFT JOIN sites s ON m.role='site' AND s.id=m.scope_id LEFT JOIN events e ON m.role='event' AND e.id=m.scope_id LEFT JOIN sites es ON es.id=e.site_id"))
