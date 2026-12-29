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
        elif event is not None and 'settings' not in event.keys():
            # A compact API request may still render an HTML error page.
            event = query('SELECT * FROM events WHERE id=?', (event['id'],), one=True)
        settings = json.loads(event['settings']) if event else {}
        colors, show_qr = event_layout(settings)
        background = monitor_background(settings)
        return dict(monitor_settings=monitor_settings(settings), layout_colors=colors, monitor_qr=show_qr,
                    monitor_animation=background != 'static', monitor_background=background, new_year=new_year_settings(settings))

    def page(title, **data):
        if data.get('login'):
            return render_template('login.html',event_name=g.site['name'] if getattr(g,'site',None) else 'IPS',back_url='/',csrf=session['csrf'],error=translate(data.get('message'),language))
        return render_template('page.html', title=title if data.get('event') else translate(title,language), rules=RULES, admin_path=admin_path,
                               csrf=session['csrf'], **data)
    return page
