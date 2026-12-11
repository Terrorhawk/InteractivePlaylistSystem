"""Owns event row locks and runtime serialization; global context owns connection teardown.

Install after global request hooks. Error responses never persist partially mutated runtime.
"""
from database import DatabaseUnavailable
from request_context import database_unavailable_response
import json
import secrets
import time
from flask import g, request, session, abort
from playback import EventBridge, sync_fallback

def install_event_store(app, execute, query):
    paths = {'music', 'monitor', 'search', 'add', 'vote', 'control', 'fallback', 'adjust', 'remove', 'state', 'ips-pair', 'admin', 'upvote', 'downvote'}
    @app.before_request
    def load_event():
        if request.path.startswith('/api/monitor/v1/'):
            return
        parts = request.path.strip('/').split('/')
        if not (parts[0] and len(parts) == 1 and request.path.endswith('/') or len(parts) > 1 and (parts[1] in paths or parts[1] == 'api')):
            return
        slug = parts[0]
        if len(parts)>1 and parts[1]=='admin' and len(parts)==2:
            return  # Settings/setup handler, or redirect to music for an existing event.
        if not g.site:
            abort(404)
        # Discard the initial read snapshot before acquiring a current row lock.
        g.db.rollback()
        if app.config['SQLITE_TEST_PATH']:
            execute(g.db, 'BEGIN IMMEDIATE')
        sql = 'SELECT * FROM events WHERE site_id=? AND slug=?'
        event = query(sql + ('' if app.config['SQLITE_TEST_PATH'] else ' FOR UPDATE'), (g.site['id'], slug), one=True)
        if not event:
            abort(404)
        g.event = event
        stored = query('SELECT payload FROM event_runtime WHERE event_id=?' + ('' if app.config['SQLITE_TEST_PATH'] else ' FOR UPDATE'), (event['id'],), one=True)
        saved = json.loads(stored['payload']) if stored else {}
        ns = saved.get('namespace') or dict(queue=[], fallback_tracks=[], fallback_index=0, current_track=None, IS_ONLINE=True,
                                          visitor_offline=False, stats_data={'plays': []}, votes=[], requests=[], catalogue={}, adjustments={}, playlists=[])
        ns['settings'] = json.loads(event['settings'])
        b = EventBridge(ns, ':memory:', saved.get('token') or secrets.token_urlsafe(32), event['id'], clock=app.config.get('CLOCK', time.time))
        for key, value in saved.get('meta', {}).items():
            b.put(key, value)
        for row in saved.get('commands', []):
            b.db.execute('INSERT INTO commands VALUES (?,?,?,?,?)', row)
        b.token = b.get('active_player_token') or b.token
        sync_fallback(b)
        b.cleanup()
        g.bridge = b
        g.runtime_exists = bool(stored)
        session.setdefault('visitor', secrets.token_urlsafe(24))

    @app.after_request
    def persist_event(response):
        b = getattr(g, 'bridge', None)
        if b and response.status_code < 400 and not getattr(g,'runtime_failed',False):
            try:
                state = dict(namespace=b.ns, token=b.token,
                             meta={r['key']: json.loads(r['value']) for r in b.db.execute('SELECT * FROM meta')},
                             commands=[list(r) for r in b.db.execute('SELECT * FROM commands')])
                data = json.dumps(state, ensure_ascii=False)
                if g.runtime_exists:
                    execute(g.db, 'UPDATE event_runtime SET payload=? WHERE event_id=?', (data, g.event['id']))
                else:
                    execute(g.db, 'INSERT INTO event_runtime VALUES (?,?)', (g.event['id'], data))
                g.db.commit()
            except DatabaseUnavailable:
                return database_unavailable_response(app,app.jinja_env.globals['ips_language'])
        return response

    @app.teardown_request
    def close_bridge(error):
        b = g.pop('bridge', None)
        if b:
            b.db.close()
