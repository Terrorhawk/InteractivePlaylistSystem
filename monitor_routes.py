"""Monitor device API and authenticated screen fragments."""
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timezone

from flask import abort, g, jsonify, render_template, request, session
from release_info import VERSION, version_key
from werkzeug.security import check_password_hash, generate_password_hash


def install_monitors(app, query, execute, admin_path):
    from device_records import adapters
    query,execute=adapters(query,execute)
    def wifi_profiles():
        rows = query('SELECT id,ssid,password,hidden,revision FROM monitor_wifi_networks ORDER BY id')
        profiles = [dict(id=row['id'], ssid=row['ssid'], password=row['password'],
                         hidden=bool(row['hidden']), revision=int(row['revision'])) for row in rows]
        revision_data = json.dumps([(row['id'], row['revision']) for row in profiles], separators=(',', ':'))
        revision = hashlib.sha256(revision_data.encode()).hexdigest()[:16]
        return profiles, revision

    @app.get('/health/live')
    def health_live():
        return {'status':'alive','version':VERSION}

    @app.get('/health')
    def health():
        query('SELECT 1')
        return {'status': 'ok', 'version': VERSION, 'playerSupported': True}

    @app.get('/api/monitor/v1/time')
    def monitor_time():
        import time
        response = jsonify(serverTime=time.time()*1000)
        response.headers['Cache-Control'] = 'no-store'
        return response

    def device_auth(device_id,fields="*"):
        from datetime import datetime, timezone
        device = query('SELECT '+fields+' FROM monitor_devices WHERE id=?', (device_id,), one=True)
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
        supplied = data.get('enrollment_secret', '')
        if supplied and (not isinstance(supplied, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43,128}', supplied)):
            abort(400, 'Ongeldig registratiegeheim.')
        if supplied and not request.is_secure and not app.config.get('TESTING'):
            abort(403, 'HTTPS vereist voor herhaalbare registratie.')
        device = query('SELECT * FROM monitor_devices WHERE id=?', (device_id,), one=True)
        if device:
            # A retry can recover a response lost after the original insert.
            if supplied and check_password_hash(device['secret_hash'], supplied):
                return jsonify(id=device_id, secret=supplied, command=None), 200
            abort(409, 'Dit apparaat is al gekoppeld.')
        secret = supplied or secrets.token_urlsafe(32)
        execute(g.db, 'INSERT INTO monitor_devices(id,secret_hash,name,event_id,last_seen,metadata,pending_command,ssh_password) VALUES (?,?,?,NULL,NULL,?,?,?)',
                (device_id, generate_password_hash(secret), name, json.dumps({}), None, initial_password or None))
        g.db.commit()
        return jsonify(id=device_id, secret=secret, command=None), 201

    @app.post('/api/monitor/v1/<device_id>/heartbeat')
    def monitor_heartbeat(device_id):
        device = device_auth(device_id)
        data = request.get_json(silent=True) or {}
        metadata = {k: str(data.get(k, ''))[:300] for k in ('hostname','model','serial','mac','ip','network','interface','os','os_version','monitor_version','arch','ram','updates','wifi_profiles_revision')}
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
        device = device_auth(device_id,fields='id,secret_hash,event_id')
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
        event_config = {'url': request.scheme + '://' + host + '/' + slug + '/monitor'} if host else None
        if not request.is_secure and not app.config.get('TESTING'):
            return jsonify(event=event_config, wifi_profile_security='https_required')
        profiles, revision = wifi_profiles()
        return jsonify(event=event_config, wifi_profiles=profiles, wifi_profiles_revision=revision)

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
        if filename not in ('agent.py', 'launcher.py', 'jobs.py', 'overlay_update.py', 'restore_state.py', 'register.py', 'ips-help', 'display-mode.sh', 'setup.html', 'install.sh', 'update.sh',
                            'ips-display.plymouth', 'ips-display.script', 'ips-plymouth-1280x720.png',
                            'ips-plymouth-cover.png', 'ips-plymouth-track.png', 'ips-plymouth-fill.png'):
            abort(404)
        return send_from_directory(os.path.join(os.path.dirname(__file__), 'raspberry-pi'), filename, conditional=True)

    @app.get(admin_path+'/screens-state')
    def screens_state():
        if not g.user or not g.user['global_admin']:
            abort(403)
        monitors = [dict(x) | {'metadata': json.loads(x['metadata'] or '{}'),
                              'action_status': json.loads(x['action_status'] or '{}')}
                    for x in query('SELECT d.*,e.name AS event_name FROM monitor_devices d LEFT JOIN events e ON e.id=d.event_id ORDER BY d.name')]
        profiles, revision = wifi_profiles()
        networks = [dict(id=row['id'], ssid=row['ssid'], hidden=bool(row['hidden']),
                         has_password=bool(row['password'])) for row in profiles]
        events = query('SELECT e.*,s.name AS site_name FROM events e JOIN sites s ON s.id=e.site_id ORDER BY s.name,e.name')
        response = app.make_response(render_template('screens.html', monitors=monitors, events=events,
                                                     wifi_networks=networks, wifi_revision=revision, csrf=session['csrf']))
        response.headers['Cache-Control'] = 'no-store'
        return response
