"""Schema 5: typed runtime records. JSON is only for unknown optional extensions."""
import copy
import json
import re

TRACK = [('title','TEXT'),('artist','TEXT'),('display_title','TEXT'),('duration','DOUBLE'),('artwork','TEXT')]
STATUS = [('videoId','TEXT'),('position','DOUBLE'),('duration','DOUBLE'),('playbackState','TEXT'),
          ('endedEvent','TEXT'),('endedVideoId','TEXT'),('hasPlayer','BOOL'),('appVersion','TEXT'),
          ('adapterVersion','TEXT'),('receivedAt','DOUBLE'),('deviceName','TEXT'),('deviceType','TEXT'),
          ('crossfadeCapable','BOOL'),('crossfadeActive','BOOL')]
RESERVATION = [('id','VARCHAR(11)'),('title','TEXT'),('timestamp','DOUBLE'),('origin','TEXT'),('index','INTEGER'),
               ('command','TEXT'),('created','DOUBLE'),('confirmed','BOOL')]
META = list(dict(STATUS + RESERVATION + [('playingAt','DOUBLE'),('startedAt','DOUBLE'),('after','TEXT'),
       ('immediate','BOOL'),('kind','TEXT'),('at','DOUBLE'),('attempts','INTEGER'),('lastAt','DOUBLE'),
       ('faultId','TEXT'),('digest','TEXT'),('expires','DOUBLE'),('replace','BOOL'),('previous','OBJECT'),
       *[('previous.'+k,t) for k,t in RESERVATION],('track','OBJECT'),*[('track.'+k,t) for k,t in RESERVATION]]).items())
COMMAND = [('id','VARCHAR(96)'),('action','TEXT'),('expiresAt','DOUBLE'),('sequence','INTEGER'),('controlEpoch','TEXT'),
           ('videoId','TEXT'),('metadata','OBJECT'),('metadata.videoId','TEXT'),('metadata.title','TEXT'),
           ('transportAction','TEXT'),('crossfade','BOOL'),('crossfadeImmediate','BOOL'),('ordinaryFallbackHandled','BOOL')]


def dump(value):
    def numbers(v):
        if isinstance(v,float) and v.is_integer(): return int(v)
        if isinstance(v,dict): return {k:numbers(x) for k,x in v.items()}
        if isinstance(v,list): return [numbers(x) for x in v]
        return v
    return json.dumps(numbers(value),ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def column(path):
    return 'v_'+re.sub(r'([a-z0-9])([A-Z])',r'\1_\2',path).lower().replace('.','_')


class Record:
    def __init__(self,fields): self.fields=fields
    @property
    def columns(self): return ['presence','kind','scalar_text','scalar_number','scalar_integer','scalar_bool',*[column(p) for p,_ in self.fields],'extension']
    @property
    def definition(self):
        return ', '.join(['presence VARCHAR(128) NOT NULL','kind INTEGER NOT NULL','scalar_text LONGTEXT','scalar_number DOUBLE','scalar_integer BIGINT','scalar_bool INTEGER',
                         *[column(p)+' '+('INTEGER' if t in ('BOOL','OBJECT') else t) for p,t in self.fields],'extension LONGTEXT'])
    def encode(self,value):
        row=dict.fromkeys(self.columns);row.update(presence='0',kind=0)
        if value is None:return row
        if isinstance(value,bool):row.update(kind=2,scalar_bool=int(value));return row
        if isinstance(value,int):row.update(kind=6,scalar_integer=value);return row
        if isinstance(value,float):row.update(kind=3,scalar_number=value);return row
        if isinstance(value,str):row.update(kind=4,scalar_text=value);return row
        if not isinstance(value,dict):row.update(kind=5,extension=dump(value));return row
        row['kind']=1; mask=0; extra=copy.deepcopy(value)
        for i,(path,typ) in enumerate(self.fields):
            parts=path.split('.');node=value;tail=extra
            for part in parts[:-1]:
                node=node.get(part) if isinstance(node,dict) else None
                tail=tail.get(part) if isinstance(tail,dict) else None
            if not isinstance(node,dict) or parts[-1] not in node:continue
            mask|=1<<i;v=node[parts[-1]]
            if typ=='OBJECT':
                if v is not None and not isinstance(v,dict): raise ValueError('Invalid protocol object '+path)
                row[column(path)]=1 if v is not None else None
            else:
                row[column(path)]=int(v) if typ=='BOOL' and v is not None else v
                if isinstance(tail,dict):tail.pop(parts[-1],None)
        for path,typ in reversed(self.fields):
            if typ=='OBJECT':
                parts=path.split('.');node=extra
                for part in parts[:-1]:node=node.get(part,{}) if isinstance(node,dict) else {}
                if isinstance(node,dict) and node.get(parts[-1]) in (None,{}):node.pop(parts[-1],None)
        row['presence']=format(mask,'x');row['extension']=dump(extra) if extra else None
        return row
    def decode(self,row):
        kind=row['kind']
        if kind==0:return None
        if kind==2:return bool(row['scalar_bool'])
        if kind==3:return row['scalar_number']
        if kind==6:return row['scalar_integer']
        if kind==4:return row['scalar_text']
        if kind==5:return json.loads(row['extension'])
        value={};mask=int(row['presence'],16)
        for i,(path,typ) in enumerate(self.fields):
            if not mask&(1<<i):continue
            node=value;parts=path.split('.')
            for part in parts[:-1]:node=node.setdefault(part,{})
            v=row[column(path)];node[parts[-1]]=({} if v is not None else None) if typ=='OBJECT' else bool(v) if typ=='BOOL' and v is not None else v
        def merge(target,extra):
            for k,v in extra.items():
                if isinstance(v,dict) and isinstance(target.get(k),dict):merge(target[k],v)
                else:target[k]=v
        if row['extension']:merge(value,json.loads(row['extension']))
        return value


SPECS={
 'playback':Record([('fallback_index','INTEGER'),('fallback_order_version','INTEGER'),('IS_ONLINE','BOOL'),('visitor_offline','BOOL'),('maintenance_at','DOUBLE')]),
 'current':Record([('id','VARCHAR(11)'),*TRACK]),
 'playlists':Record([('name','TEXT')]),
 'queue':Record([('id','VARCHAR(11)'),*TRACK,('key','VARCHAR(96)'),('votes','INTEGER'),('owner','VARCHAR(128)'),('timestamp','DOUBLE'),('suppressed_at','DOUBLE')]),
 'track':Record([('id','VARCHAR(11)'),*TRACK]),
 'catalogue':Record([('id','VARCHAR(11)'),*TRACK,('at','DOUBLE'),('monitor_metadata_checked','DOUBLE')]),
 'votes':Record([('visitor','VARCHAR(128)'),('track','VARCHAR(96)'),('direction','INTEGER'),('at','DOUBLE'),('active','BOOL')]),
 'requests':Record([('visitor','VARCHAR(128)'),('at','DOUBLE')]),
 'history':Record([('id','VARCHAR(11)'),('title','TEXT'),('time','DOUBLE')]),
 'meta':Record(META),'command':Record(COMMAND),
}

# Track metadata is shared; reference records normally contain NULL override columns.
def pack_track(value,canonical,spec):
    result=spec.encode(value);override=0
    for i,(name,_) in enumerate(TRACK):
        key=column(name)
        if name in value and value[name] != canonical.get(name):override|=1<<i
        elif name in value and name not in canonical:override|=1<<i
        else:result[key]=None
    result['track_overrides']=override
    result['track_present']=sum(1<<i for i,(name,_) in enumerate(TRACK) if name in value)
    return result


def unpack_track(row,canonical,spec):
    values=dict(row);overrides=row['track_overrides']
    for i,(name,_) in enumerate(TRACK):
        if not overrides&(1<<i):values[column(name)]=canonical.get(name)
    return spec.decode(values)


TABLES={}
def table(name,keys,base,spec=None,track=False):
    definition=base
    columns=[p.strip().split()[0] for p in base.split(',') if p.strip()]
    if spec:
        definition+=', '+SPECS[spec].definition;columns+=SPECS[spec].columns
    if track:definition+=', track_overrides INTEGER NOT NULL, track_present INTEGER NOT NULL';columns+=['track_overrides','track_present']
    TABLES[name]=(' '.join(columns),tuple(keys),definition)

table('event_playback',[],'token VARCHAR(256) NOT NULL, revision BIGINT NOT NULL, config_version VARCHAR(64), fallback_count INTEGER NOT NULL, fallback_duration DOUBLE NOT NULL, namespace_extra LONGTEXT, stats_extra LONGTEXT','playback')
table('event_current',[],'video_id VARCHAR(11)','current',True)
table('event_tracks',['video_id'],'video_id VARCHAR(11) NOT NULL, title TEXT, artist TEXT, display_title TEXT, duration DOUBLE, artwork TEXT')
table('event_playlists',['playlist_id'],'playlist_id VARCHAR(200) NOT NULL, position INTEGER NOT NULL','playlists')
table('event_playlist_items',['playlist_id','position'],'playlist_id VARCHAR(200) NOT NULL, position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL','track',True)
table('event_fallback',['position'],'position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL','track',True)
table('event_catalogue',['video_id'],'video_id VARCHAR(11) NOT NULL','catalogue',True)
table('event_queue',['request_key'],'request_key VARCHAR(96) NOT NULL, position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL','queue',True)
table('event_votes',['record_id'],'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL','votes')
table('event_requests',['record_id'],'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL','requests')
table('event_history',['record_id'],'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL','history')
table('event_adjustments',['operation_id'],'operation_id VARCHAR(96) NOT NULL, video_id VARCHAR(11) NOT NULL, delta VARCHAR(16) NOT NULL')
table('event_meta',['name'],'name VARCHAR(128) NOT NULL','meta')
table('event_commands',['command_id'],'command_id VARCHAR(96) NOT NULL, expires DOUBLE NOT NULL, result VARCHAR(32), player VARCHAR(96) NOT NULL','command')
table('event_revocations',['token_hash'],'token_hash VARCHAR(64) NOT NULL, command_id VARCHAR(96) NOT NULL')

INDEXES=[('event5_queue_rank','event_queue','event_id,v_votes,v_timestamp'),
 ('event5_votes_quota','event_votes','event_id,v_visitor(128),v_direction,v_at'),
 ('event5_votes_request','event_votes','event_id,v_track(96),v_visitor(128)'),
 ('event5_requests_quota','event_requests','event_id,v_visitor(128),v_at'),
 ('event5_history_cooldown','event_history','event_id,v_id(11),v_time'),
 ('event5_votes_position','event_votes','event_id,position'),
 ('event5_requests_position','event_requests','event_id,position'),
 ('event5_history_position','event_history','event_id,position'),
 ('event5_commands_pending','event_commands','event_id,result,expires'),
 ('event5_commands_expiry','event_commands','event_id,expires'),
 ('event5_votes_expiry','event_votes','event_id,v_at'),
 ('event5_requests_expiry','event_requests','event_id,v_at'),
 ('event5_history_expiry','event_history','event_id,v_time'),
 ('event5_catalogue_expiry','event_catalogue','event_id,v_at'),
 ('event5_playlist_video','event_playlist_items','event_id,video_id'),
 ('event5_fallback_video','event_fallback','event_id,video_id')]
INDEXES.append(('event5_queue_video','event_queue','event_id,video_id'))


def schema_statements(sqlite,event_charset=None,event_collation=None):
    result=[]
    for name,(_,keys,definition) in TABLES.items():
        sql=f'CREATE TABLE IF NOT EXISTS {name} (event_id VARCHAR(36) NOT NULL, {definition}, PRIMARY KEY ({",".join(("event_id",*keys))}), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)'
        if not sqlite:
            suffix=' CHARACTER SET utf8mb4 COLLATE utf8mb4_bin'
            sql=re.sub(r'VARCHAR\(\d+\)',lambda m:m[0]+suffix,sql)
            parent=''
            if event_charset is not None or event_collation is not None:
                if not all(isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_]+',v) for v in (event_charset,event_collation)):raise ValueError('Invalid event column encoding')
                parent=f' CHARACTER SET {event_charset} COLLATE {event_collation}'
            sql=sql.replace('event_id VARCHAR(36)'+suffix,'event_id VARCHAR(36)'+parent)
        result.append(sql)
    return result
