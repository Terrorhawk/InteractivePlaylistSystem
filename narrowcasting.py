"""Per-event announcement settings, validation and deterministic monitor windows."""
import re
from urllib.parse import urlsplit
from offline_format import offline_html

MAX_IMAGE = 2*1024*1024


def image_url(value):
    value = str(value or '').strip()
    if not value: return ''
    try:
        parsed = urlsplit(value)
        parsed.port
    except ValueError:
        raise ValueError('Gebruik een geldige HTTPS-link voor de afbeelding.') from None
    if len(value)>2048 or any(c in value for c in ('\r','\n','\\')) or parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Gebruik een geldige HTTPS-link voor de afbeelding.')
    return value


def image_type(data):
    if len(data)>MAX_IMAGE: raise ValueError('Afbeelding is te groot (maximaal 2 MB).')
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return 'image/png'
    if data.startswith(b'\xff\xd8\xff'): return 'image/jpeg'
    if data.startswith(b'RIFF') and data[8:12]==b'WEBP': return 'image/webp'
    raise ValueError('Gebruik JPG, PNG of WebP voor de afbeelding.')


def settings_for(settings):
    saved=settings.get('narrowcast', {})
    return dict(enabled=bool(saved.get('enabled',False)), interval=saved.get('interval',600), duration=saved.get('duration',60),
                live=bool(saved.get('live',True)), offline=bool(saved.get('offline',False)), anchor=saved.get('anchor',0),
                messages=saved.get('messages',[]), test=saved.get('test'))


def message_window(form, previous, default_zone):
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    name=form.get('message_timezone', previous.get('timezone',default_zone))
    result={'timezone':name}
    try:
        zone=ZoneInfo(name)
        for key in ('visible_from','visible_until'):
            value=form.get(key,previous.get(key,'')).strip()
            result[key]=value
            result[key+'_ms']=None
            if value:
                date=datetime.strptime(value,'%Y-%m-%dT%H:%M')
                aware=date.replace(tzinfo=zone)
                if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)!=date or aware.utcoffset()!=date.replace(tzinfo=zone,fold=1).utcoffset():
                    raise ValueError()
                result[key+'_ms']=int(aware.timestamp()*1000)
    except (ValueError,TypeError,ZoneInfoNotFoundError):
        raise ValueError('Kies een geldige datum en tijd in de gekozen tijdzone.') from None
    if result['visible_from_ms'] is not None and result['visible_until_ms'] is not None and result['visible_until_ms']<=result['visible_from_ms']:
        raise ValueError('De einddatum moet na de begindatum liggen.')
    return result


def public_message(message):
    return dict(id=message['id'],title=message['title'],html=str(offline_html(message['body'])),image=message.get('image',''),
                background=message['background'],text=message['text'],accent=message['accent'])


def monitor_announcement(settings, now):
    config=settings_for(settings)
    preview=config.get('test')
    if preview and preview['start'] <= now < preview['end']:
        message=next((m for m in config['messages'] if m['id']==preview['id']),None)
        if message:return dict(start=preview['start'],end=preview['end'],message=public_message(message),live=True,offline=True,test=True)
    messages=[m for m in config['messages'] if m.get('enabled',True)]
    if not config['enabled'] or not messages: return None
    interval=config['interval']*1000;duration=config['duration']*1000;anchor=config['anchor']
    cycle=max(1,int((now-anchor)//interval))
    # Pick a stable message at the window's start, not again during a running slot.
    # Jump directly to future eligibility when all messages are outside their dates.
    for _ in range(len(messages)+2):
        start=anchor+cycle*interval
        eligible=[m for m in messages if (m.get('visible_from_ms') is None or m['visible_from_ms']<=start)
                  and (m.get('visible_until_ms') is None or start<m['visible_until_ms'])]
        if eligible:
            message=eligible[(cycle-1)%len(eligible)]
            end=min(start+duration,message['visible_until_ms']) if message.get('visible_until_ms') is not None else start+duration
            if now<end:
                return dict(start=start,end=end,message=public_message(message),live=config['live'],offline=config['offline'],test=False)
            cycle+=1
        else:
            future=[m['visible_from_ms'] for m in messages if m.get('visible_from_ms') is not None and m['visible_from_ms']>start]
            if not future:return None
            cycle=max(cycle+1,(min(future)-anchor+interval-1)//interval)
    return None
