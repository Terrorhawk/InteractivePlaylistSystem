"""Template context and page rendering."""
from offline_format import offline_html
from configuration import RULES
import json

from flask import g, render_template, request, session
from i18n import translate
from layout import event_layout, new_year_settings, monitor_background, monitor_settings


def install_presentation(app, query, language, admin_path):
    app.jinja_env.filters['offline_html'] = offline_html
    @app.context_processor
    def theme_context():
        event = getattr(g, 'event', None)
        if event is None and getattr(g, 'site', None) and request.view_args and request.view_args.get('slug'):
            event = query('SELECT * FROM events WHERE site_id=? AND slug=?',
                          (g.site['id'], request.view_args['slug']), one=True)
        colors, show_qr = event_layout(json.loads(event['settings']) if event else {})
        return dict(monitor_settings=monitor_settings(json.loads(event['settings']) if event else {}), layout_colors=colors, monitor_qr=show_qr, monitor_animation=monitor_background(json.loads(event['settings']) if event else {}) != 'static', monitor_background=monitor_background(json.loads(event['settings']) if event else {}), new_year=new_year_settings(json.loads(event['settings']) if event else {}))

    def page(title, **data):
        if data.get('login'):
            return render_template('login.html',event_name=g.site['name'] if getattr(g,'site',None) else 'IPS',back_url='/',csrf=session['csrf'],error=translate(data.get('message'),language))
        return render_template('page.html', title=title if data.get('event') else translate(title,language), rules=RULES, admin_path=admin_path,
                               csrf=session['csrf'], **data)
    return page
