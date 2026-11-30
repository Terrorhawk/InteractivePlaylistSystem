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
