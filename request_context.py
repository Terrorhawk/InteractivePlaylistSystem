"""Global request context, CSRF, headers, errors and database teardown. Install before event hooks."""
import secrets
from urllib.parse import urlsplit
import pymysql
from database import DatabaseUnavailable, temporary_database_error

from flask import abort, g, jsonify, redirect, request, session, Response
from i18n import translate


def database_unavailable_response(app,language):
    g.runtime_failed=True;g.database_failed=True
    message=translate('Database tijdelijk niet bereikbaar. We proberen automatisch opnieuw.',language)
    if request.is_json or request.accept_mimetypes.best=='application/json' or '/api/' in request.path or request.path.endswith('/state') or request.path.endswith('/screens-state') or request.path=='/health':
        response=jsonify(error=message,code='database_unavailable',retryAfter=5)
        response.status_code=503
    else:
        recovery=request.full_path if request.query_string else request.path
        if request.method!='GET':
            try:previous=urlsplit(request.referrer or '')
            except ValueError:previous=urlsplit('/')
            recovery=(previous.path or '/')+('?' +previous.query if previous.query else '') if previous.netloc==request.host else '/'
        # Bypass Flask's normal template context: it may query the unavailable DB.
        html=app.jinja_env.get_template('database_unavailable.html').render(message=message,recovery_url=recovery,unconfirmed=request.method!='GET')
        response=Response(html,status=503,mimetype='text/html')
    response.headers['Retry-After']='5';response.headers['Cache-Control']='no-store'
    return response


def install_context(app, connect, query, admin_host, admin_path, language, page, availability=None):
    @app.before_request
    def context():
        if request.path.endswith('/messages'):
            request.max_content_length = 2*1024*1024+65536
        if request.method=='GET' and request.endpoint in ('health_live','monitor_time','monitor_software'):
            return None
        if availability:availability.ensure_ready()
        g.db = connect()
        user_id = session.get('user_id')
        g.user = query('SELECT id,username,global_admin FROM users WHERE id=?', (user_id,), one=True) if user_id else None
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
            try:db.rollback()
            except (DatabaseUnavailable,pymysql.Error):pass
            finally:db.close()
    @app.after_request
    def headers(response):
        if availability and getattr(g,'db',None) and not getattr(g,'database_failed',False) and response.status_code<500:
            availability.healthy()
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if request.endpoint=='message_image' and response.status_code in (200,304) else 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        return response
    @app.errorhandler(DatabaseUnavailable)
    def database_offline(error):
        return database_unavailable_response(app,language)

    @app.errorhandler(pymysql.OperationalError)
    @app.errorhandler(pymysql.InterfaceError)
    def driver_error(error):
        if not temporary_database_error(error):raise error
        try:availability.fail(error)
        except DatabaseUnavailable:pass
        return database_unavailable_response(app,language)

    @app.errorhandler(413)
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
