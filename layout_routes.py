"""Event appearance and countdown settings; uses the request-owned database."""
import json
import re
from datetime import datetime, timezone

from flask import abort, g, redirect, render_template, request, session
from layout import COLORS, new_year_settings, FIREWORK_FIELDS, monitor_settings, MONITOR_TIMING


def install_layout(app, query, execute, allowed):
    @app.route('/<slug>/layout', methods=['GET', 'POST'])
    def layout_settings(slug):
        if not g.site:
            abort(404)
        event = query('SELECT * FROM events WHERE site_id=? AND slug=?', (g.site['id'], slug), one=True)
        if not event:
            abort(404)
        if not g.user:
            return redirect('/'+slug+'/login')
        if not allowed(event=event):
            abort(403)
        settings = json.loads(event['settings'])
        if request.method == 'POST':
            action = request.form.get('action')
            tuning = new_year_settings(settings)['fireworks']
            if action != 'new_year_test_stop':
                for mode, values in tuning.items():
                    for key, (_, low, high) in FIREWORK_FIELDS.items():
                        try:
                            value = int(request.form.get('fireworks_'+mode+'_'+key, values[key]))
                            if not low <= value <= high: raise ValueError()
                        except (ValueError, TypeError):
                            abort(400, 'Ongeldige vuurwerkinstellingen.')
                        values[key] = value
            if action in ('new_year_test', 'new_year_test_stop'):
                from datetime import datetime
                from zoneinfo import ZoneInfo
                from time import time
                layout = settings.setdefault('layout', {})
                if action == 'new_year_test':
                    stamp = int(time()*1000)
                    text = request.form.get('new_year_text', new_year_settings(settings)['text']).strip()
                    if len(text) > 160:
                        abort(400, 'Countdowntekst is te lang (maximaal 160 tekens).')
                    saved_countdown = new_year_settings(settings)
                    zone = ZoneInfo(saved_countdown['timezone'])
                    effect = request.form.get('new_year_effect', saved_countdown['effect'])
                    if effect not in ('light', 'original'):
                        abort(400)
                    greeting = request.form.get('new_year_greeting', saved_countdown['greeting']).strip() or 'HAPPY NEW YEAR'
                    subtitle = request.form.get('new_year_subtitle', saved_countdown['subtitle'])
                    if len(greeting) > 160 or (subtitle is not None and len(subtitle) > 160):
                        abort(400)
                    layout['new_year_test'] = dict(enabled=True, start=stamp, midnight=stamp+10000,
                                                   end=stamp+40000, year=datetime.now(zone).year+1, text=text,
                                                   greeting=greeting, effect=effect, fireworks=tuning, showYear=saved_countdown['mode']=='annual',
                                                   secondaryText=subtitle.replace('{year}',str(datetime.now(zone).year+1)) if subtitle is not None else str(datetime.now(zone).year+1) if saved_countdown['mode']=='annual' else '')
                else:
                    layout.pop('new_year_test', None)
                cursor = execute(g.db, 'UPDATE events SET settings=?,revision=revision+1 WHERE id=? AND revision=?',
                                 (json.dumps(settings), event['id'], request.form.get('revision', '')))
                if cursor.rowcount != 1:
                    abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
                g.db.commit()
                return redirect(request.path+'?test='+('started' if action == 'new_year_test' else 'stopped'))
            background = request.form.get('monitor_background', 'drift' if request.form.get('monitor_animation') == 'yes' else 'static')
            if background not in ('static', 'drift', 'color'):
                abort(400, 'Ongeldig achtergrondeffect.')
            monitor_options = monitor_settings(settings)
            offline_text = request.form.get('offline_text', settings.get('offline_text', '')).strip()
            live_text = request.form.get('monitor_live_text', monitor_options['live_text']).strip()
            if len(offline_text) > 300 or len(live_text) > 300:
                abort(400, 'Monitortekst mag maximaal 300 tekens bevatten.')
            for key, (_, low, high) in MONITOR_TIMING.items():
                try:
                    value = int(request.form.get('waveform_'+key, monitor_options[key]))
                    if not low <= value <= high: raise ValueError()
                except (ValueError, TypeError):
                    abort(400, 'Ongeldige waveform-snelheid.')
                monitor_options[key] = value
            colors = {}
            for key in COLORS:
                value = request.form.get(key, '')
                if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                    abort(400, 'Ongeldige kleur.')
                colors[key] = value
            countdown_text = request.form.get('new_year_text', '').strip()
            if len(countdown_text) > 160:
                abort(400, 'Countdowntekst is te lang (maximaal 160 tekens).')
            start = request.form.get('new_year_start', '23:30')
            if not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', start):
                abort(400, 'Ongeldige starttijd.')
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            try:
                minutes = int(request.form.get('new_year_minutes', '15'))
                if not 1 <= minutes <= 120:
                    raise ValueError()
                timezone = request.form.get('new_year_timezone', 'Europe/Amsterdam')
                ZoneInfo(timezone)
            except (ValueError, ZoneInfoNotFoundError):
                abort(400, 'Ongeldige duur of tijdzone.')
            mode = request.form.get('new_year_mode', 'annual')
            effect = request.form.get('new_year_effect', 'light')
            greeting = request.form.get('new_year_greeting', 'HAPPY NEW YEAR').strip() or 'HAPPY NEW YEAR'
            subtitle = request.form.get('new_year_subtitle')
            if subtitle is not None and len(subtitle) > 160:
                abort(400, 'Tweede regel is te lang.')
            begins = request.form.get('new_year_begins', '')
            target = request.form.get('new_year_target', '')
            if mode not in ('annual', 'custom') or effect not in ('light', 'original') or len(greeting) > 160:
                abort(400, 'Ongeldige countdowninstellingen.')
            if mode == 'custom':
                from datetime import datetime
                try:
                    dates = [datetime.strptime(value, '%Y-%m-%dT%H:%M') for value in (begins, target)]
                    # Reject nonexistent or ambiguous local times around daylight-saving changes.
                    from datetime import timezone as datetime_timezone
                    zone = ZoneInfo(timezone)
                    for date in dates:
                        if date.replace(tzinfo=zone).astimezone(datetime_timezone.utc).astimezone(zone).replace(tzinfo=None) != date:
                            raise ValueError()
                        if date.replace(tzinfo=zone, fold=0).utcoffset() != date.replace(tzinfo=zone, fold=1).utcoffset():
                            raise ValueError()
                    if dates[0] >= dates[1]:
                        raise ValueError()
                except ValueError:
                    abort(400, 'Kies geldige datums en een startmoment voor het doelmoment.')
            preview = settings.get('layout', {}).get('new_year_test')
            if preview:
                # Keep the existing test timeline, but apply newly saved visual settings.
                preview = {**preview, 'effect': effect, 'fireworks': tuning}
            settings['offline_text'] = offline_text
            settings['layout'] = {**({'new_year_test': preview} if preview else {}), **colors, 'monitor_qr': request.form.get('monitor_qr') == 'yes',
                                  'monitor_animation': background != 'static', 'monitor_background': background,
                                  'monitor_live_text': live_text,
                                  'waveform_drift_seconds': monitor_options['drift_seconds'],
                                  'waveform_color_seconds': monitor_options['color_seconds'],
                                  'new_year': dict(enabled=request.form.get('new_year_enabled') == 'yes',
                                                   start=start, minutes=minutes, timezone=timezone, text=countdown_text,
                                                   mode=mode, begins=begins, target=target, greeting=greeting, effect=effect, subtitle=subtitle, fireworks=tuning)}
            cursor = execute(g.db, 'UPDATE events SET settings=?,revision=revision+1 WHERE id=? AND revision=?',
                             (json.dumps(settings), event['id'], request.form.get('revision', '')))
            if cursor.rowcount != 1:
                abort(409, 'Instellingen zijn ondertussen gewijzigd. Herlaad de pagina.')
            g.db.commit()
            return redirect(request.path)
        return render_template('layout.html', event=event, csrf=session['csrf'], color_settings=COLORS, firework_fields=FIREWORK_FIELDS)
