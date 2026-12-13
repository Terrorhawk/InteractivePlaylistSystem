"""Owns event row locks and runtime serialization; global context owns connection teardown.

Install after global request hooks. Error responses never persist partially mutated runtime.
"""
from database import DatabaseUnavailable
from runtime_storage import RuntimeStore, defaults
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
        g.runtime_read_poll = request.method == 'GET' and (request.path.endswith(('/state', '/api/modern')))
        if app.config['SQLITE_TEST_PATH']:
            execute(g.db, 'BEGIN' if g.runtime_read_poll else 'BEGIN IMMEDIATE')
        elif g.runtime_read_poll:
            # Keep all relational reads in one MVCC snapshot, even on a READ COMMITTED server.
            execute(g.db, 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        sql = 'SELECT * FROM events WHERE site_id=? AND slug=?'
        event = query(sql + ('' if app.config['SQLITE_TEST_PATH'] or g.runtime_read_poll else ' FOR UPDATE'), (g.site['id'], slug), one=True)
        if not event:
            abort(404)
        g.event = event
        store = RuntimeStore(event['id'], execute, g.db)
        saved = store.load()
        g.runtime_store = store
        ns = saved['namespace'] if saved else defaults()
        saved = saved or {}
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
        session.setdefault('visitor', secrets.token_urlsafe(24))

    @app.after_request
    def persist_event(response):
        b = getattr(g, 'bridge', None)
        if b and response.status_code < 400 and not getattr(g,'runtime_failed',False):
            try:
                state = dict(namespace=b.ns, token=b.token,
                             meta={r['key']: json.loads(r['value']) for r in b.db.execute('SELECT * FROM meta')},
                             commands=[list(r) for r in b.db.execute('SELECT * FROM commands')])
                store = g.runtime_store
                changes = store.changes(state)
                if changes is not None:
                    if g.runtime_read_poll:
                        # Upgrade only changed snapshots, never overwrite a concurrent player/vote.
                        g.db.rollback()
                        if app.config['SQLITE_TEST_PATH']:
                            execute(g.db, 'BEGIN IMMEDIATE')
                        suffix = '' if app.config['SQLITE_TEST_PATH'] else ' FOR UPDATE'
                        latest = query('SELECT revision FROM events WHERE id=?' + suffix, (g.event['id'],), one=True)
                        current = query('SELECT revision FROM runtime_state WHERE event_id=?', (g.event['id'],), one=True)
                        if not latest or latest['revision'] != g.event['revision'] or (current['revision'] if current else 0) != store.revision:
                            return response  # A newer request owns the state; no replay of stale GET effects.
                    store.write(changes)
                    g.db.commit()
            except DatabaseUnavailable:
                return database_unavailable_response(app,app.jinja_env.globals['ips_language'])
        return response

    @app.teardown_request
    def close_bridge(error):
        b = g.pop('bridge', None)
        if b:
            b.db.close()
