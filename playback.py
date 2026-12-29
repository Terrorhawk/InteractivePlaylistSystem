"""Queue, durable fallback order and runtime bridge adapter. No HTTP or durable database ownership."""
import random
from protocol.ips_remote import Bridge

class EventBridge(Bridge):
    def __init__(self,*args,store=None,**kwargs):
        self.store=store
        super().__init__(*args,**kwargs)
        if store:
            from runtime_storage import CommandMirror
            self.db=CommandMirror(self.db,store)
            store.bridge=self

    def get(self,key,default=None):
        if self.store and key not in self.store.meta_loaded:
            value=self.store.meta(key)
            if value is not None or (key,) in self.store.before['event_meta']:
                super().put(key,value)
        return super().get(key,default)

    def put(self,key,value):
        if self.store and key not in self.store.meta_loaded:self.get(key)
        return super().put(key,value)

    def artwork_for(self, video):
        if self.store:return self.store.track_for(video).get('artwork')
        tracks = [self.ns.get('current_track') or {}, *self.ns['queue'], *self.ns['fallback_tracks']]
        return next((track['artwork'] for track in tracks if track.get('id') == video and track.get('artwork')),
                    self.ns['catalogue'].get(video, {}).get('artwork'))

    def confirm(self, status):
        reservation=self.get('reservation') or {}
        if reservation.get('origin')=='fallback' and not reservation.get('confirmed'):
            if self.store:
                index=self.store.fallback_position(reservation['id'])
                if index is not None:self.put('reservation',{**reservation,'index':index})
            else:
                for index,track in enumerate(self.ns['fallback_tracks']):
                    if track['id']==reservation['id']:
                        self.put('reservation',{**reservation,'index':index});break
        artwork = None
        if reservation and not reservation.get('confirmed') and status.get('videoId') == reservation['id']:
            artwork = self.artwork_for(reservation['id'])
        metadata = self.store.track_for(reservation.get('id')) if self.store else next((track for track in [*self.ns['queue'], *self.ns['fallback_tracks'], self.ns['catalogue'].get(reservation.get('id'), {})]
                         if track.get('id', reservation.get('id')) == reservation.get('id') and track.get('artist')), {})
        result = super().confirm(status)
        if status.get('playbackState') == 'playing' and (self.ns.get('current_track') or {}).get('id') == reservation.get('id'):
            for field in ('artist', 'display_title'):
                if metadata.get(field):
                    self.ns['current_track'][field] = metadata[field]
        if artwork and status.get('playbackState') == 'playing':
            self.ns['current_track']['artwork'] = artwork
        return result

    def ranked(self):
        now = self.clock()
        return sorted((x for x in self.ns['queue'] if x['votes'] > 0 and now-x['timestamp'] >= self.ns['settings']['selection_delay_seconds']),
                      key=lambda x: (-(x['votes']+int((now-x['timestamp'])/(60*self.ns['settings']['priority_interval_minutes']))), x['timestamp'], x['id']))

    def locked(self, item):
        reservation = self.get('reservation') or {}
        preview = self.get('next_pick') or {}
        return (reservation.get('id') == item['id'] and not reservation.get('confirmed')) or preview.get('id') == item['id']

    def cleanup(self):
        if self.store:return
        now = self.clock()
        self.ns['queue'] = [x for x in self.ns['queue'] if self.locked(x) or x['votes'] > 0 or now-x.get('suppressed_at', x['timestamp']) < 60*self.ns['settings']['nonpositive_expiry_minutes']]
        # Quota records are bounded by the largest configurable window (one day).
        self.ns['requests'] = [x for x in self.ns['requests'] if x['at'] > now-86400]
        self.ns['votes'] = [x for x in self.ns['votes'] if x['at'] > now-86400 or any(q['key'] == x['track'] for q in self.ns['queue'])]
        self.ns['stats_data']['plays'] = [x for x in self.ns['stats_data']['plays'] if x['time'] > now-604800]

    def pick(self):
        frozen = self.get('next_pick')
        if frozen and (frozen['origin'] == 'fallback' or any(x['id'] == frozen['id'] and x['timestamp'] == frozen.get('timestamp') for x in self.ns['queue'])):
            if frozen['origin']=='fallback':
                if self.store:
                    index=self.store.fallback_position(frozen['id'])
                    if index is not None:frozen={**frozen,'index':index}
                else:
                    for index,track in enumerate(self.ns['fallback_tracks']):
                        if track['id']==frozen['id']:
                            frozen={**frozen,'index':index};break
            return frozen
        ranked = self.ranked()
        if ranked:
            x = ranked[0]
            return dict(id=x['id'], title=x['title'], timestamp=x['timestamp'], origin='request')
        tracks = self.ns['fallback_tracks']
        if tracks:
            index = self.ns['fallback_index'] % len(tracks)
            return dict(id=tracks[index]['id'], title=tracks[index]['title'], index=index, origin='fallback')

    def status(self, payload):
        status = self.validate_status(payload)
        before = self.get('reservation') or {}
        if (status['playbackState'] == 'playing' and status['videoId'] == before.get('id') and before.get('confirmed')
                and (status.get('duration') or 0) > 0 and 0 <= status['duration']-(status.get('position') or 0) <= self.ns['settings']['freeze_seconds'] and not self.get('next_pick')):
            choice = self.pick()
            if choice:
                self.put('next_pick', choice)
        result = super().status(payload)
        # Presentation history only: never confirms or reserves a track on its own.
        if status['playbackState'] == 'playing' and (self.ns.get('current_track') or {}).get('id') == status['videoId']:
            self.put('monitor_playing', status)
            self.put('monitor_transition', None)
        elif status['playbackState'] != 'playing':
            recent = self.get('monitor_playing') or {}
            gap = self.get('monitor_transition') or {}
            if recent.get('videoId') and (gap.get('videoId') != recent['videoId'] or gap.get('playingAt') != recent.get('receivedAt')):
                self.put('monitor_transition', dict(videoId=recent['videoId'], playingAt=recent.get('receivedAt'), startedAt=status['receivedAt']))

        after = self.get('reservation') or {}
        if after.get('confirmed') and (after.get('command') != before.get('command') or not before.get('confirmed')):
            self.put('next_pick', None)
        return result

    def blocked_until(self, video):
        if self.store:
            played=self.store.cooldown(video)
            return played+self.ns['settings']['repeat_cooldown_minutes']*60 if played is not None else 0
        played = [p['time'] for p in self.ns['stats_data']['plays'] if p['id'] == video]
        return max(played, default=0) + self.ns['settings']['repeat_cooldown_minutes']*60 if played else 0


def sync_fallback(b, shuffle=False):
    """Reconcile metadata without recreating the durable order on every poll."""
    ns=b.ns
    catalogue={t['id']:t for p in ns['playlists'] for t in p['tracks'] if 0<t.get('duration',0)<=ns['settings']['fallback_max_minutes']*60}
    catalogue=dict(list(catalogue.items())[:500])
    old=ns['fallback_tracks']
    next_id=old[ns['fallback_index']%len(old)]['id'] if old else None
    order=list(dict.fromkeys(t['id'] for t in old if t['id'] in catalogue))
    additions=[video for video in catalogue if video not in order]
    random.shuffle(additions)
    order+=additions
    if shuffle or not ns.get('fallback_order_version'):
        random.shuffle(order)
        # An issued or frozen successor retains priority across a shuffle.
        reservation=b.get('reservation') or {}
        preview=b.get('next_pick') or {}
        pinned=reservation if reservation.get('origin')=='fallback' and not reservation.get('confirmed') else preview
        pinned_id=pinned.get('id') if pinned.get('origin')=='fallback' else None
        if pinned_id in order:
            order.remove(pinned_id);order.insert(0,pinned_id)
        elif len(order)>1 and order[0]==(ns.get('current_track') or {}).get('id'):
            order[0],order[1]=order[1],order[0]
        ns['fallback_index']=0
    else:
        ns['fallback_index']=order.index(next_id) if next_id in order else 0
    ns['fallback_tracks']=[catalogue[video] for video in order]
    ns['fallback_order_version']=1
