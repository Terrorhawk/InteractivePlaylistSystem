"""Per-call catalogue client with bounded network timeouts."""
from flask import current_app

def catalogue():
    app = current_app
    factory = app.config.get('MUSIC_FACTORY')
    if factory:
        return factory()
    from ytmusicapi import YTMusic
    import requests
    class TimedSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault('timeout', 12)
            return super().request(*args, **kwargs)
    return YTMusic(requests_session=TimedSession(), language=app.jinja_env.globals['ips_language'])
