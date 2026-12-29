"""Visitor music, event monitor and compatibility UI routes. Event store owns their transaction."""
import math
import uuid
from urllib.parse import urlsplit

from i18n import translate
from flask import abort, g, jsonify, redirect, render_template, request, session
from protocol.ips_remote import Conflict, VIDEO


from event_monitor import install_event_monitor
from catalogue_service import catalogue
from media import track_artist, track_artwork
from playback import sync_fallback

def install_visitors(app, bridge, allowed, page, admin_required):
    def offline_message():
        default = 'Jukebox offline op dit moment'
        saved = bridge.ns['settings'].get('offline_text')
        if saved and saved != default:
            return saved
        return translate(default, app.jinja_env.globals['ips_language'])

    def music(slug):
        is_admin = allowed(event=g.event)
        return render_template('music.html', site_admin=allowed(site=g.event['site_id']), event_name=g.event['name'], event=g.event, admin=is_admin, settings=bridge.ns['settings'],
                               csrf=session['csrf'], offline=bridge.ns['visitor_offline'], offline_message=offline_message(), results=[], message=session.pop('jukebox_error',None))
    app.add_url_rule('/<slug>/music', 'music', music)
    app.add_url_rule('/<slug>/ips-pair', 'pair_landing', lambda slug: page('Player koppelen', message='Scan deze URL met de IPS-app. De eenmalige code staat in de URL-fragment.'))

    state = install_event_monitor(app, bridge, allowed, offline_message)

    @app.get('/<slug>/search')
    def search(slug):
        if bridge.ns['visitor_offline'] and not allowed(event=g.event):
            abort(409, 'Bezoekerspagina is offline.')
        query_text = request.args.get('q', request.args.get('query','')).strip()[:120]
        try:
            found = catalogue().search(query_text, filter='songs', limit=15) if query_text else []
            results = []
            for track in found:
                video = track.get('videoId') or ''
                if not VIDEO.fullmatch(video):
                    continue
                artist = track_artist(track)
                title = (str(track.get('title', 'Onbekend'))+' — '+artist).strip(' —')[:240]
                duration = track.get('duration_seconds')
                if not isinstance(duration, int) or duration <= 0:
                    parts = str(track.get('duration') or '').split(':')
                    duration = (sum(int(part) * 60**i for i, part in enumerate(reversed(parts)))
                                if 2 <= len(parts) <= 3 and all(p.isascii() and p.isdigit() and len(p) <= 3 for p in parts)
                                else None)
                bridge.ns['catalogue'][video] = dict(title=title, display_title=str(track.get('title','Onbekend'))[:240], artist=artist, at=bridge.clock(), duration=duration,
                                                     artwork=track_artwork(track))
                blocked = bridge.blocked_until(video)
                results.append(dict(id=video, title=str(track.get('title','Onbekend'))[:240], artist=artist, duration=track.get('duration',''), blockedUntil=blocked*1000,
                                    blocked_until=blocked*1000, cooldown=max(0, math.ceil((blocked-bridge.clock())/60))))
            if not bridge.store:
                bridge.ns['catalogue'] = {k:v for k,v in bridge.ns['catalogue'].items() if v['at'] > bridge.clock()-86400}
            if 'query' in request.args:
                return render_template('music.html',event_name=g.event['name'],event=g.event,admin=allowed(event=g.event),settings=bridge.ns['settings'],csrf=session['csrf'],offline=bridge.ns['visitor_offline'],offline_message=offline_message(),results=results,query=query_text)
            return jsonify(results=results)
        except Exception:
            app.logger.exception('Catalogus zoeken mislukt')
            return jsonify(error=translate('Zoeken is tijdelijk niet beschikbaar.', app.jinja_env.globals["ips_language"])), 502

    def visitor_mutation():
        if bridge.ns['visitor_offline']:
            abort(409, 'Bezoekerspagina is offline.')

    def cast_vote(video, direction):
        item = next((x for x in bridge.ns['queue'] if x['id'] == video), None)
        if not item or bridge.locked(item):
            abort(409, 'Verzoek ontbreekt of staat al vast.')
        visitor, now = session['visitor'], bridge.clock()
        records = bridge.ns['votes']
        if bridge.store.voted(visitor,item['key']) if bridge.store else any(x['visitor'] == visitor and x['track'] == item['key'] for x in records):
            abort(409, 'Je hebt al gestemd op dit verzoek.')
        if direction < 0:
            if any(x['owner'] == visitor for x in bridge.ns['queue']):
                abort(409, 'Met een eigen open verzoek kun je niet downvoten.')
            rule = bridge.ns['settings']
            used = bridge.store.vote_count(visitor,now-rule['downvote_window_minutes']*60) if bridge.store else sum(x['visitor'] == visitor and x['direction'] == -1 and x['at'] > now-rule['downvote_window_minutes']*60 for x in records)
            if used >= rule['downvote_limit']:
                abort(409, translate("Maximaal {limit} downvotes per {minutes} minuten.", app.jinja_env.globals["ips_language"]).format(limit=rule["downvote_limit"], minutes=rule["downvote_window_minutes"]))
        records.append(dict(visitor=visitor, track=item['key'], direction=direction, at=now, active=True))
        item['votes'] += direction
        if item['votes'] <= 0:
            item.setdefault('suppressed_at', now)
        else:
            item.pop('suppressed_at', None)

    @app.post('/<slug>/add')
    def add(slug):
        visitor_mutation()
        video = request.form.get('video', request.form.get('video_id', ''))
        if any(x['id'] == video for x in bridge.ns['queue']):
            cast_vote(video, 1)
        else:
            now, visitor, rule = bridge.clock(), session['visitor'], bridge.ns['settings']
            used=bridge.store.request_count(visitor,now-rule['request_window_minutes']*60) if bridge.store else sum(x['visitor'] == visitor and x['at'] > now-rule['request_window_minutes']*60 for x in bridge.ns['requests'])
            if used >= rule['request_limit']:
                abort(409, translate("Maximaal {limit} aanvragen per {minutes} minuten.", app.jinja_env.globals["ips_language"]).format(limit=rule["request_limit"], minutes=rule["request_window_minutes"]))
            record = bridge.ns['catalogue'].get(video)
            if not record or bridge.blocked_until(video) > now:
                abort(409, 'Zoek dit nummer eerst of wacht tot de herhaalblokkade voorbij is.')
            if bridge.store:
                bridge.store.reverse_downvotes(visitor,bridge.ns['queue'])
            else:
                for item in bridge.ns['queue']:
                    for vote in bridge.ns['votes']:
                        if vote['visitor'] == visitor and vote['track'] == item['key'] and vote['direction'] == -1 and vote['active']:
                            # A frozen successor is not re-ranked, but its score can reflect the reversal.
                            item['votes'] += 1
                            vote['active'] = False
                            if item['votes'] > 0:
                                item.pop('suppressed_at', None)
            key = str(uuid.uuid4())
            bridge.ns['queue'].append(dict(id=video, key=key, title=record['title'], votes=1, owner=visitor, timestamp=now,
                                           duration=record.get('duration'), artwork=record.get('artwork'), artist=record.get('artist', ''), display_title=record.get('display_title', record['title'])))
            bridge.ns['votes'].append(dict(visitor=visitor, track=key, direction=1, at=now, active=True))
            bridge.ns['requests'].append(dict(visitor=visitor, at=now))
        if request.form.get('_return') == 'page':
            return redirect('/'+slug+'/')
        return jsonify(ok=True)

    # V0.5 UI routes. They share the same event transaction and authorization;
    # only the URL/payload shape is adapted, not the business rules.
    from werkzeug.datastructures import MultiDict

    def adapt(view, mapping):
        def handler(slug, **kwargs):
            data=request.get_json(silent=True) or {}
            request.form=MultiDict({key:str(value) for key,value in mapping(data,kwargs).items()})
            return view(slug)
        return handler

    def old_vote(slug, video, direction):
        visitor_mutation()
        cast_vote(video,direction)
        return redirect('/'+slug+'/')

    def old_playlists(slug):
        admin_required()
        from urllib.parse import urlencode
        summaries = [dict(code=p['id'],name=p['name'],track_count=p['track_count'],duration=p['duration'] or 0,
                          url='https://music.youtube.com/playlist?'+urlencode({'list':p['id']}))
                     for p in bridge.store.playlist_summaries()] if bridge.store else [
            dict(code=p['id'],name=p['name'],track_count=len(p['tracks']),duration=sum(t.get('duration',0) for t in p['tracks']),
                 url='https://music.youtube.com/playlist?'+urlencode({'list':p['id']})) for p in bridge.ns['playlists']]

        return jsonify(playlists=summaries,
                       total_songs=len(bridge.ns['fallback_tracks']),total_duration=bridge.store.fallback_summary()[1] if bridge.store else sum(t.get('duration',0) for t in bridge.ns['fallback_tracks']))

    # Registration is deferred until all target view functions are defined.
    def register_legacy_ui():
        app.add_url_rule('/<slug>/api/modern','legacy_state',state)
        app.add_url_rule('/<slug>/upvote/<video>','legacy_upvote',lambda slug,video:old_vote(slug,video,1),methods=['POST'])
        app.add_url_rule('/<slug>/downvote/<video>','legacy_downvote',lambda slug,video:old_vote(slug,video,-1),methods=['POST'])
        app.add_url_rule('/<slug>/admin/get-playlists','legacy_playlists',old_playlists)
        routes = [
            ('toggle-offline',control,lambda d,k:dict(action='offline')),
            ('toggle-status',control,lambda d,k:dict(action='liveshow')),
            ('add-playlist',fallback,lambda d,k:dict(action='add',playlist=d.get('code',''))),
            ('remove-playlist',fallback,lambda d,k:dict(action='remove',playlist=d.get('code',''))),
            ('shuffle-playlists',fallback,lambda d,k:dict(action='shuffle')),
            ('refresh-playlist-artwork',fallback,lambda d,k:dict(action='refresh-artwork',playlist=d.get('code',''))),
            ('adjust-votes/<video>',adjust,lambda d,k:dict(video=k['video'],delta=d.get('delta'),operation=d.get('operationId',''))),
            ('remove-queue-item/<video>',remove,lambda d,k:dict(video=k['video'])),
        ]
        for index,(path,view,mapping) in enumerate(routes):
            app.add_url_rule('/<slug>/admin/'+path,'legacy_mutation_'+str(index),adapt(view,mapping),methods=['POST'])

    @app.post('/<slug>/vote')
    def vote(slug):
        visitor_mutation()
        if request.form.get('direction') not in ('1', '-1'):
            abort(400)
        cast_vote(request.form.get('video'), int(request.form['direction']))
        return jsonify(ok=True)

    @app.post('/<slug>/adjust')
    def adjust(slug):
        admin_required()
        operation = request.form.get('operation', '')
        video, delta = request.form.get('video'), request.form.get('delta')
        if delta not in ('100', '-100') or not operation or len(operation) > 96:
            abort(400)
        old = bridge.ns['adjustments'].get(operation)
        if old:
            if old != [video, delta]:
                abort(409)
            return jsonify(ok=True, duplicate=True)
        item = next((x for x in bridge.ns['queue'] if x['id'] == video), None)
        if not item:
            abort(404)
        reservation = bridge.get('reservation') or {}
        if reservation.get('id') == video and not reservation.get('confirmed'):
            abort(409, 'Nummer is al naar de player gestuurd.')
        bridge.put('next_pick', None)
        item['votes'] += int(delta)
        if item['votes'] <= 0:
            item['suppressed_at'] = bridge.clock()
        else:
            item.pop('suppressed_at', None)
        bridge.ns['adjustments'][operation] = [video, delta]
        return jsonify(ok=True)

    @app.post('/<slug>/remove')
    def remove(slug):
        admin_required()
        video = request.form.get('video')
        reservation = bridge.get('reservation') or {}
        if reservation.get('id') == video and not reservation.get('confirmed'):
            abort(409, 'Nummer is al naar de player gestuurd.')
        bridge.ns['queue'] = [x for x in bridge.ns['queue'] if x['id'] != video]
        if (bridge.get('next_pick') or {}).get('id') == video:
            bridge.put('next_pick', None)
        return jsonify(ok=True)

    @app.post('/<slug>/control')
    def control(slug):
        admin_required()
        action = request.form.get('action')
        if action == 'offline':
            bridge.ns['visitor_offline'] = not bridge.ns['visitor_offline']
        elif action == 'liveshow':
            bridge.ns['IS_ONLINE'] = not bridge.ns['IS_ONLINE']
            bridge.db.execute("UPDATE commands SET result='expired' WHERE result IS NULL")
            bridge.put('next_pick', None)
            if not bridge.ns['IS_ONLINE']:
                bridge.put('auto', False)
                if bridge.get('player'):
                    bridge.issue('pause')
                bridge.put('offline_paused', True)
            elif bridge.get('player'):
                observed = bridge.get('status') or {}
                reservation = bridge.get('reservation') or {}
                if reservation.get('confirmed') and observed.get('playbackState') != 'ended':
                    bridge.issue('resume')
                    bridge.put('auto', True)
                else:
                    bridge.put('reservation', None)
                    try:
                        bridge.reserve()
                        bridge.put('auto', True)
                    except Conflict as exc:
                        bridge.put('error', str(exc))
        else:
            abort(400)
        return jsonify(ok=True)

    @app.post('/<slug>/fallback')
    def fallback(slug):
        admin_required()
        action = request.form.get('action')
        if action == 'shuffle':
            sync_fallback(bridge,shuffle=True)
            return jsonify(ok=True)
        code = request.form.get('playlist', '').strip()[:200]
        if action == 'refresh-artwork':
            playlist = next((p for p in bridge.ns['playlists'] if p['id'] == code), None)
            if playlist is None:
                abort(404, 'Afspeellijst niet gevonden.')
            try:
                fetched = catalogue().get_playlist(code, limit=500)
            except Exception:
                app.logger.exception('Ophalen van hoesgegevens mislukt')
                return jsonify(error=translate('Hoesgegevens ophalen lukt nu niet.', app.jinja_env.globals["ips_language"])), 502
            artwork = {track.get('videoId'): track_artwork(track) for track in fetched.get('tracks', [])}
            artists = {track.get('videoId'): track_artist(track) for track in fetched.get('tracks', [])}
            for track in playlist['tracks']:
                if artists.get(track['id']):
                    track['artist'] = artists[track['id']]
                if artwork.get(track['id']):
                    track['artwork'] = artwork[track['id']]
            sync_fallback(bridge)
            return jsonify(updated=sum(bool(artwork.get(track['id'])) for track in playlist['tracks']))
        if action == 'remove':
            bridge.ns['playlists'] = [x for x in bridge.ns['playlists'] if x['id'] != code]
        else:
            try:
                # Accept either the catalogue playlist ID or its public URL.
                from urllib.parse import urlsplit, parse_qs
                if code.startswith(('https://', 'http://')):
                    parameters = parse_qs(urlsplit(code).query)
                    code = parameters.get('list', [''])[0]
                    if not code and parameters.get('v'):
                        abort(400, 'Dit is een link naar één nummer, niet naar een playlist. Open de playlist zelf en kopieer de playlistlink met list= in het adres.')
                if not code or any(not (c.isalnum() or c in '_-') for c in code):
                    abort(400, 'Ongeldige playlist-ID.')
                playlist = catalogue().get_playlist(code, limit=500)
                tracks = []
                for x in playlist.get('tracks', []):
                    duration = x.get('duration_seconds')
                    if duration is None:
                        duration = 0
                        for part in str(x.get('duration', '0')).split(':'):
                            duration = duration*60+int(part)
                    if VIDEO.fullmatch(x.get('videoId') or '') and 0 < duration <= bridge.ns['settings']['fallback_max_minutes']*60:
                        tracks.append(dict(id=x['videoId'], title=str(x.get('title', x['videoId']))[:240],
                                           duration=duration, artwork=track_artwork(x), artist=track_artist(x)))
                bridge.ns['playlists'] = [x for x in bridge.ns['playlists'] if x['id'] != code] + [dict(id=code, name=playlist.get('title', code), tracks=tracks)]
            except (ValueError, TypeError):
                return jsonify(error=translate('Playlist bevat ongeldige metadata.', app.jinja_env.globals["ips_language"])), 502
        sync_fallback(bridge,shuffle=True)
        if (bridge.get('next_pick') or {}).get('origin') == 'fallback' and not any(t['id']==bridge.get('next_pick')['id'] for t in bridge.ns['fallback_tracks']):
            bridge.put('next_pick', None)
        return jsonify(ok=True)

    register_legacy_ui()
