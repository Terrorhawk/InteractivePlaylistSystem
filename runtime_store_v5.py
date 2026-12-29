"""Demand-loaded runtime repository; JSON is limited to optional unknown extensions."""
from collections.abc import MutableMapping, MutableSequence, Sequence
from collections import Counter
import copy
import hashlib
import json
import re
from runtime_records import TABLES, SPECS, TRACK, dump, pack_track, unpack_track
from runtime_storage_v4 import defaults

GROUPS={'queue':('event_queue','queue'),'fallback_tracks':('event_fallback','track'),
 'catalogue':('event_catalogue','catalogue'),'playlists':('event_playlists','playlists'),
 'votes':('event_votes','votes'),'requests':('event_requests','requests'),
 'history':('event_history','history'),'adjustments':('event_adjustments',None)}
STATE_KEYS={'fallback_index','fallback_order_version','IS_ONLINE','visitor_offline','maintenance_at'}


class DeferredList(MutableSequence):
    def __init__(self,store,group):self.store,self.group,self.data,self.additions=store,group,None,[]
    def all(self):
        if self.data is None:self.data=self.store.read_group(self.group)+self.additions;self.additions=[]
        return self.data
    def __len__(self):return len(self.all())
    def __getitem__(self,key):return self.all()[key]
    def __setitem__(self,key,value):self.all()[key]=value
    def __delitem__(self,key):del self.all()[key]
    def insert(self,key,value):self.all().insert(key,value)
    def append(self,value):
        if self.data is None:self.additions.append(value)
        else:self.data.append(value)
    def __iter__(self):return iter(self.all())


class DeferredMap(MutableMapping):
    def __init__(self,store,group):self.store,self.group,self.data,self.complete=store,group,{},False
    def __getitem__(self,key):
        if key not in self.data and not self.complete:self.data[key]=self.store.read_item(self.group,key)
        if self.data.get(key) is None:raise KeyError(key)
        return self.data[key]
    def __setitem__(self,key,value):self.get(key);self.data[key]=value
    def __delitem__(self,key):self[key];self.data[key]=None
    def __iter__(self):
        if not self.complete:
            for key,value in self.store.read_mapping(self.group).items():self.data.setdefault(key,value)
            self.complete=True
        return iter([k for k,v in self.data.items() if v is not None])
    def __len__(self):return sum(1 for _ in self)


class FallbackView(Sequence):
    def __init__(self,store):self.store,self.data,self.cache=store,None,{}
    def __len__(self):return len(self.data) if self.data is not None else self.store.fallback_summary()[0]
    def __getitem__(self,key):
        if self.data is not None:return self.data[key]
        if isinstance(key,slice):return self.all()[key]
        size=len(self);index=key+size if key<0 else key
        if not 0<=index<size:raise IndexError(key)
        if index not in self.cache:self.cache[index]=self.store.reference_rows('event_fallback','track',order='position',limit=(1,index))[0][1]
        return self.cache[index]
    def all(self):
        if self.data is None:self.data=self.store.read_group('fallback_tracks')
        return self.data
    def __iter__(self):return iter(self.all())


class Namespace(dict):
    def __init__(self,store,values):super().__init__(values);self.store=store
    def __getitem__(self,key):
        if not dict.__contains__(self,key):
            if key=='current_track':value=self.store.current()
            elif key in ('catalogue','adjustments'):value=DeferredMap(self.store,key)
            elif key=='fallback_tracks':value=FallbackView(self.store)
            elif key=='stats_data':value=(self.store.stats_extra or {})|{'plays':DeferredList(self.store,'history')}
            elif key in GROUPS:value=DeferredList(self.store,key)
            else:raise KeyError(key)
            dict.__setitem__(self,key,value)
        return dict.__getitem__(self,key)
    def get(self,key,default=None):
        try:return self[key]
        except KeyError:return default
    def __setitem__(self,key,value):
        if key in GROUPS or key in ('current_track','stats_data'):
            self[key];self.store.replaced.add(key)
        dict.__setitem__(self,key,value)


class CommandMirror:
    def __init__(self,raw,store):self.raw,self.store,self.loaded,self.pending=raw,store,set(),False
    def __getattr__(self,name):return getattr(self.raw,name)
    def add(self,row):
        if row['command_id'] in self.loaded:return
        self.loaded.add(row['command_id']);self.raw.execute('INSERT OR IGNORE INTO commands VALUES (?,?,?,?,?)',self.store.command_value(row))
    def execute(self,sql,args=()):
        if re.search(r'\bcommands\b',sql,re.I):
            if 'MAX(expires)' in sql:
                value=self.store.sql('SELECT MAX(expires) AS maximum FROM event_commands WHERE event_id=?',(self.store.event_id,)).fetchone()['maximum']
                local=self.raw.execute('SELECT MAX(expires) FROM commands').fetchone()[0]
                values=[v for v in (value,local) if v is not None]
                return self.raw.execute('SELECT ?',(max(values) if values else None,))
            match=re.search(r'\bid\s*=\s*\?',sql,re.I)
            if match:
                identifier=args[sql[:match.end()].count('?')-1]
                if identifier not in self.loaded:
                    for row in self.store.read_rows('event_commands','command_id=?',(identifier,)):self.add(row)
                    self.loaded.add(identifier)
            elif not self.pending:
                for row in self.store.read_rows('event_commands','result IS NULL'):self.add(row)
                self.pending=True
        return self.raw.execute(sql,args)


class RuntimeStore:
    def __init__(self,event_id,execute,connection):
        self.event_id,self.execute,self.connection=event_id,execute,connection
        self.before={t:{} for t in TABLES};self.full=set();self.revision=0;self.replaced=set()
        self.meta_before={};self.meta_loaded=set();self.meta_forced=set();self.tracks={};self.track_changes={};self.summary=(0, 0)
        self.namespace_extra={};self.stats_extra={};self.config_version=None;self.full_snapshot=False
        self.direct={}
        self.prefetched_meta = {}
    def sql(self,sql,args=()):return self.execute(self.connection,sql,args)
    def remember(self,table,row):
        columns,keys,_=TABLES[table];key=tuple(row[k] for k in keys)
        self.before[table][key]=tuple(row[c] for c in columns.split())
    def read_rows(self,table,where='1=1',args=(),order=None,limit=None):
        sql=f'SELECT {TABLES[table][0].replace(" ",",")} FROM {table} WHERE event_id=? AND {where}'
        if order:sql+=' ORDER BY '+order
        if limit:sql+=' LIMIT ? OFFSET ?';args=(*args,*limit)
        rows=self.sql(sql,(self.event_id,*args)).fetchall()
        for r in rows:self.remember(table,r)
        if where=='1=1' and limit is None:self.full.add(table)
        return rows
    def reference_rows(self,table,spec,where='1=1',args=(),order=None,limit=None):
        cols=','.join('r.'+c for c in TABLES[table][0].split());bases=','.join('t.'+name+' AS base_'+name for name,_ in TRACK)
        sql=f'SELECT {cols},{bases} FROM {table} r JOIN event_tracks t ON t.event_id=r.event_id AND t.video_id=r.video_id WHERE r.event_id=? AND {where}'
        if order:sql+=' ORDER BY r.'+order
        if limit:sql+=' LIMIT ? OFFSET ?';args=(*args,*limit)
        result=[]
        for r in self.sql(sql,(self.event_id,*args)).fetchall():
            self.remember(table,r);base={name:r['base_'+name] for name,_ in TRACK}
            self.tracks.setdefault(r['video_id'],base);self.remember('event_tracks',dict(video_id=r['video_id'],**base))
            result.append((r,unpack_track(r,base,SPECS[spec])))
        if where=='1=1' and limit is None:self.full.add(table)
        return result
    def initialize(self,token):
        self.token=token;self.ns=Namespace(self,{k:v for k,v in defaults().items() if k in STATE_KEYS});return self.ns
    def load(self,lazy=False):
        rows=self.read_rows('event_playback')
        if not rows:return None
        r=rows[0];self.token=r['token'];self.revision=r['revision'];self.config_version=r['config_version']
        self.summary = (r['fallback_count'], r['fallback_duration'])
        self.namespace_extra=json.loads(r['namespace_extra']) if r['namespace_extra'] else {}
        self.stats_extra=json.loads(r['stats_extra']) if r['stats_extra'] else {}
        self.ns=Namespace(self,self.namespace_extra|SPECS['playback'].decode(r))
        return dict(namespace=self.ns,token=self.token) if lazy else self.materialize()
    def current(self):
        rows=self.reference_rows('event_current','current')
        if rows:return rows[0][1]
        plain=self.read_rows('event_current');return SPECS['current'].decode(plain[0]) if plain else None
    def read_group(self,group):
        table,spec=GROUPS[group]
        if group=='playlists':
            result=[]
            for r in self.read_rows(table,order='position'):
                items=[t for _,t in self.reference_rows('event_playlist_items','track','r.playlist_id=?',(r['playlist_id'],),order='position')]
                result.append(dict(id=r['playlist_id'],tracks=items)|SPECS[spec].decode(r))
            self.full.add('event_playlist_items');return result
        if group=='queue' and hasattr(self,'bridge') and 'settings' in self.ns and not self.full_snapshot:
            b=self.bridge;reservation=b.get('reservation') or {};preview=b.get('next_pick') or {}
            pinned=reservation.get('id','') if not reservation.get('confirmed') else ''
            cutoff=b.clock()-60*self.ns['settings']['nonpositive_expiry_minutes']
            values=[v for _,v in self.reference_rows(table,spec,'(r.v_votes>0 OR COALESCE(r.v_suppressed_at,r.v_timestamp)>? OR r.video_id IN (?,?))',(cutoff,pinned,preview.get('id','')),order='position')]
            self.full.add(table);return values
        if group in ('queue','fallback_tracks'):return [v for _,v in self.reference_rows(table,spec,order='position')]
        return [SPECS[spec].decode(r) for r in self.read_rows(table,order='position')]
    def read_item(self,group,key):
        table,spec=GROUPS[group]
        if group=='adjustments':
            rows=self.read_rows(table,'operation_id=?',(key,));return [rows[0]['video_id'],rows[0]['delta']] if rows else None
        rows=self.reference_rows(table,spec,'r.video_id=?',(key,));return rows[0][1] if rows else None
    def read_mapping(self,group):
        table,spec=GROUPS[group]
        if group=='adjustments':return {r['operation_id']:[r['video_id'],r['delta']] for r in self.read_rows(table)}
        return {r['video_id']:v for r,v in self.reference_rows(table,spec)}
    def prefetch_meta(self, names):
        """Fetch the keys used together without marking unused values for writeback."""
        placeholders = ','.join('?' for _ in names)
        rows = self.read_rows('event_meta', f'name IN ({placeholders})', tuple(names))
        self.prefetched_meta.update(dict.fromkeys(names))
        self.prefetched_meta.update((row['name'], row) for row in rows)

    def meta(self,name):
        if name in self.meta_loaded:return self.meta_before[name]
        if name=='revoked_player_tokens':
            marker=self.read_rows('event_meta','name=?',(name,))
            value={r['token_hash']:r['command_id'] for r in self.read_rows('event_revocations')}
            if not value:
                value=SPECS['meta'].decode(marker[0]) if marker else {}
        else:
            if name in self.prefetched_meta:
                row = self.prefetched_meta[name]
            else:
                rows = self.read_rows('event_meta', 'name=?', (name,))
                row = rows[0] if rows else None
            value = SPECS['meta'].decode(row) if row is not None else None
        self.meta_loaded.add(name);self.meta_before[name]=copy.deepcopy(value);return value
    def command_value(self,r):return [r['command_id'],dump(SPECS['command'].decode(r)),r['expires'],r['result'],r['player']]
    def materialize(self):
        self.full_snapshot=True
        ns=dict(self.namespace_extra)|{k:self.ns[k] for k in STATE_KEYS if k in self.ns}
        ns['current_track']=copy.deepcopy(self.ns['current_track'])
        for group in ('queue','fallback_tracks','playlists','votes','requests'):ns[group]=list(self.ns[group])
        for group in ('catalogue','adjustments'):ns[group]=dict(self.ns[group])
        ns['stats_data']=dict(self.stats_extra)|{'plays':list(self.ns['stats_data']['plays'])}
        meta={r['name']:SPECS['meta'].decode(r) for r in self.read_rows('event_meta')}
        revoked=self.meta('revoked_player_tokens')
        if revoked:meta['revoked_player_tokens']=revoked
        return dict(namespace=ns,token=self.token,meta=meta,commands=[self.command_value(r) for r in self.read_rows('event_commands',order='expires')])
    def fallback_summary(self):
        return self.summary

    def fallback_preview(self, limit):
        count = self.summary[0]
        if not count:
            return []
        start = self.ns['fallback_index'] % count
        limit = min(limit, count)
        first = min(limit, count - start)
        rows = self.reference_rows('event_fallback', 'track', order='position', limit=(first, start))
        if first < limit:
            rows.extend(self.reference_rows('event_fallback', 'track', order='position', limit=(limit - first, 0)))
        return [track for _, track in rows]
    def fallback_position(self,video):
        r=self.sql('SELECT position FROM event_fallback WHERE event_id=? AND video_id=? ORDER BY position LIMIT 1',(self.event_id,video)).fetchone();return r['position'] if r else None
    def track_for(self,video):
        if not video:return {}
        current=self.ns['current_track'] or {};values=[current] if current.get('id')==video else []
        values += [v for _,v in self.reference_rows('event_queue','queue','r.video_id=?',(video,))]
        values += [v for _,v in self.reference_rows('event_fallback','track','r.video_id=?',(video,),order='position',limit=(1,0))]
        cached=self.ns['catalogue'].get(video)
        if cached:values.append(cached)
        result=dict(next((v for v in values if v.get('artist')),next((v for v in values if v.get('title')),{})))
        if not result.get('artwork'):
            art=next((v.get('artwork') for v in values if v.get('artwork')),None)
            if art:result['artwork']=art
        return result
    def cooldown(self,video):return self.sql('SELECT MAX(v_time) AS last_play FROM event_history WHERE event_id=? AND v_id=? AND v_time>?',(self.event_id,video,self.bridge.clock()-604800)).fetchone()['last_play']
    def request_count(self,visitor,since):return self.sql('SELECT COUNT(*) AS used FROM event_requests WHERE event_id=? AND v_visitor=? AND v_at>?',(self.event_id,visitor,since)).fetchone()['used']
    def vote_count(self,visitor,since):return self.sql('SELECT COUNT(*) AS used FROM event_votes WHERE event_id=? AND v_visitor=? AND v_direction=-1 AND v_at>?',(self.event_id,visitor,since)).fetchone()['used']
    def voted(self,visitor,key):return bool(self.sql('SELECT 1 AS found FROM event_votes WHERE event_id=? AND v_visitor=? AND v_track=? LIMIT 1',(self.event_id,visitor,key)).fetchone())
    def display_queue(self,monitor,visitor=None):
        b=self.bridge;reservation=b.get('reservation') or {};preview=b.get('next_pick') or {}
        pinned=reservation.get('id','') if not reservation.get('confirmed') else ''
        cutoff=b.clock()-60*self.ns['settings']['nonpositive_expiry_minutes']
        title='CASE WHEN (r.track_overrides & 1)<>0 THEN r.v_title ELSE t.title END AS title'
        duration='CASE WHEN (r.track_present & 8)=0 THEN NULL WHEN (r.track_overrides & 8)<>0 THEN r.v_duration ELSE t.duration END AS duration'
        artist='CASE WHEN (r.track_present & 2)=0 THEN NULL WHEN (r.track_overrides & 2)<>0 THEN r.v_artist ELSE t.artist END AS artist'
        display_title='CASE WHEN (r.track_present & 4)=0 THEN NULL WHEN (r.track_overrides & 4)<>0 THEN r.v_display_title ELSE t.display_title END AS display_title'
        fields = ','.join((title, artist, display_title, duration, 'r.v_votes AS votes'))
        args = (self.event_id, cutoff, pinned, preview.get('id', ''))
        if not monitor:
            fields += ', r.video_id AS id,r.request_key AS `key`,r.v_owner AS owner,r.v_timestamp AS `timestamp`,r.v_suppressed_at AS suppressed_at'
            fields += ', EXISTS (SELECT 1 FROM event_votes v WHERE v.event_id=r.event_id AND v.v_track=r.request_key AND v.v_visitor=?) AS voted'
            args = (visitor, *args)
        rows=self.sql('SELECT '+fields+' FROM event_queue r JOIN event_tracks t ON t.event_id=r.event_id AND t.video_id=r.video_id WHERE r.event_id=? AND (r.v_votes>0 OR COALESCE(r.v_suppressed_at,r.v_timestamp)>? OR r.video_id IN (?,?)) ORDER BY r.v_votes DESC,r.v_timestamp,r.position',args).fetchall()
        return [{k:v for k,v in dict(r).items() if k!='suppressed_at' or v is not None} for r in rows]
    def has_eligible_queue(self):
        return bool(self.sql('SELECT 1 AS found FROM event_queue WHERE event_id=? AND v_votes>0 AND v_timestamp<=? LIMIT 1',(self.event_id,self.bridge.clock()-self.ns['settings']['selection_delay_seconds'])).fetchone())
    def reverse_downvotes(self,visitor,queue):
        items={item['key']:item for item in queue}
        if not items:return
        rows=self.read_rows('event_votes','v_visitor=? AND v_direction=-1 AND v_active=1 AND v_track IN ('+','.join('?' for _ in items)+')',(visitor,*items))
        for r in rows:
            value=SPECS['votes'].decode(r);item=items[value['track']]
            item['votes']+=1
            if item['votes']>0:item.pop('suppressed_at',None)
            value['active']=False
            updated=dict(r)|SPECS['votes'].encode(value)
            self.direct.setdefault('event_votes',{})[(r['record_id'],)]=tuple(updated[c] for c in TABLES['event_votes'][0].split())
    def playlist_summaries(self):return self.sql('SELECT p.playlist_id AS id,p.v_name AS name,COUNT(i.video_id) AS track_count,SUM(CASE WHEN (i.track_overrides & 8)<>0 THEN i.v_duration ELSE t.duration END) AS duration FROM event_playlists p LEFT JOIN event_playlist_items i ON i.event_id=p.event_id AND i.playlist_id=p.playlist_id LEFT JOIN event_tracks t ON t.event_id=i.event_id AND t.video_id=i.video_id WHERE p.event_id=? GROUP BY p.playlist_id,p.v_name,p.position ORDER BY p.position',(self.event_id,)).fetchall()
    def configuration_tracks(self):
        from protocol.ips_remote import VIDEO

        fallback = self.ns['fallback_tracks']
        if isinstance(fallback, FallbackView) and fallback.data is None:
            tracks = self.sql(
                'SELECT r.video_id AS id, CASE WHEN (r.track_present & 1)=0 THEN \'\' '
                'WHEN (r.track_overrides & 1)<>0 THEN r.v_title ELSE t.title END AS title '
                'FROM event_fallback r JOIN event_tracks t ON t.event_id=r.event_id AND t.video_id=r.video_id '
                'WHERE r.event_id=? ORDER BY r.position', (self.event_id,)).fetchall()
            tracks = [dict(row) for row in tracks]
        else:
            tracks = fallback
        return [dict(id=str(track['id']), title=str(track.get('title', ''))[:180])
                for track in tracks if VIDEO.fullmatch(str(track.get('id', '')))][:500]

    def configuration(self,bridge,version):
        tracks=None
        if not self.config_version:
            tracks=self.configuration_tracks()
            self.config_version=hashlib.sha256(json.dumps(tracks,sort_keys=True).encode()).hexdigest()
        result=dict(version=self.config_version,eventId=bridge.event,online=bool(self.ns['IS_ONLINE']),automatic=bool(bridge.get('auto',False)),nextIndex=self.ns['fallback_index']%max(1,len(self.ns['fallback_tracks'])))
        if version!=self.config_version:result['tracks']=tracks if tracks is not None else self.configuration_tracks()
        return result
    def cleanup(self,bridge,now,write=False):
        if not write or now-self.ns.get('maintenance_at',0)<60:return
        self.ns['maintenance_at']=now
        reservation=bridge.get('reservation') or {}
        pinned=(reservation.get('id','') if not reservation.get('confirmed') else '',(bridge.get('next_pick') or {}).get('id',''))
        self.sql('DELETE FROM event_queue WHERE event_id=? AND v_votes<=0 AND COALESCE(v_suppressed_at,v_timestamp)<=? AND video_id NOT IN (?,?)',(self.event_id,now-60*bridge.ns['settings']['nonpositive_expiry_minutes'],*pinned))
        self.sql('DELETE FROM event_requests WHERE event_id=? AND v_at<=?',(self.event_id,now-86400))
        self.sql('DELETE FROM event_votes WHERE event_id=? AND v_at<=? AND NOT EXISTS (SELECT 1 FROM event_queue q WHERE q.event_id=event_votes.event_id AND q.request_key=event_votes.v_track)',(self.event_id,now-86400))
        self.sql('DELETE FROM event_history WHERE event_id=? AND v_time<=?',(self.event_id,now-604800))
        self.sql('DELETE FROM event_commands WHERE event_id=? AND result IS NOT NULL AND expires<?',(self.event_id,now*1000-86400000))
        self.sql('DELETE FROM event_catalogue WHERE event_id=? AND v_at<=?',(self.event_id,now-86400))
        references=('event_catalogue','event_queue','event_fallback','event_playlist_items','event_current')
        self.sql('DELETE FROM event_tracks WHERE event_id=?'+''.join(f' AND NOT EXISTS (SELECT 1 FROM {t} r WHERE r.event_id=event_tracks.event_id AND r.video_id=event_tracks.video_id)' for t in references),(self.event_id,))
    def canonical(self,video,value):
        if video not in self.tracks:
            rows=self.read_rows('event_tracks','video_id=?',(video,));self.tracks[video]={k:rows[0][k] for k,_ in TRACK} if rows else {k:value.get(k) for k,_ in TRACK}
        if (video,) not in self.before['event_tracks']:self.track_changes[video]=dict(video_id=video,**self.tracks[video])
        return self.tracks[video]

    def plan(self,bridge):
        after=copy.deepcopy(self.direct);deletions=set();ns=self.ns
        def row(table,values):
            key=tuple(values[k] for k in TABLES[table][1]);after.setdefault(table,{})[key]=tuple(values[c] for c in TABLES[table][0].split())
        def ref(table,base,value,spec):
            video=base.get('video_id') or (value or {}).get('id')
            packed=pack_track(value,self.canonical(video,value),SPECS[spec]) if video else SPECS[spec].encode(value)|{'track_overrides':0,'track_present':0}
            row(table,base|packed)
        groups={k:dict.__getitem__(ns,k) for k in GROUPS if dict.__contains__(ns,k)}
        if dict.__contains__(ns,'stats_data'):groups['history']=ns['stats_data']['plays']
        for group,data in groups.items():
            table,spec=GROUPS[group]
            if isinstance(data,DeferredMap):
                for key,value in data.data.items():
                    if value is None:continue
                    if group=='adjustments':row(table,dict(operation_id=key,video_id=value[0],delta=value[1]))
                    else:ref(table,dict(video_id=key),value,spec)
                for key,value in data.data.items():
                    if value is None and (key,) in self.before[table]:deletions.add((table,(key,)))
                continue
            if isinstance(data,dict):
                if group in self.replaced and table not in self.full:self.read_mapping(group)
                after.setdefault(table,{})
                for key,value in data.items():
                    if group=='adjustments':row(table,dict(operation_id=key,video_id=value[0],delta=value[1]))
                    else:ref(table,dict(video_id=key),value,spec)
                continue
            if isinstance(data,FallbackView) and data.data is None:continue
            appending=isinstance(data,DeferredList) and data.data is None
            if appending:
                values=data.additions
                if not values:continue
                last=self.sql(f'SELECT MAX(position) AS position FROM {table} WHERE event_id=?',(self.event_id,)).fetchone()['position']
                start=(last if last is not None else -1)+1
            else:
                values=list(data);start=0
                if table not in self.full:self.read_group(group)
                after.setdefault(table,{})
            counts=Counter()
            for index,value in enumerate(values,start):
                if group=='playlists':
                    row(table,dict(playlist_id=value['id'],position=index)|SPECS['playlists'].encode({k:v for k,v in value.items() if k not in ('id','tracks')}))
                    for pos,item in enumerate(value['tracks']):ref('event_playlist_items',dict(playlist_id=value['id'],position=pos,video_id=item['id']),item,'track')
                    after.setdefault('event_playlist_items',{})
                elif group in ('fallback_tracks','queue'):
                    base=dict(position=index,video_id=value['id'])
                    if group=='queue':base['request_key']=value['key']
                    ref(table,base,value,spec)
                else:
                    identity=dump(value);number=counts[identity];counts[identity]+=1
                    identifier=hashlib.sha256((identity+':'+str(number)).encode()).hexdigest()
                    if appending:
                        while (identifier,) in after.get(table,{}) or self.sql(f'SELECT 1 AS found FROM {table} WHERE event_id=? AND record_id=?',(self.event_id,identifier)).fetchone():
                            number+=1;identifier=hashlib.sha256((identity+':'+str(number)).encode()).hexdigest()
                    row(table,dict(record_id=identifier,position=index)|SPECS[spec].encode(value))
        if dict.__contains__(ns,'current_track'):
            value=ns['current_track'];self.current();ref('event_current',dict(video_id=(value or {}).get('id')),value,'current')
        for name in self.meta_loaded:
            found=bridge.db.execute('SELECT value FROM meta WHERE key=?',(name,)).fetchone()
            if found is None:continue
            value=json.loads(found[0])
            if name=='revoked_player_tokens':
                row('event_meta',dict(name=name)|SPECS['meta'].encode({} if isinstance(value,dict) else value))
                after['event_revocations']={}
                for digest,command in (value or {}).items():row('event_revocations',dict(token_hash=digest,command_id=command))
            elif value!=self.meta_before[name] or (name,) in self.before['event_meta'] or name in self.meta_forced:
                row('event_meta',dict(name=name)|SPECS['meta'].encode(value))
        raw=bridge.db.raw if isinstance(bridge.db,CommandMirror) else bridge.db
        for command in raw.execute('SELECT * FROM commands'):
            row('event_commands',dict(command_id=command['id'],expires=command['expires'],result=command['result'],player=command['player'])|SPECS['command'].encode(json.loads(command['payload'])))
        for key in self.before['event_commands']:
            if key not in after.get('event_commands',{}):deletions.add(('event_commands',key))
        if 'event_fallback' in after:
            tracks=self.configuration_tracks()
            self.config_version=hashlib.sha256(json.dumps(tracks,sort_keys=True).encode()).hexdigest()
            fallback = ns['fallback_tracks']
            self.summary = (len(fallback), sum(track.get('duration') or 0 for track in fallback))
        extra={k:v for k,v in dict.items(ns) if k not in set(GROUPS)|STATE_KEYS|{'current_track','stats_data','settings'}}
        stats_extra={k:v for k,v in ns['stats_data'].items() if k!='plays'} if dict.__contains__(ns,'stats_data') else self.stats_extra
        row('event_playback',dict(token=bridge.token,revision=self.revision,config_version=self.config_version,fallback_count=self.summary[0],fallback_duration=self.summary[1],namespace_extra=dump(extra) if extra else None,stats_extra=dump(stats_extra) if stats_extra else None)|SPECS['playback'].encode({k:dict.__getitem__(ns,k) for k in STATE_KEYS if dict.__contains__(ns,k)}))
        for value in self.track_changes.values():row('event_tracks',value)
        updates={}
        for table,rows in after.items():
            if table in self.full:
                for key in self.before[table].keys()-rows.keys():deletions.add((table,key))
            for key,value in rows.items():
                if self.before[table].get(key)!=value:updates.setdefault(table,{})[key]=value
        return (updates,deletions) if updates or deletions else None

    def write(self,plan):
        updates,deletions=plan;state=updates.setdefault('event_playback',{})
        if () not in state:state[()]=self.before['event_playback'][()]
        columns=TABLES['event_playback'][0].split();values=list(state[()]);values[columns.index('revision')]=self.revision+1;state[()]=tuple(values)
        for table,key in deletions:
            where='event_id=?'+''.join(' AND '+k+'=?' for k in TABLES[table][1]);self.sql(f'DELETE FROM {table} WHERE {where}',(self.event_id,*key))
        for table,rows in updates.items():
            columns=TABLES[table][0].split();keys=TABLES[table][1]
            for key,values in rows.items():
                if key in self.before[table]:self.sql(f'UPDATE {table} SET {",".join(c+"=?" for c in columns)} WHERE event_id=?'+''.join(' AND '+k+'=?' for k in keys),(*values,self.event_id,*key))
                else:self.sql(f'INSERT INTO {table} (event_id,{",".join(columns)}) VALUES ({",".join("?" for _ in range(len(columns)+1))})',(self.event_id,*values))

    def import_snapshot(self,saved):
        from playback import EventBridge
        self.initialize(saved['token'])
        for key,value in saved['namespace'].items():
            if key!='settings':self.ns[key]=copy.deepcopy(value)
        self.meta_forced=set(saved.get('meta',{}))
        bridge=EventBridge(self.ns,':memory:',saved['token'],self.event_id,store=self)
        try:
            for name,value in saved.get('meta',{}).items():bridge.put(name,value)
            for command in saved.get('commands',[]):bridge.db.raw.execute('INSERT INTO commands VALUES (?,?,?,?,?)',command)
            plan=self.plan(bridge)
            if plan:self.write(plan)
        finally:bridge.db.close()


def migrate_legacy(app,db,connection):
    """Verify each complete import, then remove its obsolete copies in the same transaction."""
    from runtime_storage_v4 import RuntimeStore as OldStore, TABLES as OLD_TABLES
    if app.config['SQLITE_TEST_PATH']:
        names={r['name'] for r in db.execute(connection,"SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    else:
        names={next(iter(r.values())) for r in db.execute(connection,'SHOW TABLES').fetchall()}
    ids={r['event_id'] for r in db.execute(connection,'SELECT event_id FROM event_runtime').fetchall()}
    if 'runtime_state' in names:ids|={r['event_id'] for r in db.execute(connection,'SELECT event_id FROM runtime_state').fetchall()}
    lock='' if app.config['SQLITE_TEST_PATH'] else ' FOR UPDATE'
    for eid in sorted(ids):
        db.execute(connection,'SELECT id FROM events WHERE id=?'+lock,(eid,)).fetchone()
        if db.execute(connection,'SELECT event_id FROM event_playback WHERE event_id=?',(eid,)).fetchone():connection.commit();continue
        old=OldStore(eid,db.execute,connection).load() if 'runtime_state' in names else None
        if old is None:
            row=db.execute(connection,'SELECT payload FROM event_runtime WHERE event_id=?',(eid,)).fetchone();old=json.loads(row['payload'])
        if not isinstance(old,dict) or not isinstance(old.get('namespace'),dict) or not old.get('token'):raise ValueError('Invalid legacy runtime for event '+eid)
        store=RuntimeStore(eid,db.execute,connection);store.import_snapshot(old)
        imported=RuntimeStore(eid,db.execute,connection).load()
        expected=copy.deepcopy(old);expected['namespace'].pop('settings',None)
        expected['meta'].setdefault('event',eid)
        # Order of the command ledger is immaterial; command IDs/results are retained exactly.
        def commands(rows):return sorted([[r[0],json.loads(r[1]),*r[2:]] for r in rows],key=lambda r:r[0])
        expected['commands']=commands(expected.get('commands',[]));imported['commands']=commands(imported['commands'])
        if imported!=expected:raise ValueError('Runtime migration verification failed for event '+eid)
        for table in OLD_TABLES:
            if table in names:db.execute(connection,f'DELETE FROM {table} WHERE event_id=?',(eid,))
        db.execute(connection,'DELETE FROM event_runtime WHERE event_id=?',(eid,));connection.commit()
