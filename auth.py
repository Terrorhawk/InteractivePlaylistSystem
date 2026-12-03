"""Authorization always queries current memberships; no session role cache."""
from flask import g, abort

def make_access(query):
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
    return allowed, require_global
