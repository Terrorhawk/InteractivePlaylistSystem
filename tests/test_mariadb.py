"""Opt-in MariaDB integration. Creates a random temporary DB; never accepts a production DB name.
Set IPS_RUN_MARIADB_TESTS=1 and IPS_MARIADB_TEST_HOST/USER/PASSWORD using a test-only account.
"""
import multiprocessing
import os
import secrets
import json
import unittest
from unittest.mock import patch
import pymysql
from app import create_app
import test_app as fixtures
from test_runtime import Music
from runtime_storage import RuntimeStore, TABLES


def contender(config, environment, number, barrier, output):
    with patch.dict(os.environ, environment):
        app=create_app(config)
        client=app.test_client()
        client.get('/')
        with client.session_transaction() as session: csrf=session['csrf']
        client.post('/manage/login',data={'csrf':csrf,'username':'admin','password':'a-long-test-password'})
        client.get('/')
        with client.session_transaction() as session: csrf=session['csrf']
        barrier.wait(timeout=20)
        response=client.post('/party/api/ips/v1/manage/command',headers={'X-CSRF-Token':csrf},json={'id':'process-'+str(number),'action':'start'})
        output.put(response.status_code)


@unittest.skipUnless(os.environ.get('IPS_RUN_MARIADB_TESTS')=='1', 'MariaDB integration requires an explicitly enabled test server')
class MariaDBTests(unittest.TestCase):
    def test_120_visitors_poll_and_vote_without_lost_updates(self):
        from concurrent.futures import ThreadPoolExecutor
        from time import perf_counter

        self.client.get('/party/search?q=test')
        self.assertEqual(self.post(self.client, '/party/add', video='abcdefghijk').status_code, 200)
        clients = [self.app.test_client() for _ in range(120)]

        def visit(client):
            start = perf_counter()
            poll = client.get('/party/state')
            with client.session_transaction() as session:
                csrf = session['csrf']
            vote = client.post('/party/vote', data={'csrf': csrf, 'video': 'abcdefghijk', 'direction': '1'})
            return poll.status_code, vote.status_code, perf_counter() - start

        with ThreadPoolExecutor(max_workers=12) as executor:
            results = list(executor.map(visit, clients))
        self.assertTrue(all(poll == vote == 200 for poll, vote, _ in results))
        self.assertEqual(self.client.get('/party/state').json['queue'][0]['votes'], 121)
        durations = sorted(duration for _, _, duration in results)
        print(f'120 test visitors, 12 concurrent: poll + vote p95 {durations[113]*1000:.0f} ms on local MariaDB')

    post=fixtures.ManagementTests.post
    login=fixtures.ManagementTests.login
    event=fixtures.ManagementTests.event

    def setUp(self):
        self.name='ips_test_'+secrets.token_hex(8)
        self.connection=dict(host=os.environ['IPS_MARIADB_TEST_HOST'],port=int(os.environ.get('IPS_MARIADB_TEST_PORT','3306')),
                             user=os.environ['IPS_MARIADB_TEST_USER'],password=os.environ['IPS_MARIADB_TEST_PASSWORD'],autocommit=True)
        self.admin=pymysql.connect(**self.connection)
        self.admin.cursor().execute('CREATE DATABASE `'+self.name+'` CHARACTER SET utf8mb4')
        self.addCleanup(self.drop_database)
        self.environment=dict(IPS_DB_HOST=self.connection['host'],IPS_DB_PORT=str(self.connection['port']),
                              IPS_DB_USER=self.connection['user'],IPS_DB_PASSWORD=self.connection['password'],IPS_DB_NAME=self.name)
        self.patch=patch.dict(os.environ,self.environment);self.patch.start();self.addCleanup(self.patch.stop)
        self.config=dict(TESTING=True,SECRET_KEY='s'*32,ADMIN_URL='http://localhost/manage',ADMIN_USERNAME='admin',
                         ADMIN_PASSWORD='a-long-test-password',MUSIC_FACTORY=Music)
        self.app=create_app(self.config);self.client=self.app.test_client();self.login(self.client)
        self.post(self.client,'/manage',action='site',name='Temporary test site',domain='localhost')
        self.event(selection_delay_seconds=0)

    def drop_database(self):
        if not self.name.startswith('ips_test_') or len(self.name)!=25:raise RuntimeError('Unsafe temporary database name')
        try:self.admin.cursor().execute('DROP DATABASE `'+self.name+'`')
        finally:self.admin.close()

    def test_multi_process_selection_is_atomic(self):
        self.post(self.client,'/party/fallback',playlist='PLtest',action='add')
        token=self.client.get('/party/api/ips/v1/manage').json['pairingToken']
        event=self.client.get('/party/api/ips/v1/manage').json['eventId']
        self.client.post('/party/api/ips/v1/sync',headers={'Authorization':'Bearer '+token,'X-IPS-Event':event,'X-IPS-Player-ID':'test-player'},
                         json={'videoId':'','playbackState':'unknown','position':0,'duration':0})
        context=multiprocessing.get_context('spawn');output=context.Queue();barrier=context.Barrier(2)
        processes=[context.Process(target=contender,args=(self.config,self.environment,i,barrier,output)) for i in range(2)]
        try:
            for process in processes:process.start()
            results=[output.get(timeout=40) for _ in processes]
            for process in processes:process.join(timeout=10);self.assertEqual(process.exitcode,0)
            self.assertEqual(sorted(results),[200,409])
        finally:
            for process in processes:
                if process.is_alive():process.terminate();process.join()
            output.close()

    def test_error_rolls_back_runtime_and_restart_retains_event(self):
        self.client.get('/party/search?q=test')
        self.admin.select_db(self.name)
        query="SELECT request_key,video_id,v_votes FROM event_queue ORDER BY request_key"
        before=self.admin.cursor();before.execute(query);saved=before.fetchall()
        original=self.app.view_functions['add']
        def fail_after_mutation(slug):
            from flask import abort
            original(slug)
            abort(409, 'Injected failure after queue mutation')
        with patch.dict(self.app.view_functions, {'add':fail_after_mutation}):
            response=self.post(self.client,'/party/add',video='abcdefghijk')
        self.assertEqual(response.status_code,409)
        after=self.admin.cursor();after.execute(query);self.assertEqual(after.fetchall(),saved)
        restarted=create_app(self.config)
        self.assertEqual(restarted.test_client().get('/party/').status_code,200)

    def runtime_snapshot(self):
        db=self.app.extensions['ips_database']
        connection=db.connect()
        try:
            eid=db.execute(connection,'SELECT id FROM events').fetchone()['id']
            return RuntimeStore(eid,db.execute,connection).load()
        finally:connection.close()

    def test_existing_json_migrates_on_mariadb_and_preserves_playback(self):
        self.post(self.client,'/party/fallback',playlist='PLtest',action='add')
        self.client.get('/party/search?q=test')
        self.post(self.client,'/party/add',video='abcdefghijk')
        saved=self.runtime_snapshot()
        saved['namespace']['playlists'].append(dict(id='pltest',name='Case-sensitive playlist',tracks=[dict(id='Abcdefghijk',title='Case-sensitive video',duration=180)]))
        self.admin.select_db(self.name)
        cursor=self.admin.cursor()
        cursor.execute('SELECT id FROM events');eid=cursor.fetchone()[0]
        for table in TABLES:cursor.execute(f'DROP TABLE {table}')
        cursor.execute('ALTER DATABASE `'+self.name+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
        legacy=json.dumps(saved)
        cursor.execute('INSERT INTO event_runtime VALUES (%s,%s)',(eid,legacy))
        cursor.execute('UPDATE schema_version SET version=3')
        self.app=create_app(self.config)
        self.assertEqual(self.runtime_snapshot(),saved)
        cursor.execute('SELECT COUNT(*) FROM event_runtime');self.assertEqual(cursor.fetchone()[0],0)
        self.app=create_app(self.config)
        self.assertEqual(self.runtime_snapshot(),saved)

    def test_read_only_monitor_does_not_wait_for_event_writer_lock(self):
        self.assertEqual(self.client.get('/party/state').status_code,200)
        connection=pymysql.connect(**(self.connection|dict(database=self.name,autocommit=False)))
        try:
            cursor=connection.cursor()
            cursor.execute('SELECT id FROM events FOR UPDATE')
            # This would hit the request read timeout if polling acquired FOR UPDATE.
            self.assertEqual(self.client.get('/party/monitor/state').status_code,200)
        finally:connection.rollback();connection.close()

    def test_alpha7_schema4_import_uses_active_rows_not_stale_json(self):
        import copy
        from runtime_storage_v4 import RuntimeStore as OldStore, flatten as old_flatten, schema_statements
        self.post(self.client,'/party/fallback',playlist='PLtest',action='add')
        self.client.get('/party/search?q=test')
        self.post(self.client,'/party/add',video='abcdefghijk')
        manage=self.client.get('/party/api/ips/v1/manage').json
        headers={'Authorization':'Bearer '+manage['pairingToken'],'X-IPS-Event':manage['eventId'],'X-IPS-Player-ID':'synthetic-player'}
        self.client.post('/party/api/ips/v1/sync',headers=headers,json={'videoId':'','playbackState':'unknown'})
        self.client.get('/')
        with self.client.session_transaction() as session:csrf=session['csrf']
        command=self.client.post('/party/api/ips/v1/manage/command',headers={'X-CSRF-Token':csrf},json={'id':'synthetic-command-with-a-long-identifier','action':'start'})
        self.assertEqual(command.status_code,200)
        saved=self.runtime_snapshot()
        self.admin.select_db(self.name)
        cursor=self.admin.cursor();cursor.execute('SELECT id FROM events');eid=cursor.fetchone()[0]
        for table in TABLES:cursor.execute(f'DROP TABLE {table}')
        for sql in schema_statements(False,event_charset='utf8mb4',event_collation='utf8mb4_general_ci'):cursor.execute(sql)
        def execute(connection,sql,args=()):
            row=connection.cursor(pymysql.cursors.DictCursor);row.execute(sql.replace('?', '%s'),args);return row
        OldStore(eid,execute,self.admin).write(old_flatten(saved))
        stale=copy.deepcopy(saved);stale['namespace']['queue']=[]
        cursor.execute('INSERT INTO event_runtime VALUES (%s,%s)',(eid,json.dumps(stale)))
        cursor.execute('UPDATE schema_version SET version=4')
        self.app=create_app(self.config)
        self.assertEqual(self.runtime_snapshot(),saved)
        cursor.execute('SELECT COUNT(*) FROM event_runtime');self.assertEqual(cursor.fetchone()[0],0)
        cursor.execute('SELECT COUNT(*) FROM runtime_state');self.assertEqual(cursor.fetchone()[0],0)

    def test_stale_monitor_changes_do_not_overwrite_committed_player_state(self):
        self.client.get('/party/state')
        original=self.app.view_functions['state']
        self.admin.select_db(self.name)
        def stale(slug,monitor=False):
            from flask import g
            g.bridge.ns['visitor_offline']=True
            cursor=self.admin.cursor()
            cursor.execute('UPDATE event_playback SET revision=revision+1,v_fallback_index=17')
            return original(slug,monitor=monitor)
        with patch.dict(self.app.view_functions,{'state':stale}):
            self.assertEqual(self.client.get('/party/monitor/state').status_code,200)
        ns=self.runtime_snapshot()['namespace']
        self.assertEqual(ns['fallback_index'],17)
        self.assertFalse(ns['visitor_offline'])

    def test_poll_reads_one_snapshot_on_read_committed_server(self):
        self.client.get('/party/search?q=test')
        self.post(self.client,'/party/add',video='abcdefghijk')
        db=self.app.extensions['ips_database']
        opened=db._open
        self.admin.select_db(self.name)
        marker={'changed':False}
        class Cursor:
            def __init__(inner,raw):inner.raw=raw
            def __getattr__(inner,name):return getattr(inner.raw,name)
            def execute(inner,sql,args=()):
                if 'FROM event_queue r JOIN' in sql and not marker['changed']:
                    marker['changed']=True
                    writer=self.admin.cursor()
                    writer.execute('UPDATE event_queue SET v_votes=19')
                    writer.execute('UPDATE event_playback SET revision=revision+1')
                return inner.raw.execute(sql,args)
        def connection():
            raw=opened()
            raw.cursor().execute('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
            original=raw.cursor
            raw.cursor=lambda *a,**kw:Cursor(original(*a,**kw))
            return raw
        with patch.object(db,'_open',connection):
            response=self.client.get('/party/state')
        self.assertEqual(response.status_code,200)
        self.assertTrue(marker['changed'])
        self.assertEqual(response.json['queue'][0]['votes'],1)
        self.assertEqual(self.runtime_snapshot()['namespace']['queue'][0]['votes'],19)
