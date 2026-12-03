"""Global request context, CSRF, headers, errors and database teardown. Install before event hooks."""
import secrets

from flask import abort, g, jsonify, redirect, request, session
from i18n import translate


def install_context(app, connect, query, admin_host, admin_path, language, page):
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
