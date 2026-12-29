"""Bounded runtime reads and typed-column migration, using synthetic data only."""
from contextlib import contextmanager
import copy
import json
import unittest
from unittest.mock import patch

from app import create_app
from runtime_storage import TABLES, RuntimeStore
from runtime_storage_v4 import TABLES as OLD_TABLES, RuntimeStore as OldStore, flatten as old_flatten, schema_statements as old_schema
import test_runtime_storage as storage_fixtures
import test_runtime as fixtures


class LoadingTests(unittest.TestCase):
    setUp=storage_fixtures.StorageTests.setUp
    connection=storage_fixtures.StorageTests.connection
    snapshot=storage_fixtures.StorageTests.snapshot
    rich_legacy=storage_fixtures.StorageTests.rich_legacy

    @contextmanager
    def trace(self):
        statements=[];original=self.db._open
        def opened():
            connection=original();connection.set_trace_callback(statements.append);return connection
        with patch.object(self.db,'_open',opened):yield statements

    def large_playlist(self):
        class Music(fixtures.Music):
            def get_playlist(self,*args,**kwargs):
                return dict(title='Synthetic 500-track playlist',tracks=[dict(videoId=f'{i:011d}',title=f'Track {i}',duration_seconds=180,artists=[{'name':'Synthetic artist'}]) for i in range(500)])
        self.f.app.config['MUSIC_FACTORY']=Music
        self.assertEqual(self.f.post(self.f.client,'/party/fallback',playlist='PLsynthetic',action='add').status_code,200)

    def test_monitor_reads_only_bounded_preview_not_collections(self):
        self.large_playlist()
        self.f.client.get('/party/monitor/state')
        with self.trace() as sql:
            response=self.f.client.get('/party/monitor/state')
        self.assertEqual(response.status_code,200)
        for table in ('event_playlist_items','event_playlists','event_catalogue','event_history','event_requests','event_votes','event_adjustments'):
            self.assertFalse(any('FROM '+table in q for q in sql),table)
        members=[q for q in sql if q.startswith('SELECT r.') and 'FROM event_fallback ' in q]
        self.assertEqual(len(members), 1)
        self.assertIn(f"LIMIT {len(response.json['fallback'])} OFFSET 0", members[0])
        self.assertEqual(len([q for q in sql if 'FROM event_meta WHERE' in q]), 1)
        self.assertFalse(any(q.startswith(('INSERT','UPDATE','DELETE')) for q in sql))

    def test_sync_with_current_config_version_does_not_read_fallback_members(self):
        self.large_playlist()
        first=self.f.sync(video='',state='unknown')
        self.assertEqual(first.status_code,200)
        version=first.json['config']['version']
        with self.trace() as sql:response=self.f.sync(video='',state='unknown',configVersion=version)
        self.assertEqual(response.status_code,200)
        self.assertNotIn('tracks',response.json['config'])
        self.assertFalse(any('FROM event_fallback ' in q or 'FROM event_fallback\n' in q for q in sql))
        self.assertFalse(any('FROM event_playlist_items ' in q for q in sql))
        event_query = next(q for q in sql if 'FROM events WHERE site_id=' in q)
        self.assertNotIn(',settings', event_query)

    def test_completed_schema_skips_migration_and_backfill_on_restart(self):
        with patch('database.migrate_legacy', side_effect=AssertionError('Repeated runtime migration')), \
             patch('device_records.migrate', side_effect=AssertionError('Repeated device backfill')), \
             patch('event_rule_records.migrate', side_effect=AssertionError('Repeated settings backfill')):
            app = create_app(self.f.config)
        self.assertEqual(app.test_client().get('/party/state').status_code, 200)

    def test_preview_wraps_at_end_without_scanning_entire_list(self):
        self.large_playlist()
        old_order = self.snapshot()['namespace']['fallback_tracks']
        with self.connection() as connection:
            connection.execute('UPDATE event_playback SET v_fallback_index=499')
            connection.commit()
        with self.trace() as sql:
            response = self.f.client.get('/party/state')
        self.assertEqual([entry['id'] for entry in response.json['fallback']],
                         [entry['id'] for entry in [old_order[-1], *old_order[:2]]])
        queries = [q for q in sql if q.startswith('SELECT r.') and 'FROM event_fallback ' in q]
        self.assertEqual(len(queries), 2)
        self.assertEqual(response.json['fallbackCount'], 500)
        self.assertEqual(response.json['fallbackDuration'], 90000)

    def test_changing_fallback_duration_updates_preview_and_player_config(self):
        from configuration import RULES

        self.large_playlist()
        first = self.f.sync(video='', state='unknown').json['config']
        self.assertEqual(len(first['tracks']), 500)
        with self.connection() as connection:
            revision = connection.execute('SELECT revision FROM events').fetchone()[0]
        rules = {key: rule[1] for key, rule in RULES.items()}
        rules['fallback_max_minutes'] = 1
        response = self.f.post(self.f.client, '/party/settings', name='Testevent', revision=revision, **rules)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.f.client.get('/party/monitor/state').json['fallback'], [])
        updated = self.f.sync(video='', state='unknown', configVersion=first['version']).json['config']
        self.assertNotEqual(first['version'], updated['version'])
        self.assertEqual(updated['tracks'], [])

    def test_search_and_request_use_indexed_counts_and_per_video_lookups(self):
        with self.trace() as sql:response=self.f.client.get('/party/search?q=synthetic')
        self.assertEqual(response.status_code,200)
        catalogue=[q for q in sql if q.startswith('SELECT r.') and 'FROM event_catalogue ' in q]
        self.assertTrue(catalogue)
        self.assertTrue(all('r.video_id=' in q for q in catalogue))
        with self.trace() as sql:response=self.f.add()
        self.assertEqual(response.status_code,200)
        self.assertTrue(any('COUNT(*) AS used FROM event_requests' in q and 'v_visitor=' in q for q in sql))
        history=[q for q in sql if q.startswith('SELECT') and 'FROM event_history' in q]
        self.assertTrue(all('MAX(' in q and 'v_id=' in q for q in history))
        votes=[q for q in sql if q.startswith('SELECT') and 'FROM event_votes' in q]
        self.assertTrue(all('v_visitor=' in q or 'record_id=' in q or 'MAX(position)' in q for q in votes))

    def seed_v4(self,saved):
        with self.connection() as c:
            for table in TABLES:c.execute(f'DELETE FROM {table}')
            for statement in old_schema(True):c.execute(statement)
            old=OldStore(self.event_id,lambda conn,sql,args=():conn.execute(sql,args),c)
            old.write(old_flatten(saved))
            stale=copy.deepcopy(saved);stale['namespace']['queue']=[]
            c.execute('INSERT INTO event_runtime VALUES (?,?)',(self.event_id,json.dumps(stale)))
            c.execute('UPDATE schema_version SET version=4');c.commit()

    def test_v4_state_wins_over_stale_large_json_then_old_rows_are_removed(self):
        saved=self.rich_legacy();self.seed_v4(saved)
        app=create_app(self.f.config)
        result=self.snapshot()
        self.assertEqual(result,saved)
        with self.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM event_runtime').fetchone()[0],0)
            for table in OLD_TABLES:self.assertEqual(c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],0,table)
            self.assertEqual(c.execute('SELECT version FROM schema_version').fetchone()[0],5)
            current=c.execute('SELECT * FROM event_current').fetchone()
            self.assertIsNone(current['extension'])
            self.assertEqual(current['v_artist'],'Other artist')
        self.assertEqual(app.test_client().get('/party/').status_code,200)

    def test_failed_comparison_preserves_all_original_runtime_sources(self):
        saved=self.rich_legacy();self.seed_v4(saved)
        original=RuntimeStore.materialize
        def corrupted(store):
            value=original(store);value['namespace']['visitor_offline']=not value['namespace']['visitor_offline'];return value
        with patch.object(RuntimeStore,'materialize',corrupted),self.assertRaises(ValueError):create_app(self.f.config)
        with self.connection() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM runtime_state').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM event_runtime').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM event_playback').fetchone()[0],0)
        create_app(self.f.config)
        self.assertEqual(self.snapshot(),saved)

    def test_device_metadata_jobs_and_event_rules_are_typed_columns(self):
        device_id='a'*32
        response=self.f.client.post('/api/monitor/v1/enroll',json=dict(id=device_id,name='Synthetic display'))
        self.assertEqual(response.status_code,201)
        headers={'Authorization':'Bearer '+response.json['secret']}
        self.assertEqual(self.f.client.post('/api/monitor/v1/'+device_id+'/heartbeat',headers=headers,json=dict(hostname='synthetic',ip='192.0.2.10',model='Pi 2')).status_code,200)
        self.assertEqual(self.f.post(self.f.client,'/manage',action='monitor_command',target=device_id,command='reboot').status_code,302)
        with self.connection() as c:
            row=c.execute('SELECT * FROM monitor_devices WHERE id=?',(device_id,)).fetchone()
            self.assertEqual(row['metadata'],'');self.assertIsNone(row['pending_command']);self.assertIsNone(row['action_status'])
            self.assertEqual(row['device_info_v_ip'],'192.0.2.10')
            self.assertEqual(row['device_action_v_state'],'queued')
            self.assertEqual(row['device_pending_v_type'],'reboot')
            rule=c.execute('SELECT * FROM events').fetchone()
            self.assertNotIn('request_limit',json.loads(rule['settings']))
            self.assertEqual(rule['rule_storage_version'],5)
            self.assertGreater(rule['rule_request_limit'],0)
        delivered=self.f.client.post('/api/monitor/v1/'+device_id+'/heartbeat',headers=headers,json={})
        self.assertEqual(delivered.json['command']['type'],'reboot')
