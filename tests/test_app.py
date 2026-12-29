import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app, RULES


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config = dict(TESTING=True, SECRET_KEY='s'*32, ADMIN_URL='http://localhost/manage',
                           ADMIN_USERNAME='admin', ADMIN_PASSWORD='a-long-test-password',
                           SQLITE_TEST_PATH=str(Path(self.temp.name)/'test.sqlite3'))
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.login(self.client)
        self.post(self.client, '/manage', action='site', name='Site A', domain='localhost')

    def tearDown(self):
        self.temp.cleanup()

    def post(self, client, path, host='localhost', **data):
        client.get('/', base_url='http://'+host)
        with client.session_transaction(base_url='http://'+host) as s:
            csrf = s['csrf']
        return client.post(path, base_url='http://'+host, data=dict(csrf=csrf, **data))

    def login(self, client, username='admin', password='a-long-test-password', host='localhost', path='/manage/login'):
        return self.post(client, path, host=host, username=username, password=password)

    def event(self, slug='party', **overrides):
        data = {k:v[1] for k,v in RULES.items()}
        data.update(name='Testevent', confirm='yes')
        data.update(overrides)
        return self.post(self.client, '/'+slug+'/admin', **data)

    def test_explicit_creation_and_defaults(self):
        self.assertEqual(self.client.get('/missing/').status_code, 404)
        self.assertEqual(self.client.get('/party/settings').status_code, 200)
        self.assertEqual(self.client.get('/party/').status_code, 404)
        self.assertEqual(self.event().status_code, 302)
        self.assertIn(b'Testevent', self.client.get('/party/').data)

    def test_csrf_required(self):
        self.assertEqual(self.client.post('/party/admin', data={}).status_code, 403)

    def test_unknown_host_rejected(self):
        self.assertEqual(self.client.get('/', base_url='http://unregistered.test').status_code, 404)

    def test_monitor_device_enrollment_auth_and_assignment(self):
        import re
        self.event()
        device_id = 'a' * 32
        enrolled = self.client.post('/api/monitor/v1/enroll', json={'id': device_id, 'name': 'Venue display'})
        self.assertEqual(enrolled.status_code, 201)
        secret = enrolled.json['secret']
        self.assertEqual(self.client.post('/api/monitor/v1/enroll', json={'id': device_id}).status_code, 409)
        self.assertEqual(self.client.get(f'/api/monitor/v1/{device_id}/config').status_code, 401)
        self.assertEqual(self.client.get(f'/api/monitor/v1/{device_id}/config', headers={'Authorization':'Bearer '+secret}).json['event'], None)
        import sqlite3
        db = sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        event_id = db.execute("SELECT id FROM events WHERE slug='party'").fetchone()[0]
        db.close()
        self.post(self.client, '/manage', action='monitor_assign', target=device_id, event_id=event_id, name='Venue display')
        response = self.client.get(f'/api/monitor/v1/{device_id}/config', headers={'Authorization':'Bearer '+secret})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['event']['url'], 'http://localhost/party/monitor')
        self.assertEqual(self.client.get(f'/api/monitor/v1/{device_id}/config', headers={'Authorization':'Bearer wrong'}).status_code, 401)
        tile = self.client.get('/manage?tab=screens')
        self.assertEqual(tile.status_code, 200)
        self.assertIn(b'Venue display', tile.data)

    def test_enrollment_retry_requires_same_secret(self):
        import secrets
        device = 'e'*32
        secret = secrets.token_urlsafe(32)
        payload = dict(id=device, enrollment_secret=secret)
        first = self.client.post('/api/monitor/v1/enroll', json=payload)
        self.assertEqual(first.status_code, 201)
        retry = self.client.post('/api/monitor/v1/enroll', json=payload)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json['secret'], secret)
        self.assertEqual(self.client.post('/api/monitor/v1/enroll', json=dict(id=device, enrollment_secret=secrets.token_urlsafe(32))).status_code, 409)
        self.assertEqual(self.client.post('/api/monitor/v1/enroll', json=dict(id=device)).status_code, 409)

    def test_monitor_software_bundle(self):
        from release_info import VERSION
        self.assertEqual(self.client.get('/api/monitor/v1/software/version').json['version'], VERSION)
        for name in ['agent.py', 'launcher.py', 'setup.html', 'install.sh', 'update.sh']:
            response = self.client.get('/api/monitor/v1/software/'+name)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data)
            if name.endswith('.sh'):
                self.assertNotIn(b'\r\n', response.data)
            response.close()
        for name in ['app.py', '.env', 'ips-pi.zip']:
            self.assertEqual(self.client.get('/api/monitor/v1/software/'+name).status_code, 404)

    def test_monitor_action_lifecycle_and_live_fragment(self):
        device = 'c'*32
        enrolled = self.client.post('/api/monitor/v1/enroll', json={'id':device,'name':'Status screen'}).json
        headers = {'Authorization':'Bearer '+enrolled['secret']}
        self.assertEqual(self.app.test_client().get('/manage/screens-state').status_code, 403)
        fragment = self.client.get('/manage/screens-state')
        self.assertEqual(fragment.status_code, 200)
        self.assertIn(b'Status screen', fragment.data)
        self.assertEqual(fragment.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.post(self.client, '/manage', action='monitor_command', target=device, command='os_update').status_code, 302)
        self.assertEqual(self.post(self.client, '/manage', action='monitor_command', target=device, command='reboot').status_code, 409)
        received = self.client.post('/api/monitor/v1/'+device+'/heartbeat', headers=headers, json={}).json['command']
        self.assertEqual(received['type'], 'os_update')
        self.assertIn(b'Verzonden', self.client.get('/manage/screens-state').data)
        path = '/api/monitor/v1/'+device+'/command-result'
        self.assertEqual(self.client.post(path, headers=headers, json={'id':'wrong','state':'succeeded'}).status_code, 409)
        self.assertEqual(self.client.post(path, headers=headers, json={'id':received['id'],'state':'running','message':'OS-upgrade bezig. Dit kan enige tijd duren.'}).status_code, 200)
        self.assertIsNone(self.client.post('/api/monitor/v1/'+device+'/heartbeat', headers=headers, json={}).json['command'])
        self.assertIn(b'Bezig', self.client.get('/manage/screens-state').data)
        self.assertEqual(self.client.post(path, headers=headers, json={'id':received['id'],'state':'succeeded','message':'OS-upgrade klaar; herstart ingepland over één minuut.'}).status_code, 200)
        self.assertIn(b'Geslaagd', self.client.get('/manage/screens-state').data)
        self.assertEqual(self.post(self.client, '/manage', action='monitor_command', target=device, command='reboot').status_code, 302)
        second = self.client.post('/api/monitor/v1/'+device+'/heartbeat', headers=headers, json={}).json['command']
        self.assertNotEqual(second['id'], received['id'])
        self.assertEqual(self.client.post(path, headers=headers, json={'id':received['id'],'state':'failed'}).status_code, 409)
        self.client.post(path, headers=headers, json={'ok':True})
        self.assertIn(b'Uitvoering niet bevestigd', self.client.get('/manage/screens-state').data)

    def test_monitor_shutdown_requires_confirmation_and_is_delivered(self):
        device='f'*32
        enrolled=self.client.post('/api/monitor/v1/enroll',json={'id':device}).json
        headers={'Authorization':'Bearer '+enrolled['secret']}
        heartbeat='/api/monitor/v1/'+device+'/heartbeat'
        self.assertEqual(self.post(self.client,'/manage',action='monitor_command',target=device,command='shutdown').status_code,400)
        self.assertIsNone(self.client.post(heartbeat,headers=headers,json={}).json['command'])
        guest=self.app.test_client();self.post(guest,'/manage',action='monitor_command',target=device,command='shutdown',confirm_shutdown='yes')
        self.assertIsNone(self.client.post(heartbeat,headers=headers,json={}).json['command'])
        self.assertEqual(self.post(self.client,'/manage',action='monitor_command',target=device,command='shutdown',confirm_shutdown='yes').status_code,302)
        command=self.client.post(heartbeat,headers=headers,json={}).json['command']
        self.assertEqual(command['type'],'shutdown')
        result=self.client.post('/api/monitor/v1/'+device+'/command-result',headers=headers,json={'id':command['id'],'state':'succeeded','message':'Uitschakelen ingepland over 15 seconden.'})
        self.assertEqual(result.status_code,200)
        self.assertIn(b'Uitschakelen ingepland over 15 seconden.',self.client.get('/manage/screens-state').data)

    def test_old_software_update_confirmed_by_version(self):
        from release_info import VERSION
        device = 'd'*32
        enrolled = self.client.post('/api/monitor/v1/enroll', json={'id':device}).json
        headers = {'Authorization':'Bearer '+enrolled['secret']}
        heartbeat = '/api/monitor/v1/'+device+'/heartbeat'
        self.client.post(heartbeat, headers=headers, json={'monitor_version':'0.2.17-alpha2'})
        self.post(self.client, '/manage', action='monitor_command', target=device, command='software_update')
        self.client.post('/api/monitor/v1/'+device+'/command-result', headers=headers, json={'ok':True})
        self.client.post(heartbeat, headers=headers, json={'monitor_version':'0.2.17-alpha2'})
        self.assertIn(b'Uitvoering niet bevestigd', self.client.get('/manage/screens-state').data)
        self.client.post(heartbeat, headers=headers, json={'monitor_version':VERSION})
        self.assertIn(b'Geslaagd', self.client.get('/manage/screens-state').data)
        # A same-version reinstall cannot be confirmed by an unchanged version alone.
        self.post(self.client, '/manage', action='monitor_command', target=device, command='software_update')
        self.client.post('/api/monitor/v1/'+device+'/command-result', headers=headers, json={'ok':True})
        self.client.post(heartbeat, headers=headers, json={'monitor_version':VERSION})
        self.assertIn(b'Uitvoering niet bevestigd', self.client.get('/manage/screens-state').data)
        # Existing alpha1 records have no stored target or previous version.
        import sqlite3, json
        db=sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        db.execute('UPDATE schema_version SET version=4')
        db.execute('UPDATE monitor_devices SET device_storage_version=0,action_status=? WHERE id=?',
                   (json.dumps(dict(type='software_update',state='legacy')),device));db.commit();db.close()
        create_app(self.config)
        self.client.post(heartbeat, headers=headers, json={'monitor_version':'0.2.18-alpha1'})
        self.assertIn(b'Geslaagd', self.client.get('/manage/screens-state').data)

    def test_remove_monitor_device(self):
        device='e'*32
        enrolled=self.client.post('/api/monitor/v1/enroll', json={'id':device,'name':'Disposable screen'}).json
        headers={'Authorization':'Bearer '+enrolled['secret']}
        self.assertIn(b'Apparaat verwijderen', self.client.get('/manage?tab=screens').data)
        self.assertEqual(self.post(self.client, '/manage', action='monitor_delete', target=device).status_code, 400)
        self.assertEqual(self.client.post('/manage', data={'action':'monitor_delete','target':device,'confirm':'yes'}).status_code, 403)
        self.assertEqual(self.post(self.client, '/manage', action='monitor_delete', target=device, confirm='yes').status_code, 302)
        self.assertNotIn(b'Disposable screen', self.client.get('/manage/screens-state').data)
        self.assertEqual(self.client.get('/api/monitor/v1/'+device+'/config', headers=headers).status_code, 401)

    def test_monitor_time_is_public_and_uncached(self):
        import time
        before=time.time()*1000
        response=self.app.test_client().get('/api/monitor/v1/time')
        self.assertEqual(response.status_code,200)
        self.assertGreaterEqual(response.json['serverTime'],before)
        self.assertLessEqual(response.json['serverTime'],time.time()*1000)
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_reserved_slug(self):
        self.assertEqual(self.event('api').status_code, 400)

    def test_ranges(self):
        for key in RULES:
            self.assertEqual(self.event(**{key:-1}).status_code, 400)

    def test_confirmation(self):
        self.assertEqual(self.event(confirm='no').status_code, 400)

    def test_revision_conflict(self):
        self.event()
        self.assertEqual(self.event(revision='1').status_code, 302)
        self.assertEqual(self.event(revision='1').status_code, 409)

    def test_unassigned_user_no_access(self):
        self.event()
        self.post(self.client, '/manage', action='user', username='visitor', password='visitor-password-long')
        visitor = self.app.test_client()
        self.login(visitor, 'visitor', 'visitor-password-long')
        self.assertEqual(visitor.get('/party/settings').status_code, 403)
        self.assertEqual(visitor.get('/manage').status_code, 403)

    def test_settings_and_bootstrap_survive_restart(self):
        self.event(request_limit=24)
        app = create_app({**self.config, 'ADMIN_PASSWORD':'changed-environment-password'})
        client = app.test_client()
        self.assertEqual(self.login(client).status_code, 302)
        self.assertIn(b'value="24"', client.get('/party/settings').data)

    def test_cross_event_permissions(self):
        import sqlite3
        self.event('first')
        self.event('second')
        self.post(self.client, '/manage', action='user', username='limited', password='limited-password-long')
        with sqlite3.connect(self.config['SQLITE_TEST_PATH']) as db:
            uid = db.execute("SELECT id FROM users WHERE username='limited'").fetchone()[0]
            eid = db.execute("SELECT id FROM events WHERE slug='first'").fetchone()[0]
        db.close()
        self.post(self.client, '/manage', action='grant', user=uid, scope=eid, role='event')
        client = self.app.test_client()
        self.login(client, 'limited', 'limited-password-long')
        self.assertEqual(client.get('/first/settings').status_code, 200)
        self.assertEqual(client.get('/second/admin').status_code, 403)
        self.assertEqual(client.get('/new/admin').status_code, 403)

    def test_same_slug_on_two_sites(self):
        self.event('party')
        self.post(self.client, '/manage', action='site', name='Site B', domain='second.test')
        self.assertEqual(self.client.get('/party/', base_url='http://second.test').status_code, 404)
        # Independent login cookie on the other hostname.
        self.login(self.client, host='second.test', path='/party/login')
        data = {k:v[1] for k,v in RULES.items()}
        self.assertEqual(self.post(self.client, '/party/admin', host='second.test', name='Andere site', confirm='yes', **data).status_code, 302)
        self.assertIn(b'Andere site', self.client.get('/party/', base_url='http://second.test').data)
        self.assertIn(b'Testevent', self.client.get('/party/').data)


if __name__ == '__main__':
    unittest.main()
