"""Relational runtime persistence; the protocol's request-local bridge stays unchanged.

Large collections have indexed rows, shared track metadata and per-row deltas.
JSON remains limited to small protocol values, extensions and metadata overrides.
"""
from collections import Counter
import copy
import hashlib
import json
import re


def dump(value):
    def numbers(v):
        if isinstance(v, float) and v.is_integer(): return int(v)
        if isinstance(v, dict): return {k: numbers(x) for k, x in v.items()}
        if isinstance(v, list): return [numbers(x) for x in v]
        return v
    return json.dumps(numbers(value), ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


# Columns after event_id, primary key, SQL definitions. Every table is event scoped.
TABLES = {
    'runtime_state': ('token fallback_index fallback_order_version is_online visitor_offline current_video current_data namespace_extra stats_extra revision', (),
        'token VARCHAR(256) NOT NULL, fallback_index INTEGER NOT NULL, fallback_order_version INTEGER, is_online INTEGER NOT NULL, visitor_offline INTEGER NOT NULL, current_video VARCHAR(11), current_data LONGTEXT NOT NULL, namespace_extra LONGTEXT NOT NULL, stats_extra LONGTEXT NOT NULL, revision BIGINT NOT NULL'),
    'runtime_tracks': ('video_id title artist display_title duration artwork', ('video_id',),
        'video_id VARCHAR(11) NOT NULL, title TEXT, artist TEXT, display_title TEXT, duration DOUBLE, artwork TEXT'),
    'runtime_playlists': ('playlist_id position name details', ('playlist_id',),
        'playlist_id VARCHAR(200) NOT NULL, position INTEGER NOT NULL, name TEXT, details LONGTEXT NOT NULL'),
    'runtime_playlist_tracks': ('playlist_id position video_id details', ('playlist_id', 'position'),
        'playlist_id VARCHAR(200) NOT NULL, position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL, details LONGTEXT NOT NULL'),
    'runtime_fallback': ('position video_id details', ('position',),
        'position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL, details LONGTEXT NOT NULL'),
    'runtime_catalogue': ('video_id seen_at details', ('video_id',),
        'video_id VARCHAR(11) NOT NULL, seen_at DOUBLE, details LONGTEXT NOT NULL'),
    'runtime_queue': ('request_key position video_id votes owner requested_at suppressed_at details', ('request_key',),
        'request_key VARCHAR(96) NOT NULL, position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL, votes INTEGER NOT NULL, owner VARCHAR(128) NOT NULL, requested_at DOUBLE NOT NULL, suppressed_at DOUBLE, details LONGTEXT NOT NULL'),
    'runtime_votes': ('record_id position visitor request_key direction voted_at active details', ('record_id',),
        'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL, visitor VARCHAR(128) NOT NULL, request_key VARCHAR(96) NOT NULL, direction INTEGER NOT NULL, voted_at DOUBLE NOT NULL, active INTEGER, details LONGTEXT NOT NULL'),
    'runtime_requests': ('record_id position visitor requested_at details', ('record_id',),
        'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL, visitor VARCHAR(128) NOT NULL, requested_at DOUBLE NOT NULL, details LONGTEXT NOT NULL'),
    'runtime_history': ('record_id position video_id title played_at details', ('record_id',),
        'record_id VARCHAR(64) NOT NULL, position INTEGER NOT NULL, video_id VARCHAR(11) NOT NULL, title TEXT, played_at DOUBLE NOT NULL, details LONGTEXT NOT NULL'),
    'runtime_adjustments': ('operation_id video_id delta', ('operation_id',),
        'operation_id VARCHAR(96) NOT NULL, video_id VARCHAR(11) NOT NULL, delta VARCHAR(16) NOT NULL'),
    'runtime_meta': ('name value', ('name',), 'name VARCHAR(128) NOT NULL, value LONGTEXT NOT NULL'),
    'runtime_commands': ('command_id payload expires result player', ('command_id',),
        'command_id VARCHAR(96) NOT NULL, payload LONGTEXT NOT NULL, expires DOUBLE NOT NULL, result VARCHAR(32), player VARCHAR(96) NOT NULL'),
}
SCHEMA = [
    f"CREATE TABLE IF NOT EXISTS {table} (event_id VARCHAR(36) NOT NULL, {definition}, "
    f"PRIMARY KEY ({','.join(('event_id', *keys))}), FOREIGN KEY(event_id) REFERENCES events(id) ON DELETE CASCADE)"
    for table, (_, keys, definition) in TABLES.items()
]


def schema_statements(sqlite, event_charset=None, event_collation=None):
    if sqlite:
        return SCHEMA
    # YouTube IDs, playlist IDs, visitor/command IDs and protocol keys are case-sensitive.
    # Keep event_id's inherited collation compatible with the existing events FK.
    suffix = ' CHARACTER SET utf8mb4 COLLATE utf8mb4_bin'
    event_type = 'event_id VARCHAR(36)'
    if event_charset is not None or event_collation is not None:
        if not all(isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_]+', v) for v in (event_charset, event_collation)):
            raise ValueError('Unsupported events.id character set/collation')
        event_type += f' CHARACTER SET {event_charset} COLLATE {event_collation}'
    return [re.sub(r'VARCHAR\(\d+\)', lambda m: m[0] + suffix, sql)
            .replace('event_id VARCHAR(36)' + suffix, event_type) for sql in SCHEMA]
# Inline secondary indexes are portable via separate driver-specific CREATE handling.
INDEXES = [
    ('runtime_queue_rank', 'runtime_queue', 'event_id,votes,requested_at'),
    ('runtime_votes_quota', 'runtime_votes', 'event_id,visitor,direction,voted_at'),
    ('runtime_votes_request', 'runtime_votes', 'event_id,request_key,visitor'),
    ('runtime_requests_quota', 'runtime_requests', 'event_id,visitor,requested_at'),
    ('runtime_history_cooldown', 'runtime_history', 'event_id,video_id,played_at'),
    ('runtime_commands_pending', 'runtime_commands', 'event_id,result,expires'),
]
TRACK_FIELDS = ('title', 'artist', 'display_title', 'duration', 'artwork')
NS_FIELDS = {'queue', 'fallback_tracks', 'fallback_index', 'fallback_order_version', 'current_track', 'IS_ONLINE',
             'visitor_offline', 'stats_data', 'votes', 'requests', 'catalogue', 'adjustments', 'playlists', 'settings'}


def defaults():
    return dict(queue=[], fallback_tracks=[], fallback_index=0, current_track=None, IS_ONLINE=True,
                visitor_offline=False, stats_data={'plays': []}, votes=[], requests=[], catalogue={}, adjustments={}, playlists=[])


def extras(record, known):
    # Explicit nulls survive round trips; absent fields remain absent.
    return {k: v for k, v in record.items() if k not in known or v is None}


def restore(values, details):
    return {k: v for k, v in values.items() if v is not None} | json.loads(details)


def flatten(saved, revision=0):
    ns = defaults() | saved.get('namespace', {})
    tables = {name: {} for name in TABLES}
    tracks = {}

    def row(table, *values):
        columns, keys, _ = TABLES[table]
        record = dict(zip(columns.split(), values, strict=True))
        tables[table][tuple(record[k] for k in keys)] = tuple(values)

    def track_ref(track, video=None):
        video = video or track['id']
        fields = {k: track[k] for k in TRACK_FIELDS if k in track}
        canonical = tracks.setdefault(video, fields)
        details = dict(set={k: v for k, v in fields.items() if v is None or k not in canonical or canonical[k] != v},
                       omit=[k for k in canonical if k not in fields], has_id='id' in track)
        return video, details

    for position, playlist in enumerate(ns['playlists']):
        row('runtime_playlists', playlist['id'], position, playlist.get('name'), dump(extras(playlist, {'id', 'name', 'tracks'})))
        for index, track in enumerate(playlist['tracks']):
            video, ref = track_ref(track)
            row('runtime_playlist_tracks', playlist['id'], index, video,
                dump(dict(ref=ref, extra=extras(track, {*TRACK_FIELDS, 'id'}))))
    for index, track in enumerate(ns['fallback_tracks']):
        video, ref = track_ref(track)
        row('runtime_fallback', index, video, dump(dict(ref=ref, extra=extras(track, {*TRACK_FIELDS, 'id'}))))
    for video, track in ns['catalogue'].items():
        _, ref = track_ref(track, video)
        row('runtime_catalogue', video, track.get('at'), dump(dict(ref=ref, extra=extras(track, {*TRACK_FIELDS, 'id', 'at'}))))
    for index, track in enumerate(ns['queue']):
        video, ref = track_ref(track)
        known = {*TRACK_FIELDS, 'id', 'key', 'votes', 'owner', 'timestamp', 'suppressed_at'}
        row('runtime_queue', track['key'], index, video, track['votes'], track['owner'], track['timestamp'], track.get('suppressed_at'),
            dump(dict(ref=ref, extra=extras(track, known))))
    for table, records, mapping in [
        ('runtime_votes', ns['votes'], {'visitor': 'visitor', 'request_key': 'track', 'direction': 'direction', 'voted_at': 'at', 'active': 'active'}),
        ('runtime_requests', ns['requests'], {'visitor': 'visitor', 'requested_at': 'at'}),
        ('runtime_history', ns['stats_data']['plays'], {'video_id': 'id', 'title': 'title', 'played_at': 'time'}),
    ]:
        counts = Counter()
        for index, record in enumerate(records):
            # Stable IDs across expiry/reordering; identical quota entries remain distinct.
            identity = dump(record)
            occurrence = counts[identity]; counts[identity] += 1
            identifier = hashlib.sha256((identity + ':' + str(occurrence)).encode()).hexdigest()
            row(table, identifier, index, *(record.get(k) for k in mapping.values()), dump(extras(record, set(mapping.values()))))
    for operation, (video, delta) in ns['adjustments'].items():
        row('runtime_adjustments', operation, video, delta)
    current = ns['current_track']
    video, ref = track_ref(current) if current else (None, None)
    row('runtime_state', saved['token'], ns['fallback_index'], ns.get('fallback_order_version'), int(ns['IS_ONLINE']), int(ns['visitor_offline']),
        video, dump(dict(ref=ref, extra=extras(current, {*TRACK_FIELDS, 'id'}))) if current else dump(current),
        dump(extras(ns, NS_FIELDS)), dump(extras(ns['stats_data'], {'plays'})), revision)
    for video, fields in tracks.items():
        # Null presence is carried by reference metadata, not duplicated track documents.
        row('runtime_tracks', video, *(fields.get(k) for k in TRACK_FIELDS))
    for name, value in saved.get('meta', {}).items():
        row('runtime_meta', name, dump(value))
    for command in saved.get('commands', []):
        row('runtime_commands', *command)
    return tables


class RuntimeStore:
    def __init__(self, event_id, execute, connection):
        self.event_id, self.execute, self.connection = event_id, execute, connection
        self.before = {name: {} for name in TABLES}
        self.revision = 0
        self.loaded = None

    def sql(self, sql, args=()):
        return self.execute(self.connection, sql, args)

    def load(self):
        for table, (columns, keys, _) in TABLES.items():
            rows = self.sql(f'SELECT {columns.replace(" ", ",")} FROM {table} WHERE event_id=?', (self.event_id,)).fetchall()
            self.before[table] = {tuple(r[k] for k in keys): tuple(r[c] for c in columns.split()) for r in rows}
        if not self.before['runtime_state']:
            return None
        state = self.records('runtime_state')[0]
        self.revision = state['revision']
        pool = {r['video_id']: r for r in self.records('runtime_tracks')}

        def track(video, details):
            details = json.loads(details) if isinstance(details, str) else details
            ref = details['ref']
            result = {k: v for k, v in pool[video].items() if k in TRACK_FIELDS and v is not None and k not in ref['omit']}
            result.update(ref['set'])
            if ref['has_id']: result['id'] = video
            return result | details['extra']

        ns = defaults() | json.loads(state['namespace_extra'])
        ns.update(fallback_index=state['fallback_index'], IS_ONLINE=bool(state['is_online']), visitor_offline=bool(state['visitor_offline']))
        if state['fallback_order_version'] is not None: ns['fallback_order_version'] = state['fallback_order_version']
        ns['current_track'] = track(state['current_video'], state['current_data']) if state['current_video'] else json.loads(state['current_data'])
        ns['stats_data'] = json.loads(state['stats_extra']) | {'plays': []}
        members = {}
        for r in self.records('runtime_playlist_tracks', 'position'):
            members.setdefault(r['playlist_id'], []).append(track(r['video_id'], r['details']))
        ns['playlists'] = [restore(dict(id=r['playlist_id'], name=r['name'], tracks=members.get(r['playlist_id'], [])), r['details'])
                           for r in self.records('runtime_playlists', 'position')]
        ns['fallback_tracks'] = [track(r['video_id'], r['details']) for r in self.records('runtime_fallback', 'position')]
        ns['catalogue'] = {r['video_id']: restore({'at': r['seen_at']}, '{}') | track(r['video_id'], r['details']) for r in self.records('runtime_catalogue')}
        ns['queue'] = [restore(dict(key=r['request_key'], votes=r['votes'], owner=r['owner'],
                          timestamp=r['requested_at'], suppressed_at=r['suppressed_at']), '{}') | track(r['video_id'], r['details']) for r in self.records('runtime_queue', 'position')]
        for table, target, mapping in [
            ('runtime_votes', ns['votes'], {'visitor': 'visitor', 'request_key': 'track', 'direction': 'direction', 'voted_at': 'at', 'active': 'active'}),
            ('runtime_requests', ns['requests'], {'visitor': 'visitor', 'requested_at': 'at'}),
            ('runtime_history', ns['stats_data']['plays'], {'video_id': 'id', 'title': 'title', 'played_at': 'time'}),
        ]:
            for r in self.records(table, 'position'):
                values = {dest: bool(r[src]) if src == 'active' and r[src] is not None else r[src] for src, dest in mapping.items()}
                target.append(restore(values, r['details']))
        ns['adjustments'] = {r['operation_id']: [r['video_id'], r['delta']] for r in self.records('runtime_adjustments')}
        saved = dict(namespace=ns, token=state['token'], meta={r['name']: json.loads(r['value']) for r in self.records('runtime_meta')},
                     commands=[list(r.values()) for r in self.records('runtime_commands')])
        self.loaded = copy.deepcopy(saved)
        return saved

    def records(self, table, order=None):
        rows = [dict(zip(TABLES[table][0].split(), values, strict=True)) for values in self.before[table].values()]
        return sorted(rows, key=lambda r: r[order]) if order else rows

    def changes(self, saved):
        if self.loaded is not None:
            comparable = saved | {'namespace': {k: v for k, v in saved['namespace'].items() if k != 'settings'}}
            if comparable == self.loaded:
                return None
        after = flatten(saved, self.revision)
        return after if after != self.before else None

    def write(self, after):
        # Caller holds the event lock. A revision detects stale optimistic readers.
        values = list(after['runtime_state'][()]); values[-1] = self.revision + 1
        after['runtime_state'][()] = tuple(values)
        for table, (columns, keys, _) in TABLES.items():
            columns = columns.split()
            old, new = self.before[table], after[table]
            where = 'event_id=?' + ''.join(' AND ' + k + '=?' for k in keys)
            for key in old.keys() - new.keys():
                self.sql(f'DELETE FROM {table} WHERE {where}', (self.event_id, *key))
            for key, values in new.items():
                if key not in old:
                    self.sql(f'INSERT INTO {table} (event_id,{",".join(columns)}) VALUES ({",".join("?" for _ in range(len(columns)+1))})', (self.event_id, *values))
                elif values != old[key]:
                    self.sql(f'UPDATE {table} SET {",".join(c+"=?" for c in columns)} WHERE {where}', (*values, self.event_id, *key))


def migrate_legacy(app, db, connection):
    """Resumable per-event transactions; original JSON stays as a historical backup."""
    lock = '' if app.config['SQLITE_TEST_PATH'] else ' FOR UPDATE'
    # Event lock first, same order as live writes. Never interpret broken JSON as empty state.
    identifiers = db.execute(connection, 'SELECT event_id FROM event_runtime ORDER BY event_id').fetchall()
    for identifier in identifiers:
        event_id = identifier['event_id']
        db.execute(connection, 'SELECT id FROM events WHERE id=?' + lock, (event_id,)).fetchone()
        if db.execute(connection, 'SELECT event_id FROM runtime_state WHERE event_id=?', (event_id,)).fetchone():
            connection.commit()
            continue
        legacy = db.execute(connection, 'SELECT payload FROM event_runtime WHERE event_id=?', (event_id,)).fetchone()
        saved = json.loads(legacy['payload'])
        if not isinstance(saved, dict) or not isinstance(saved.get('namespace'), dict) or not saved.get('token'):
            raise ValueError('Invalid legacy runtime for event ' + event_id)
        store = RuntimeStore(event_id, db.execute, connection)
        store.write(flatten(saved))
        connection.commit()
