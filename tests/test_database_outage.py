"""Deterministic connection-loss tests; never stop a real database."""
import json
import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch
import pymysql
import test_runtime as fixtures
from app import create_app
from database import Database, DatabaseUnavailable, temporary_database_error


class FaultCursor:
    def __init__(self,raw,owner):self.raw,self.owner=raw,owner
    def __getattr__(self,name):return getattr(self.raw,name)
    def execute(self,sql,args=()):
        if self.owner.fail_sql and self.owner.fail_sql in sql:raise pymysql.OperationalError(2013,'sensitive database detail')
        return self.raw.execute(sql,args)


class FaultConnection:
    def __init__(self,raw,fail_sql=None,fail_commit=False,fail_cleanup=False):
        self.raw,self.fail_sql,self.fail_commit,self.fail_cleanup=raw,fail_sql,fail_commit,fail_cleanup
        self.rollbacks=0;self.commits=0
    def cursor(self):return FaultCursor(self.raw.cursor(),self)
    def commit(self):
        self.commits+=1
        if self.fail_commit:raise pymysql.OperationalError(2006,'sensitive connection lost')
        return self.raw.commit()
    def rollback(self):
        self.rollbacks+=1
        self.raw.rollback()
        if self.fail_cleanup and self.rollbacks>1:raise pymysql.InterfaceError(0,'closed')
    def close(self):
        self.raw.close()
        if self.fail_cleanup:raise pymysql.InterfaceError(0,'closed')


class DatabaseOutageTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.RuntimeTests();self.f.setUp();self.addCleanup(self.f.tearDown)
        self.db=self.f.app.extensions['ips_database']
    def payload(self):
        with closing(sqlite3.connect(self.f.config['SQLITE_TEST_PATH'])) as connection:
            connection.row_factory=sqlite3.Row
            from runtime_storage import RuntimeStore, dump
            eid=connection.execute('SELECT id FROM events').fetchone()['id']
            return dump(RuntimeStore(eid,lambda c,s,a=():c.execute(s,a),connection).load())

    def test_outage_html_json_backoff_liveness_and_automatic_recovery(self):
        with patch('database.time.monotonic',return_value=100) as clock, patch.object(self.db,'_open',side_effect=pymysql.OperationalError(2003,'secret-host secret-password')) as opened:
            response=self.f.client.get('/party/music')
            self.assertEqual(response.status_code,503);self.assertEqual(response.headers['Retry-After'],'5')
            html=response.get_data(as_text=True)
            self.assertIn('Database tijdelijk niet bereikbaar',html)
            self.assertIn('location.replace("/party/music")',html)
            self.assertNotIn('secret-password',html)
            for path in ['/party/monitor/state','/party/api/modern','/health','/manage/screens-state']:
                status=self.f.client.get(path)
                self.assertEqual(status.status_code,503)
                self.assertEqual(status.json['code'],'database_unavailable')
                self.assertNotIn('offline',status.json)
            self.assertEqual(opened.call_count,1)
            self.assertEqual(self.f.client.get('/health/live').status_code,200)
            self.assertEqual(self.f.client.get('/api/monitor/v1/time').status_code,200)
            self.assertEqual(self.f.client.get('/api/monitor/v1/software/version').status_code,200)
            self.assertEqual(opened.call_count,1)
        with patch('database.time.monotonic',return_value=106):
            self.assertEqual(self.f.client.get('/party/music').status_code,200)
            self.assertFalse(self.db.outage)
            self.assertEqual(self.f.client.get('/health').json['status'],'ok')

    def test_restart_during_outage_does_not_prevent_app_from_starting(self):
        with patch('database.time.monotonic',return_value=100), patch.object(Database,'_open',side_effect=pymysql.OperationalError(2003,'down')):
            app=create_app(self.f.config);client=app.test_client()
            self.assertFalse(app.extensions['ips_database'].ready)
            self.assertEqual(client.get('/health/live').status_code,200)
            self.assertEqual(client.get('/health').status_code,503)
        with patch('database.time.monotonic',return_value=106):
            self.assertEqual(client.get('/health').status_code,200)
            self.assertTrue(app.extensions['ips_database'].ready)
            self.assertEqual(client.get('/party/').status_code,200)

    def test_lost_query_returns_503_and_retains_runtime(self):
        before=self.payload();original=self.db._open
        with patch.object(self.db,'_open',side_effect=lambda:FaultConnection(original(),fail_sql='FROM event_playback')):
            response=self.f.client.get('/party/monitor/state')
            self.assertEqual(response.status_code,503)
            self.assertEqual(response.json['code'],'database_unavailable')
        self.assertEqual(self.payload(),before)

    def test_lost_runtime_write_and_commit_never_return_success_or_replay(self):
        original=self.db._open
        for mode in ('write','commit'):
            self.db.healthy();before=self.payload();connections=[]
            def opened():
                connection=FaultConnection(original(),fail_sql='UPDATE event_playback' if mode=='write' else None,fail_commit=mode=='commit',fail_cleanup=True)
                connections.append(connection);return connection
            original_view=self.f.app.view_functions['state']
            def changed(slug,monitor=False):
                from flask import g
                g.bridge.ns['visitor_offline']=True
                return original_view(slug,monitor=monitor)
            with self.subTest(mode=mode),patch.object(self.db,'_open',side_effect=opened),patch.dict(self.f.app.view_functions,{'state':changed}):
                response=self.f.client.get('/party/monitor/state')
                self.assertEqual(response.status_code,503)
                self.assertEqual(response.json['code'],'database_unavailable')
            self.assertEqual(len(connections),1)
            self.assertLessEqual(connections[0].commits,1)
            self.assertEqual(self.payload(),before)

    def test_post_outage_page_recovers_to_get_without_resubmitting_action(self):
        with patch.object(self.db,'_open',side_effect=pymysql.OperationalError(2003,'down')):
            response=self.f.client.post('/party/add',data={'video':'abcdefghijk'},headers={'Referer':'http://localhost/party/music'})
            self.assertEqual(response.status_code,503)
            html=response.get_data(as_text=True)
            self.assertIn('Je laatste actie is niet bevestigd',html)
            self.assertIn('location.replace("/party/music")',html)
            self.assertNotIn('location.reload',html)

    def test_credential_and_sql_errors_are_not_disguised_as_temporary_outages(self):
        self.assertFalse(temporary_database_error(pymysql.OperationalError(1045,'access denied')))
        self.assertFalse(temporary_database_error(pymysql.ProgrammingError(1064,'syntax')))
        with patch.object(Database,'_open',side_effect=pymysql.OperationalError(1045,'denied')):
            with self.assertRaises(pymysql.OperationalError):create_app(self.f.config)
