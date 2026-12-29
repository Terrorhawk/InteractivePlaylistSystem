"""Site defaults and event management routes."""
from configuration import RULES, RESERVED
import json
import re
import uuid

from flask import abort, g, redirect, request
from i18n import translate


def install_events(app, query, execute, allowed, page, language, admin_path):
    def set_default(site_id, event_id):
        if event_id:
            event=query('SELECT id FROM events WHERE id=? AND site_id=?', (event_id,site_id),one=True)
            if not event:
                abort(400,'Kies een event dat bij deze site hoort.')
        execute(g.db,'DELETE FROM site_defaults WHERE site_id=?',(site_id,))
        if event_id:
            execute(g.db,'INSERT INTO site_defaults VALUES (?,?)',(site_id,event_id))

    @app.route('/site/settings',methods=['GET','POST'])
    def site_settings():
        if not g.site:
            abort(404)
        if not g.user:
            return redirect('/site/login')
        if not allowed(site=g.site['id']):
            abort(403)
        if request.method=='POST':
            set_default(g.site['id'],request.form.get('default_event',''))
            g.db.commit()
            return redirect('/site/settings')
        selected=query('SELECT event_id FROM site_defaults WHERE site_id=?',(g.site['id'],),one=True)
        return page(translate('Sitebeheer',language)+' · '+g.site['name'],site_settings=True,
                    site_events=query('SELECT id,name FROM events WHERE site_id=? ORDER BY name',(g.site['id'],)),
                    default_event=selected['event_id'] if selected else '')

    @app.get('/')
    def index():
        selected=query('SELECT e.slug FROM site_defaults d JOIN events e ON e.id=d.event_id AND e.site_id=d.site_id WHERE d.site_id=?',(g.site['id'],),one=True) if g.site else None
        if selected:
            return redirect('/'+selected['slug']+'/')
        if not g.user:
            return page('Welkom', message='Open de directe link van je event.')
        events=query('SELECT * FROM events WHERE site_id=?', (g.site['id'],)) if g.site else []
        return page('Events', events=[e for e in events if allowed(event=e)], overview=True)
    @app.route('/<slug>/settings', methods=['GET', 'POST'])
    @app.route('/<slug>/admin', methods=['GET', 'POST'])
    def event_admin(slug):
        if not g.site:
            abort(404)
        event = query('SELECT * FROM events WHERE site_id=? AND slug=?', (g.site['id'], slug), one=True)
        if not g.user:
            return redirect('/'+slug+'/login')
        if not allowed(event=event, site=g.site['id']):
            abort(403)
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', slug) or slug in RESERVED or slug == admin_path[1:]:
            abort(400, 'Deze eventslug is gereserveerd of ongeldig.')
        if event and request.path.endswith('/admin') and request.method=='GET':
            return redirect('/'+slug+'/music')
        if request.method == 'POST':
            name = request.form.get('name', '').strip()
            if not name or len(name) > 120:
                abort(400, 'Eventnaam vereist, maximaal 120 tekens.')
            previous=json.loads(event['settings']) if event else {}
            settings = dict(previous)
            offline_text=request.form.get('offline_text',previous.get('offline_text','')).strip()
            if len(offline_text)>300:
                abort(400,'Offlinetekst mag maximaal 300 tekens bevatten.')
            settings['offline_text']=offline_text or 'Jukebox offline op dit moment'
            for key, (label, default, low, high) in RULES.items():
                try:
                    value = int(request.form.get(key, ''))
                except ValueError:
                    abort(400, label + ': vul een geheel getal in.')
                if not low <= value <= high:
                    abort(400, f'{label}: gebruik {low} t/m {high}.')
                settings[key] = value
            if not event:
                if request.form.get('confirm') != 'yes':
                    abort(400, 'Bevestig expliciet dat je dit event wilt aanmaken.')
                execute(g.db, 'INSERT INTO events VALUES (?,?,?,?,?,1)', (str(uuid.uuid4()), g.site['id'], slug, name, json.dumps(settings)))
            else:
                cursor = execute(g.db, 'UPDATE events SET name=?,settings=?,revision=revision+1 WHERE id=? AND revision=?',
                                 (name, json.dumps(settings), event['id'], request.form.get('revision', '')))
                if cursor.rowcount != 1:
                    abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
                if settings['fallback_max_minutes'] != previous.get('fallback_max_minutes'):
                    from playback import EventBridge, sync_fallback
                    from runtime_storage import RuntimeStore

                    # The settings UPDATE holds the event lock until both changes commit.
                    store = RuntimeStore(event['id'], execute, g.db)
                    saved = store.load(lazy=True)
                    if saved:
                        store.ns['settings'] = settings
                        bridge = EventBridge(store.ns, ':memory:', store.token, event['id'], store=store)
                        try:
                            sync_fallback(bridge)
                            changes = store.plan(bridge)
                            if changes:
                                store.write(changes)
                        finally:
                            bridge.db.close()
            g.db.commit()
            return redirect(request.path)
        return page(event['name'] if event else translate('Nieuw event',language)+': '+slug, event_form=True, event=event,
                    settings=json.loads(event['settings']) if event else {k:v[1] for k,v in RULES.items()})
    @app.get('/<slug>/')
    def public(slug):
        return app.view_functions['music'](slug)
