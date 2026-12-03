"""Pure artist/artwork metadata normalization."""
import re
from urllib.parse import urlsplit, urlunsplit

def track_artist(track):
    names = []
    for artist in track.get('artists') or []:
        name = str(artist.get('name') or '').strip() if isinstance(artist, dict) else ''
        # Artist IDs are optional. Ignore play-count labels, not legitimate names without IDs.
        if name and not re.fullmatch(r'[\d.,\s]+(?:[kmb]|mln\.?|miljoen|million)?\s*(?:views|plays|keer afgespeeld|weergaven)', name, re.I):
            if name not in names:
                names.append(name)
    return ', '.join(names)[:240]


def track_artwork(track):
    thumbnails = track.get('thumbnails') or []
    def area(thumbnail):
        if not isinstance(thumbnail, dict):
            return 0
        width, height = thumbnail.get('width'), thumbnail.get('height')
        return width * height if isinstance(width, (int, float)) and isinstance(height, (int, float)) else 0
    for thumbnail in sorted(thumbnails, key=area, reverse=True):
        if not isinstance(thumbnail, dict):
            continue
        url = thumbnail.get('url')
        if not isinstance(url, str):
            continue
        try:
            parts = urlsplit(url)
            if (parts.scheme == 'https' and not parts.username and not parts.password
                    and parts.hostname and parts.hostname.endswith(('.googleusercontent.com', '.ytimg.com'))):
                return url
        except ValueError:
            continue
    return None


def monitor_artwork(url):
    if not url:
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.username or parts.password:
            return None
        host = parts.hostname or ''
        path = parts.path
        if host.endswith('.googleusercontent.com'):
            path = re.sub(r'=w(\d+)-h(\d+)(?=-|$)',
                          lambda match: f'=w{max(1200, int(match[1]))}-h{max(1200, int(match[2]))}', path)
            path = re.sub(r'=s(\d+)(?=-|$)',
                          lambda match: f'=s{max(1200, int(match[1]))}', path)
        elif host.endswith('.ytimg.com'):
            path = re.sub(r'/(?:default|mqdefault|hqdefault|sddefault)\.jpg$', '/maxresdefault.jpg', path)
        else:
            return None
        return urlunsplit(parts._replace(path=path))
    except ValueError:
        return None
