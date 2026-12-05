"""Validated per-event presentation settings."""
import re

COLORS = {
    'background': ('Achtergrond', '#101418'),
    'panel': ('Panelen', '#1a2127'),
    'border': ('Randen', '#303b44'),
    'text': ('Tekst', '#f5f7f8'),
    'muted': ('Secundaire tekst', '#a8b5bf'),
    'accent': ('Basiskleur / accent', '#b7f36b'),
    'button_text': ('Tekst op accentknoppen', '#17210f'),
    'disc_text': ('Muziekicoon', '#15210c'),
    'secondary': ('Secundaire knoppen', '#2d3943'),
    'vote_button': ('Stemknoppen', '#2c3942'),
    'vote_text': ('Tekst op stemknoppen', '#ffffff'),
    'input_border': ('Invoervelden', '#46545f'),
    'notice': ('Meldingen achtergrond', '#342d1e'),
    'notice_border': ('Meldingen rand', '#8f7338'),
    'error': ('Foutmeldingen', '#ffb4a9'),
    'playing': ('Playerverloop', '#25352a'),
    'glow': ('Monitor lichteffect', '#557c40'),
    'waveform_secondary': ('Tweede kleur waveform', '#6bb8f3'),
    'offline': ('Offline achtergrond', '#000000'),
    'qr_background': ('QR achtergrond', '#ffffff'),
    'qr_foreground': ('QR voorgrond', '#000000'),
}


def event_layout(settings):
    saved = settings.get('layout', {})
    if not isinstance(saved, dict):
        saved = {}
    colors = {}
    for key, (_, default) in COLORS.items():
        value = saved.get(key, default)
        colors[key] = value if isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value) else default
    return colors, bool(saved.get('monitor_qr', True))


def monitor_background(settings):
    saved = settings.get('layout', {})
    if not isinstance(saved, dict): return 'static'
    mode = saved.get('monitor_background')
    if mode in ('static', 'drift', 'color'): return mode
    return 'drift' if saved.get('monitor_animation', False) else 'static'


MONITOR_TIMING = {'drift_seconds': (75, 10, 300), 'color_seconds': (24, 4, 120)}


def monitor_settings(settings):
    saved = settings.get('layout', {})
    if not isinstance(saved, dict): saved = {}
    result = {}
    for key, (default, low, high) in MONITOR_TIMING.items():
        value = saved.get('waveform_'+key, default)
        result[key] = value if type(value) is int and low <= value <= high else default
    offline = settings.get('offline_text', '')
    result['offline_text'] = offline if isinstance(offline, str) and offline != 'Jukebox offline op dit moment' else ''
    live = saved.get('monitor_live_text', '')
    result['live_text'] = live if isinstance(live, str) else ''
    return result


# Integer settings shared by form validation and both local renderers.
FIREWORK_FIELDS = {
    'fps': ('Beelden per seconde', 5, 30),
    'scale': ('Renderresolutie (%)', 20, 100),
    'explosion_size': ('Explosiegrootte (%)', 50, 250),
    'rocket_size': ('Vuurpijlgrootte (%)', 50, 250),
    'spark_size': ('Vonkgrootte (%)', 50, 300),
    'spark_brightness': ('Helderheid vonken (%)', 50, 250),
    'particles': ('Vonken per explosie', 10, 100),
    'max_particles': ('Maximaal aantal vonken', 50, 500),
    'max_rockets': ('Maximaal gelijktijdige explosies/vuurpijlen', 1, 2),
    'interval': ('Pauze tussen lanceringen (ms)', 400, 6000),
}
FIREWORK_DEFAULTS = {
    'light': dict(fps=20, scale=50, explosion_size=100, rocket_size=100, spark_size=100, spark_brightness=100, particles=32, max_particles=64, max_rockets=2, interval=2300),
    'original': dict(fps=25, scale=60, explosion_size=100, rocket_size=100, spark_size=100, spark_brightness=100, particles=50, max_particles=250, max_rockets=2, interval=1400),
}


def fireworks_settings(saved):
    result = {}
    for mode, defaults in FIREWORK_DEFAULTS.items():
        values = saved.get(mode, {}) if isinstance(saved, dict) else {}
        if not isinstance(values, dict): values = {}
        result[mode] = {key: values[key] if type(values.get(key)) is int and low <= values[key] <= high else defaults[key]
                        for key, (_, low, high) in FIREWORK_FIELDS.items()}
    return result


def new_year_settings(settings):
    saved = settings.get('layout', {}).get('new_year', {})
    return dict(enabled=bool(saved.get('enabled', False)), start=saved.get('start', '23:30'), text=saved.get('text', ''),
                minutes=saved.get('minutes', 15), timezone=saved.get('timezone', 'Europe/Amsterdam'),
                mode=saved.get('mode', 'annual'), begins=saved.get('begins', ''), target=saved.get('target', ''),
                greeting=saved.get('greeting', 'HAPPY NEW YEAR'), subtitle=saved.get('subtitle'), effect=saved.get('effect', 'light'),
                fireworks=fireworks_settings(saved.get('fireworks', {})))


def new_year_schedule(settings, now=None):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    config = new_year_settings(settings)
    zone = ZoneInfo(config['timezone'])
    now = now or datetime.now(zone)
    test = settings.get('layout', {}).get('new_year_test', {})
    if test and test.get('start', 0) <= now.timestamp()*1000 < test.get('end', 0):
        return dict(test, fireworks=fireworks_settings(test.get('fireworks', config['fireworks'])))
    local = now.astimezone(zone)
    # During January 1 use this midnight, so the celebration remains active.
    year = local.year if local.month == 1 and local.day == 1 else local.year + 1
    midnight = datetime(year, 1, 1, tzinfo=zone)
    hour, minute = map(int, config['start'].split(':'))
    start = (midnight - timedelta(days=1)).replace(hour=hour, minute=minute)
    if config['mode'] == 'custom':
        if not config['begins'] or not config['target']:
            return dict(enabled=False)
        start = datetime.fromisoformat(config['begins']).replace(tzinfo=zone)
        midnight = datetime.fromisoformat(config['target']).replace(tzinfo=zone)
        year = midnight.year
    end = midnight + timedelta(minutes=config['minutes'])
    return dict(enabled=config['enabled'], start=start.timestamp()*1000,
                midnight=midnight.timestamp()*1000, end=end.timestamp()*1000,
                year=year, timezone=config['timezone'], text=config['text'], greeting=config['greeting'],
                effect=config['effect'], fireworks=config['fireworks'], showYear=config['mode'] == 'annual',
                secondaryText=(config['subtitle'].replace('{year}',str(year)) if config['subtitle'] is not None else str(year) if config['mode']=='annual' else ''))
