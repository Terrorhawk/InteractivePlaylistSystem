import base64
import io
import json
import unittest
from unittest.mock import patch
import test_runtime as fixtures
from contextlib import closing
from narrowcasting import monitor_announcement, image_url, image_type

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0c8AAAAASUVORK5CYII=')

class AnnouncementTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.RuntimeTests();self.f.setUp();self.addCleanup(self.f.tearDown)
    def revision(self):
        from flask import g
        with self.f.app.test_request_context():
            import sqlite3
            with closing(sqlite3.connect(self.f.config['SQLITE_TEST_PATH'])) as db:
                return db.execute("SELECT revision FROM events WHERE slug='party'").fetchone()[0]
    def post(self,**data):
        data.setdefault('revision',self.revision())
        return self.f.post(self.f.client,'/party/messages',**data)
    def config(self):
        import sqlite3
        with closing(sqlite3.connect(self.f.config['SQLITE_TEST_PATH'])) as db:
            return json.loads(db.execute("SELECT settings FROM events WHERE slug='party'").fetchone()[0])
    def save(self,**data):
        return self.post(action='save_message',title='House rules',body='No smoking\n\n<b>Inside</b>',enabled='yes',**data)

    def test_schedule_rotation_and_monitor_payload(self):
        self.assertEqual(self.save().status_code,302)
        self.assertEqual(self.save(image_url='https://example.com/image.png').status_code,302)
        self.assertEqual(self.post(action='schedule',enabled='yes',interval=1,duration=10,live='yes').status_code,302)
        initial=self.f.client.get('/party/monitor/state').json['announcement']
        self.assertEqual(initial['start'],(self.f.now+60)*1000)
        self.assertIn('<br><br><b>',initial['message']['html'])
        self.assertNotIn('messages',initial)
        self.assertNotIn('announcement',self.f.client.get('/party/state').json)
        self.f.now+=60
        self.assertEqual(self.f.client.get('/party/monitor/state').json['announcement']['message']['id'],initial['message']['id'])
        self.f.now+=10
        next_one=self.f.client.get('/party/monitor/state').json['announcement']
        self.assertNotEqual(next_one['message']['id'],initial['message']['id'])
        self.assertEqual(next_one['start'],initial['start']+60000)
        self.assertEqual(self.f.client.get('/party/monitor/state').json['announcement'],next_one)

    def test_test_mode_stop_and_offline(self):
        self.save();identifier=self.config()['narrowcast']['messages'][0]['id']
        self.post(action='test_message',id=identifier)
        packet=self.f.client.get('/party/monitor/state').json['announcement']
        self.assertTrue(packet['test']);self.assertTrue(packet['offline']);self.assertTrue(packet['live'])
        self.f.post(self.f.client,'/party/control',action='offline')
        self.assertTrue(self.f.client.get('/party/monitor/state').json['announcement']['test'])
        self.post(action='test_stop');self.assertIsNone(self.f.client.get('/party/monitor/state').json['announcement'])

    def test_upload_cache_scope_replace_and_delete(self):
        self.assertEqual(self.save(image_file=(io.BytesIO(PNG),'photo.png')).status_code,302)
        message=self.config()['narrowcast']['messages'][0];url=message['image']
        guest=self.f.app.test_client();response=guest.get(url)
        self.assertEqual(response.data,PNG);self.assertEqual(response.mimetype,'image/png')
        self.assertIn('immutable',response.headers['Cache-Control'])
        self.assertEqual(guest.get(url,headers={'If-None-Match':response.headers['ETag']}).status_code,304)
        self.f.event('other');self.assertEqual(guest.get(url.replace('/party/','/other/')).status_code,404)
        self.assertEqual(self.post(action='save_message',id=message['id'],title='Edited',body='Hello',remove_image='yes').status_code,302)
        self.assertEqual(guest.get(url).status_code,404)
        self.post(action='delete_message',id=message['id']);self.assertEqual(self.config()['narrowcast']['messages'],[])

    def test_access_csrf_and_revision_conflict_roll_back_upload(self):
        guest=self.f.app.test_client()
        self.assertEqual(guest.get('/party/messages').status_code,403)
        self.assertEqual(self.f.client.post('/party/messages',data={'action':'test_stop'}).status_code,403)
        self.assertEqual(self.f.post(guest,'/party/messages',action='save_message',title='x').status_code,403)
        response=self.post(action='save_message',title='x',body='y',revision=999,image_file=(io.BytesIO(PNG),'photo.png'))
        self.assertEqual(response.status_code,409)
        self.assertNotIn('narrowcast',self.config())
        import sqlite3
        with closing(sqlite3.connect(self.f.config['SQLITE_TEST_PATH'])) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM message_images').fetchone()[0],0)
        self.assertEqual(guest.post('/party/messages/preview',json={'body':'x'}).status_code,403)

    def test_message_date_window_save_edit_validation_and_clear(self):
        self.assertEqual(self.save(visible_from='2026-12-05T19:00',visible_until='2026-12-06T01:00').status_code,302)
        message=self.config()['narrowcast']['messages'][0]
        self.assertEqual(message['timezone'],'Europe/Amsterdam')
        self.assertLess(message['visible_from_ms'],message['visible_until_ms'])
        self.assertIn(b'name="visible_from"',self.f.client.get('/party/messages').data)
        self.assertEqual(self.post(action='save_message',id=message['id'],title='Edited',body='Hi').status_code,302)
        self.assertEqual(self.config()['narrowcast']['messages'][0]['visible_from_ms'],message['visible_from_ms'])
        for start,end in [('2026-12-06T19:00','2026-12-05T19:00'),('bad',''),('2026-03-29T02:30',''),('2026-10-25T02:30','')]:
            with self.subTest(start=start,end=end):
                self.assertEqual(self.post(action='save_message',id=message['id'],body='x',visible_from=start,visible_until=end).status_code,400)
        self.assertEqual(self.post(action='save_message',id=message['id'],body='x',visible_from='',visible_until='').status_code,302)
        cleared=self.config()['narrowcast']['messages'][0]
        self.assertIsNone(cleared['visible_from_ms']);self.assertIsNone(cleared['visible_until_ms'])

    def test_validation_preview_and_existing_settings_preserved(self):
        for fields in [dict(image_url='javascript:alert(1)'),dict(image_url='data:image/png;base64,abc'),dict(image_file=(io.BytesIO(b'<svg onload="alert(1)"></svg>'),'bad.svg'))]:
            self.assertEqual(self.save(**fields).status_code,400)
        for duration in [0,60,601]:self.assertEqual(self.post(action='schedule',interval=1,duration=duration).status_code,400)
        self.assertEqual(self.post(action='save_message',body='x'*2001).status_code,400)
        self.assertEqual(self.save(image_file=(io.BytesIO(PNG+b'x'*(2*1024*1024)),'big.png')).status_code,400)
        self.save();saved=self.config()['narrowcast']
        from layout import COLORS
        self.f.post(self.f.client,'/party/layout',revision=self.revision(),**{key:value[1] for key,value in COLORS.items()})
        self.assertEqual(self.config()['narrowcast'],saved)
        response=self.f.client.post('/party/messages/preview',json={'body':'<b onclick="x">Bold</b>\n\n<hr>'},headers={'X-CSRF-Token':self.f.csrf})
        self.assertEqual(response.json['html'],'<b>Bold</b><br><br><hr>')

class ScheduleBoundaryTests(unittest.TestCase):
    def test_boundaries_and_rotation_do_not_drift(self):
        messages=[dict(id=str(n),title=str(n),body='',image='',enabled=True,background='#000000',text='#ffffff',accent='#ff0000') for n in range(3)]
        settings={'narrowcast':dict(enabled=True,interval=600,duration=60,anchor=100000,messages=messages)}
        for now,start,identifier in [(100000,700000,'0'),(699999,700000,'0'),(700000,700000,'0'),(759999,700000,'0'),(760000,1300000,'1'),(1300000,1300000,'1'),(2500000,2500000,'0')]:
            packet=monitor_announcement(settings,now);self.assertEqual((packet['start'],packet['message']['id']),(start,identifier))
        settings['narrowcast']['enabled']=False;self.assertIsNone(monitor_announcement(settings,700000))

    def test_visibility_boundaries_expiry_and_future_jump(self):
        message=dict(id='one',title='One',body='',image='',enabled=True,background='#000000',text='#ffffff',accent='#ff0000')
        settings={'narrowcast':dict(enabled=True,interval=600,duration=60,anchor=100000,messages=[message])}
        message.update(visible_from_ms=700000,visible_until_ms=730000)
        packet=monitor_announcement(settings,699999)
        self.assertEqual((packet['start'],packet['end']),(700000,730000))
        self.assertEqual(monitor_announcement(settings,729999)['message']['id'],'one')
        self.assertIsNone(monitor_announcement(settings,730000))
        message.update(visible_from_ms=700001,visible_until_ms=None)
        self.assertEqual(monitor_announcement(settings,700000)['start'],1300000)
        message.update(visible_from_ms=1000000000000,visible_until_ms=None)
        self.assertGreaterEqual(monitor_announcement(settings,700000)['start'],1000000000000)
        message.update(visible_from_ms=None,visible_until_ms=None)
        self.assertEqual(monitor_announcement(settings,700000)['start'],700000)
