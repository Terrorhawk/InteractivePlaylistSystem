"""Migration fidelity, resumability, row deltas and optimistic read isolation."""
import copy
from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch

from app import create_app
from database import ManagedConnection
from runtime_storage import RuntimeStore, TABLES, dump
import test_runtime as fixtures


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.RuntimeTests()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.f.config.update(CLOCK=lambda:self.f.now, MUSIC_FACTORY=fixtures.Music)
        self.db = self.f.app.extensions['ips_database']
        with self.connection() as c:
            self.event_id = c.execute('SELECT id FROM events').fetchone()['id']

    def connection(self):
        c = sqlite3.connect(self.f.config['SQLITE_TEST_PATH'])
        c.row_factory = sqlite3.Row
        return closing(c)

    def snapshot(self):
        with self.connection() as c:
            return RuntimeStore(self.event_id, lambda conn, sql, args=(): conn.execute(sql, args), c).load()

    def legacy(self, saved):
        payload = json.dumps(saved, ensure_ascii=False)
        with self.connection() as c:
            for table in TABLES:
                c.execute(f'DELETE FROM {table} WHERE event_id=?', (self.event_id,))
            c.execute('INSERT INTO event_runtime VALUES (?,?)', (self.event_id, payload))
            c.execute('UPDATE schema_version SET version=3')
            c.commit()
        return payload

    def rich_legacy(self):
        self.f.post(self.f.client, '/party/fallback', playlist='PLtest', action='add')
        self.f.add()
        self.f.sync(video='', state='unknown')
        self.assertEqual(self.f.command().status_code, 200)
        saved = self.snapshot()
        ns = saved['namespace']
        original = ns['playlists'][0]
        original['note'] = {'custom': True}
        original['tracks'][0].update(artist='Artist', display_title=None, artwork=None, custom='preserved')
        ns['playlists'].append(dict(id='PLsecond', name='Second playlist', tracks=[dict(original['tracks'][0], title='Other title')]))
        ns['current_track'] = dict(id=fixtures.B, title='Current override', artist='Other artist', duration=None)
        ns['stats_data']['custom'] = {'count': 12}
        ns['stats_data']['plays'] = [dict(id=fixtures.B, title='History', time=self.f.now-5)] * 2
        ns['requests'] *= 2
        ns['votes'] *= 2
        ns['extension'] = {'future': [1, None, 'é']}
        return saved

    def test_lossless_legacy_migration_and_restart_do_not_replay(self):
        saved = self.rich_legacy()
        legacy = self.legacy(saved)
        app = create_app(self.f.config)
        self.assertEqual(self.snapshot(), saved)
        with self.connection() as c:
            self.assertEqual(c.execute('SELECT payload FROM event_runtime').fetchone()[0], legacy)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runtime_tracks').fetchone()[0], 2)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runtime_playlist_tracks').fetchone()[0], 2)
            self.assertEqual(c.execute('SELECT version FROM schema_version').fetchone()[0], 4)
        # A completed migration is not repeated over newer live data.
        create_app(self.f.config)
        self.assertEqual(self.snapshot(), saved)
        self.f.app = app
        self.f.client = app.test_client()
        response = self.f.sync()
        self.assertEqual(response.status_code, 200)
        after = self.snapshot()
        self.assertEqual(after['namespace']['queue'], [])
        self.assertEqual(len(after['namespace']['stats_data']['plays']), 3)
        self.f.sync()
        self.assertEqual(len(self.snapshot()['namespace']['stats_data']['plays']), 3)

    def test_failed_migration_rolls_back_and_can_resume(self):
        saved = self.rich_legacy()
        original = self.legacy(saved)
        write = RuntimeStore.write
        def interrupted(store, after):
            write(store, after)
            raise RuntimeError('Simulated interruption before commit')
        with patch.object(RuntimeStore, 'write', interrupted), self.assertRaises(RuntimeError):
            create_app(self.f.config)
        with self.connection() as c:
            for table in TABLES:
                self.assertEqual(c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0], 0, table)
            self.assertEqual(c.execute('SELECT payload FROM event_runtime').fetchone()[0], original)
            self.assertEqual(c.execute('SELECT version FROM schema_version').fetchone()[0], 3)
        create_app(self.f.config)
        self.assertEqual(self.snapshot(), saved)

    def test_invalid_legacy_is_not_replaced_by_an_empty_event(self):
        self.legacy(self.rich_legacy())
        with self.connection() as c:
            c.execute('UPDATE event_runtime SET payload=?', ('{broken',)); c.commit()
        with self.assertRaises(json.JSONDecodeError):
            create_app(self.f.config)
        with self.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runtime_state').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT payload FROM event_runtime').fetchone()[0], '{broken')

    def test_partial_multi_event_migration_resumes_without_crossing_event_data(self):
        saved = self.snapshot()
        self.f.event(slug='second')
        with self.connection() as c:
            ids = [r['id'] for r in c.execute('SELECT id FROM events ORDER BY id')]
            for table in TABLES: c.execute(f'DELETE FROM {table}')
            for index, eid in enumerate(ids):
                source = copy.deepcopy(saved)
                source['meta']['event'] = eid
                source['namespace']['custom_event_marker'] = eid
                c.execute('INSERT INTO event_runtime VALUES (?,?)', (eid, dump(source) if index == 0 else '{broken'))
            c.execute('UPDATE schema_version SET version=3'); c.commit()
        with self.assertRaises(json.JSONDecodeError): create_app(self.f.config)
        with self.connection() as c:
            migrated = c.execute('SELECT event_id,revision FROM runtime_state').fetchone()
            self.assertEqual(migrated['event_id'], ids[0])
            revision = migrated['revision']
            source = copy.deepcopy(saved)
            source['meta']['event'] = ids[1]
            source['namespace']['custom_event_marker'] = ids[1]
            c.execute('UPDATE event_runtime SET payload=? WHERE event_id=?', (dump(source), ids[1])); c.commit()
        create_app(self.f.config)
        with self.connection() as c:
            for eid in ids:
                state = RuntimeStore(eid, lambda conn, sql, args=(): conn.execute(sql, args), c).load()
                self.assertEqual(state['namespace']['custom_event_marker'], eid)
                self.assertEqual(state['meta']['event'], eid)
            self.assertEqual(c.execute('SELECT revision FROM runtime_state WHERE event_id=?', (ids[0],)).fetchone()[0], revision)

    def test_normal_polls_do_not_write_or_take_event_write_lock(self):
        self.f.post(self.f.client, '/party/fallback', playlist='PLtest', action='add')
        self.f.client.get('/party/state')
        before = self.snapshot()
        sql = []
        original = self.db._open
        def observed():
            connection=original(); connection.set_trace_callback(sql.append); return connection
        with patch.object(self.db, '_open', observed), patch('runtime_storage.flatten', side_effect=AssertionError('No serialization on unchanged polls')):
            for endpoint in ['/party/state', '/party/api/modern', '/party/monitor/state'] * 3:
                self.assertEqual(self.f.client.get(endpoint).status_code, 200)
        self.assertFalse(any(s.upper().startswith(('INSERT', 'UPDATE', 'DELETE', 'BEGIN IMMEDIATE')) or 'FOR UPDATE' in s.upper() for s in sql), sql)
        self.assertFalse(any('event_runtime' in s for s in sql))
        self.assertEqual(self.snapshot(), before)

    def test_vote_updates_only_its_request_and_new_vote_record(self):
        self.f.add(); self.f.add(fixtures.B)
        guest = self.f.app.test_client()
        guest.get('/party/')
        with guest.session_transaction() as session: csrf = session['csrf']
        writes = []
        original = self.db._open
        def observed():
            connection=original()
            connection.set_trace_callback(lambda s:writes.append(s) if s.upper().startswith(('INSERT','UPDATE','DELETE')) else None)
            return connection
        with patch.object(self.db, '_open', observed):
            response = guest.post('/party/vote', data=dict(csrf=csrf, video=fixtures.A, direction='1'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(writes), 3, writes)  # state revision, one queue row, one vote
        self.assertEqual(sum('UPDATE runtime_queue ' in s for s in writes), 1)
        self.assertEqual(sum('INSERT INTO runtime_votes ' in s for s in writes), 1)
        self.assertFalse(any('runtime_tracks ' in s or 'event_runtime ' in s for s in writes))

    def test_stale_poll_cannot_overwrite_a_newer_writer(self):
        original_view = self.f.app.view_functions['state']
        original_rollback = ManagedConnection.rollback
        marker = {'changed': False, 'inject': False}
        def stale(slug, monitor=False):
            from flask import g
            g.bridge.ns['visitor_offline'] = True
            marker['inject'] = True
            return original_view(slug, monitor=monitor)
        def concurrent(connection):
            result = original_rollback(connection)
            if marker['inject'] and not marker['changed']:
                marker['changed'] = True
                with self.connection() as c:
                    c.execute('UPDATE runtime_state SET revision=revision+1,fallback_index=17 WHERE event_id=?', (self.event_id,))
                    c.commit()
            return result
        with patch.dict(self.f.app.view_functions, {'state': stale}), patch.object(ManagedConnection, 'rollback', concurrent):
            self.assertEqual(self.f.client.get('/party/monitor/state').status_code, 200)
        ns = self.snapshot()['namespace']
        self.assertTrue(marker['changed'])
        self.assertFalse(ns['visitor_offline'])
        self.assertEqual(ns['fallback_index'], 17)

    def test_event_delete_cascades_all_relational_rows(self):
        self.f.post(self.f.client, '/party/fallback', playlist='PLtest', action='add')
        self.f.add()
        response = self.f.post(self.f.client, '/manage', action='event_delete', target=self.event_id, confirm='yes')
        self.assertEqual(response.status_code, 302)
        with self.connection() as c:
            for table in TABLES:
                self.assertEqual(c.execute(f'SELECT COUNT(*) FROM {table} WHERE event_id=?', (self.event_id,)).fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
