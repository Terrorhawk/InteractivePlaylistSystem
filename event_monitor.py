"""Event monitor presentation. The event store owns its transaction."""

from narrowcasting import monitor_announcement
from offline_format import offline_html
from layout import event_layout, new_year_schedule, monitor_background, monitor_settings
from flask import abort, g, jsonify, render_template, request, session


from media import track_artist, monitor_artwork
from i18n import translate


from catalogue_service import catalogue


def track_preview(track):
    preview = dict(title=track['title'], duration=track.get('duration'))
    if track.get('artist'):
        preview['artist'] = track['artist']
    if track.get('display_title') and track['display_title'] != track['title']:
        preview['displayTitle'] = track['display_title']
    return preview

def install_event_monitor(app, bridge, allowed, offline_message):
    @app.get('/<slug>/monitor')
    def monitor_page(slug):
        return render_template('monitor.html', event_name=g.event['name'], slug=slug)

    @app.get('/<slug>/monitor/qr.svg')
    def visitor_qr(slug):
        import io
        import qrcode
        from qrcode.image.svg import SvgPathFillImage
        colors, enabled = event_layout(bridge.ns['settings'])
        if not enabled:
            abort(404)
        scheme = 'https' if app.config['SESSION_COOKIE_SECURE'] else request.scheme
        if request.args.get('scheme') in ('http', 'https'):
            scheme = request.args['scheme']
        image = qrcode.make(scheme+'://'+request.host+'/'+g.event['slug']+'/',
                            image_factory=SvgPathFillImage, border=4)
        output = io.BytesIO()
        image.save(output)
        svg = output.getvalue().decode('utf-8')
        svg = svg.replace('fill="white"', 'fill="'+colors['qr_background']+'"')
        svg = svg.replace('fill="#000000"', 'fill="'+colors['qr_foreground']+'"')
        from flask import Response
        return Response(svg, mimetype='image/svg+xml')

    @app.get('/<slug>/monitor/state', defaults={'monitor': True})
    @app.get('/<slug>/state')
    def state(slug, monitor=False):
        admin = not monitor and allowed(event=g.event)
        profile = monitor_settings(bridge.ns['settings']) if monitor else None
        display = dict(liveText=profile['live_text'] or translate('Liveshow actief', app.jinja_env.globals['ips_language']),
                       waveformTiming=dict(driftSeconds=profile['drift_seconds'], colorSeconds=profile['color_seconds'])) if monitor else {}
        if monitor: display['announcement'] = monitor_announcement(bridge.ns['settings'], bridge.now())
        if bridge.ns['visitor_offline'] and not admin:
            return jsonify(offline=True,offlineText=offline_message(),offlineHtml=str(offline_html(offline_message())), **display, **({'newYear': new_year_schedule(bridge.ns['settings']), 'serverTime': bridge.now()} if monitor else {}))
        snapshot = bridge.snapshot()
        player = dict(snapshot['status'] or {})
        if not admin:
            for key in ('deviceName', 'deviceType', 'appVersion', 'adapterVersion'):
                player.pop(key, None)
        visitor = None if monitor else session['visitor']
        ordered_queue = bridge.store.display_queue(monitor, visitor) if bridge.store else sorted(bridge.ns['queue'], key=lambda item: (-item['votes'], item['timestamp']))
        tracks = bridge.ns['fallback_tracks']
        offset = bridge.ns['fallback_index']
        limit = bridge.ns['settings']['fallback_preview_count']
        if bridge.store:
            upcoming = bridge.store.fallback_preview(limit)
        else:
            upcoming = [tracks[(offset+i) % len(tracks)] for i in range(min(len(tracks), limit))] if tracks else []
        preview = [track_preview(track) | ({} if monitor else {'id': track['id']}) for track in upcoming]
        if monitor:
            current = bridge.ns['current_track'] or {}
            known = snapshot['connected'] and bool(current) and current.get('id') == player.get('videoId')
            playing = known and snapshot['online'] and player.get('playbackState') == 'playing'
            recent = bridge.get('monitor_playing') or {}
            reservation = snapshot['reservation'] or {}
            context = bridge.get('crossfade_context') or {}
            previous = context.get('previous') or {}
            crossfade = player.get('crossfadeActive') or (
                context.get('command') and context.get('command') == reservation.get('command')
                and not reservation.get('confirmed') and previous.get('confirmed')
                and previous.get('id') == current.get('id'))
            gap = bridge.get('monitor_transition') or {}
            gap_started = gap.get('startedAt', recent.get('receivedAt', 0)) if gap.get('videoId') == recent.get('videoId') and gap.get('playingAt') == recent.get('receivedAt') else recent.get('receivedAt', 0)
            transition_until = gap_started + 8000
            transition_pending = bool(not playing and snapshot['online'] and snapshot['connected']
                                 and snapshot['auto'] and not snapshot['error'] and crossfade
                                 and current.get('id') and recent.get('videoId') == current['id']
                                 and (snapshot['pending'] or {}).get('action') not in ('pause', 'stop'))
            transitioning = transition_pending and bridge.now() < transition_until
            display_player = recent if transitioning else player
            displaying = playing or transitioning
            position = display_player.get('position') or 0
            if bridge.store:
                metadata = bridge.store.track_for(current['id']) if displaying else {}
                artwork = metadata.get('artwork')
            else:
                artwork = bridge.artwork_for(current['id']) if displaying else None
                metadata = next((track for track in [current, *bridge.ns['queue'], *bridge.ns['fallback_tracks'], bridge.ns['catalogue'].get(current.get('id'), {})]
                                 if track.get('id', current.get('id')) == current.get('id') and track.get('artist')), current)
            if playing and not metadata.get('artist'):
                record = bridge.ns['catalogue'].setdefault(current['id'], dict(title=current.get('title', current['id']), at=bridge.clock()))
                if bridge.clock()-record.get('monitor_metadata_checked', -3601) > 300:
                    record['monitor_metadata_checked'] = bridge.clock()
                    try:
                        music = catalogue()
                        try:
                            details = music.get_song(current['id']).get('videoDetails', {})
                        except Exception:
                            details = {}
                        artist = str(details.get('author') or '')[:240]
                        title = str(details.get('title') or current['title'])[:240]
                        if not artist:
                            watch = music.get_watch_playlist(videoId=current['id'], limit=1)
                            track = next((track for track in watch.get('tracks', []) if track.get('videoId') == current['id']), {})
                            artist = track_artist(track)
                            title = str(track.get('title') or title)[:240]
                        record.update(artist=artist, display_title=title)
                    except Exception:
                        pass
                if record.get('artist'):
                    metadata = record
                    for track in [current] if bridge.store else [current, *bridge.ns['fallback_tracks'], *[track for playlist in bridge.ns['playlists'] for track in playlist['tracks']]]:
                        if track.get('id') == current['id']:
                            track['artist'] = record['artist']
                            track['display_title'] = record.get('display_title', track['title'])
            colors, show_qr = event_layout(bridge.ns['settings'])
            server_stamp = bridge.now()
            if displaying:
                position += max(0, (server_stamp-display_player['receivedAt'])/1000)
            return jsonify(**display, newYear=new_year_schedule(bridge.ns['settings']), serverTime=server_stamp, layout=colors, monitorQr=show_qr, monitorAnimation=monitor_background(bridge.ns['settings']) != 'static', monitorBackground=monitor_background(bridge.ns['settings']), online=snapshot['online'], connected=snapshot['connected'],
                           title=metadata.get('display_title', current.get('title')) if displaying else None, artist=metadata.get('artist', '') if displaying else '',
                           playbackState=player.get('playbackState', 'unknown') if snapshot['connected'] else 'unknown',
                           artwork=monitor_artwork(artwork) if displaying else None, artworkFallback=artwork if displaying else None,
                           position=position if displaying else 0,
                           duration=display_player.get('duration') if displaying else None, playing=playing,
                           transitionPending=transition_pending, transitioning=transitioning, transitionUntil=transition_until if transitioning else None,
                           queue=[dict(track_preview(item), votes=item['votes']) for item in ordered_queue],
                           fallback=preview)
        voted_keys = set() if bridge.store else {v['track'] for v in bridge.ns['votes'] if v['visitor'] == visitor}
        queue = []
        for item in ordered_queue:
            queue.append(dict(track_preview(item), id=item['id'], votes=item['votes'], mine=item['owner'] == visitor, locked=bridge.locked(item), voted=bool(item['voted']) if bridge.store else item['key'] in voted_keys,
                expiresAt=(item.get('suppressed_at', item['timestamp'])+60*bridge.ns['settings']['nonpositive_expiry_minutes'])*1000 if item['votes'] <= 0 and not bridge.locked(item) else None))
        return jsonify(canDownvote=not any(x['owner']==session['visitor'] for x in ordered_queue), offline=bridge.ns['visitor_offline'], online=bridge.ns['IS_ONLINE'], queue=queue, player=player,
                       connected=snapshot['connected'], current=bridge.ns['current_track'], next=bridge.get('next_pick'),
                       fallback=preview,
                       fallbackActive=not bridge.store.has_eligible_queue() if bridge.store else not bool(bridge.ranked()), automatic=snapshot['auto'], error=snapshot['error'] if admin else None,
                       fallbackCount=len(tracks), fallbackDuration=bridge.store.fallback_summary()[1] if bridge.store else sum(x.get('duration',0) for x in tracks))

    return state
