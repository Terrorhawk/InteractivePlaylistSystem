"""Environment configuration and event rule definitions; no database mutations."""
import os
import re
from urllib.parse import urlsplit
from i18n import translate
from release_info import VERSION, RELEASES_URL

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


def configure(app, config=None):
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
    # TLS may terminate at the reverse proxy. Preserve the original Host.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_port=0, x_prefix=0)
    admin_host = admin.netloc.lower()
    return language, admin_path, admin_host
