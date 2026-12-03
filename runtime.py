"""Event player protocol registration. Global and event hooks own database lifecycle."""
import hashlib
from flask import Blueprint, g, request, session, jsonify, abort
from werkzeug.local import LocalProxy
from protocol.ips_remote import Conflict, same_secret
from protocol.player_v6 import install as install_v6
from event_store import install_event_store
from visitor_routes import install_visitors
# Preserve existing Python imports used by tools/tests while HTTP contracts stay unchanged.
from media import track_artist, track_artwork, monitor_artwork
from playback import EventBridge, sync_fallback

def install_runtime(app, connect, execute, query, allowed, page):
    api = Blueprint('event_player', __name__, url_prefix='/<slug>')
    bridge = LocalProxy(lambda: g.bridge)

    @api.url_value_preprocessor
    def consume_slug(endpoint, values):
        if values:
            values.pop('slug', None)

    install_event_store(app, execute, query)

    def admin_required():
        if not allowed(event=g.event):
            abort(403)

    def run(function):
        try:
            return jsonify(function())
        except Conflict as exc:
            return jsonify(error=str(exc)), 409
        except (ValueError, TypeError, KeyError) as exc:
            return jsonify(error=str(exc)), 400

    @api.before_request
    def player_auth():
        if request.endpoint in {'event_player.manage', 'event_player.manage_command', 'event_player.make_pair'}:
            admin_required()
            if request.method == 'POST' and not same_secret(request.headers.get('X-CSRF-Token', ''), session.get('csrf', '!')):
                abort(403)
            return
        if request.endpoint == 'event_player.claim_pair':
            return
        supplied = request.headers.get('Authorization', '')
        if not same_secret(supplied, 'Bearer '+bridge.token):
            digest = hashlib.sha256(supplied[7:].encode()).hexdigest() if supplied.startswith('Bearer ') else ''
            revoked = bridge.get('revoked_player_tokens', {})
            if digest in revoked and request.path.endswith(('/sync', '/command')):
                return jsonify(bridge.response(command=dict(id=revoked[digest], action='stop', expiresAt=bridge.now()+15000),
                    config=dict(version='revoked', tracks=[], online=False, automatic=False, nextIndex=0), revoked=True, activePlayer=False, reconnectAccepted=True))
            return jsonify(error='unauthorized'), 401
        if request.headers.get('X-IPS-Event') != bridge.event:
            return jsonify(error='event-mismatch'), 403
        try:
            bridge.bind(request.headers.get('X-IPS-Player-ID', ''))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Conflict as exc:
            return jsonify(error=str(exc), activePlayer=False), 409

    @api.get('/api/ips/v1/manage')
    def manage():
        scheme = 'https' if app.config['SESSION_COOKIE_SECURE'] else request.scheme
        return jsonify({**bridge.snapshot(), 'pairingToken': bridge.token, 'serverUrl': scheme+'://'+request.host+'/'+g.event['slug']})

    @api.post('/api/ips/v1/manage/command')
    def manage_command():
        return run(lambda: bridge.command(request.get_json(silent=True)))

    @api.post('/api/ips/v1/status')
    def status():
        return run(lambda: bridge.status(request.get_json(silent=True)))

    @api.get('/api/ips/v1/command')
    def command():
        return run(lambda: bridge.response(command=bridge.pending()))

    @api.post('/api/ips/v1/ack')
    def ack():
        return run(lambda: bridge.ack(request.get_json(silent=True)))

    install_v6(api, bridge, run)
    app.register_blueprint(api)

    install_visitors(app, bridge, allowed, page, admin_required)
