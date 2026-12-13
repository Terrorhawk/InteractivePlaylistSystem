import json
import sqlite3
import unittest
import test_app as fixtures

A, B = 'abcdefghijk', 'lmnopqrstuv'
ARTWORK = 'https://lh3.googleusercontent.com/test-cover'


class Music:
    def search(self, *args, **kwargs):
        return [dict(videoId=A, title='First', artists=[], duration='3:00', thumbnails=[{'url': ARTWORK}]),
                dict(videoId=B, title='Second', artists=[], duration='3:00')]

    def get_playlist(self, *args, **kwargs):
        return dict(title='Test fallback', tracks=[dict(videoId=B, title='Fallback', duration_seconds=180)])


class RuntimeTests(unittest.TestCase):
    setUpBase = fixtures.ManagementTests.setUp
    tearDown = fixtures.ManagementTests.tearDown
    post = fixtures.ManagementTests.post
    login = fixtures.ManagementTests.login
    event = fixtures.ManagementTests.event

    def setUp(self):
        self.setUpBase()
        self.now = 100000
        self.app.config.update(CLOCK=lambda:self.now, MUSIC_FACTORY=Music)
        self.event(selection_delay_seconds=0)
        self.client.get('/party/search?q=test')
        self.client.get('/party/')
        with self.client.session_transaction() as s:
            self.csrf = s['csrf']
        manage = self.client.get('/party/api/ips/v1/manage').json
        self.headers = {'Authorization':'Bearer '+manage['pairingToken'], 'X-IPS-Player-ID':'ipad-test', 'X-IPS-Event':manage['eventId']}

    def command(self, action='start', identifier='cmd-1'):
        return self.client.post('/party/api/ips/v1/manage/command', headers={'X-CSRF-Token':self.csrf}, json=dict(action=action,id=identifier))

    def sync(self, video=A, state='playing', **data):
        return self.client.post('/party/api/ips/v1/sync', headers=self.headers,
                                json=dict(videoId=video,playbackState=state,position=20,duration=180, **data))

    def ack(self, command):
        return self.client.post('/party/api/ips/v1/ack', headers=self.headers, json=dict(id=command['id'], result='submitted'))

    def add(self, video=A, client=None):
        return self.post(client or self.client, '/party/add', video=video)

    def test_admin_poll_excludes_full_fallback_playlists(self):
        class LargePlaylist(Music):
            def get_playlist(self, *args, **kwargs):
                return dict(title='Large fallback', tracks=[
                    dict(videoId=f'{i:011d}', title=f'Fallback track {i}', duration_seconds=180,
                         thumbnails=[dict(url=ARTWORK)])
                    for i in range(500)])

        self.app.config['MUSIC_FACTORY'] = LargePlaylist
        self.post(self.client, '/party/fallback', playlist='PLlarge', action='add')
        for endpoint in ['/party/state', '/party/api/modern']:
            response = self.client.get(endpoint)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn('playlists', response.json)
            self.assertEqual(response.json['fallbackCount'], 500)
            self.assertEqual(response.json['fallbackDuration'], 90000)
            self.assertEqual(len(response.json['fallback']), 3)
            self.assertTrue(all('artwork' not in track for track in response.json['fallback']))
            self.assertLess(len(response.data), 5000)
        management = self.client.get('/party/admin/get-playlists').json
        self.assertEqual(management['playlists'], [dict(code='PLlarge', name='Large fallback',
                         track_count=500, duration=90000,
                         url='https://music.youtube.com/playlist?list=PLlarge')])
        self.assertNotIn('tracks', management['playlists'][0])
        self.assertEqual(self.app.test_client().get('/party/admin/get-playlists').status_code, 403)
        self.assertEqual(management['total_songs'], 500)

    def test_new_year_monitor_test_start_expiry_and_stop(self):
        import time
        self.now = time.time()
        from datetime import datetime, timezone
        from layout import new_year_schedule
        response = self.post(self.client, '/party/layout', revision=1,
                             action='new_year_test', new_year_text='Test countdown')
        self.assertEqual(response.status_code, 302)
        state = self.client.get('/party/monitor/state').json
        # Query the stored schedule using a deterministic time, independent of today's date.
        import sqlite3, json
        db = sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        saved = json.loads(db.execute("SELECT settings FROM events WHERE slug='party'").fetchone()[0])
        db.close()
        stamp = saved['layout']['new_year_test']['start']
        plan = new_year_schedule(saved, datetime.fromtimestamp((stamp+5000)/1000, timezone.utc))
        self.assertTrue(plan['enabled'])
        self.assertEqual(plan['text'], 'Test countdown')
        self.assertEqual(plan['midnight'], stamp+10000)
        self.assertEqual(plan['end'], stamp+40000)
        expired = new_year_schedule(saved, datetime.fromtimestamp((stamp+40000)/1000, timezone.utc))
        self.assertFalse(expired['enabled'])
        self.assertEqual(self.post(self.client, '/party/layout', revision=1, action='new_year_test').status_code, 409)
        self.assertEqual(self.client.post('/party/layout', data={'action':'new_year_test'}).status_code, 403)
        self.assertEqual(self.post(self.app.test_client(), '/party/layout', revision=2, action='new_year_test').status_code, 302)
        # Real-time test reaches monitor state even while a live show is active.
        self.post(self.client, '/party/admin/toggle-status')
        self.assertEqual(self.post(self.client, '/party/layout', revision=2, action='new_year_test').status_code, 302)
        live = self.client.get('/party/monitor/state').json
        self.assertFalse(live['online'])
        self.assertTrue(live['newYear']['enabled'])
        self.assertLess(live['newYear']['end']-live['serverTime'], 41000)
        self.assertEqual(self.post(self.client, '/party/layout', revision=3, action='new_year_test_stop').status_code, 302)
        self.assertFalse(self.client.get('/party/monitor/state').json['newYear']['enabled'])

    def test_fallback_artist_without_browse_id(self):
        from runtime import track_artist
        self.assertEqual(track_artist({'artists':[{'name':'The artist','id':None},{'name':'5,4 mln. keer afgespeeld'}]}), 'The artist')
        class WithArtist(Music):
            def get_playlist(self, *args, **kwargs):
                return dict(title='Artist fallback', tracks=[dict(videoId=B,title='Fallback song',duration_seconds=180,artists=[{'name':'Fallback artist','id':None}])])
        self.app.config['MUSIC_FACTORY'] = WithArtist
        self.post(self.client, '/party/fallback', playlist='PLtest', action='add')
        self.assertEqual(self.client.get('/party/monitor/state').json['fallback'][0]['artist'], 'Fallback artist')
        self.sync(video='', state='unknown')
        self.ack(self.command().json['command'])
        self.sync(video=B)
        state = self.client.get('/party/monitor/state').json
        self.assertEqual(state['artist'], 'Fallback artist')
        self.assertEqual(state['title'], 'Fallback song')

    def test_existing_fallback_artist_backfill_via_watch(self):
        class WithWatch(Music):
            def get_song(self, video):
                return {'videoDetails':{}}
            def get_watch_playlist(self, videoId, limit):
                return {'tracks':[dict(videoId=videoId,title='Existing song',artists=[{'name':'Recovered artist','id':None}])]}
        self.app.config['MUSIC_FACTORY'] = WithWatch
        self.post(self.client, '/party/fallback', playlist='PLtest', action='add')
        self.sync(video='', state='unknown')
        self.ack(self.command().json['command'])
        self.sync(video=B)
        state = self.client.get('/party/monitor/state').json
        self.assertEqual(state['artist'], 'Recovered artist')
        self.assertEqual(state['title'], 'Existing song')
        self.assertEqual(self.client.get('/party/monitor/state').json['artist'], 'Recovered artist')

    def test_monitor_timestamp_matches_position_after_slow_metadata(self):
        case=self
        class SlowMetadata(Music):
            def get_song(self, video):
                case.now += 3
                return {'videoDetails':{'title':'Song','author':'Artist'}}
        self.app.config['MUSIC_FACTORY']=SlowMetadata
        self.add()
        self.sync(video='', state='unknown')
        self.ack(self.command().json['command'])
        self.sync()
        before=self.now
        state=self.client.get('/party/monitor/state').json
        self.assertEqual(state['serverTime'], (before+3)*1000)
        self.assertEqual(state['position'], 23)

    def test_monitor_artist_and_idle_state(self):
        calls = []
        class WithArtist(Music):
            def get_song(self, video):
                calls.append(video)
                return {'videoDetails': {'title':'Song title', 'author':'The artist'}}
        self.app.config['MUSIC_FACTORY'] = WithArtist
        self.add()
        self.sync(video='', state='unknown')
        self.ack(self.command().json['command'])
        self.sync()
        active = self.client.get('/party/monitor/state').json
        self.assertEqual(active['title'], 'Song title')
        self.assertEqual(active['artist'], 'The artist')
        self.client.get('/party/monitor/state')
        self.assertEqual(len(calls), 1)
        for phase in ['paused', 'unknown', 'ended']:
            self.sync(state=phase)
            idle = self.client.get('/party/monitor/state').json
            self.assertEqual(idle['playbackState'], phase)
            self.assertFalse(idle['playing'])
            self.assertIsNone(idle['title'])
            self.assertEqual(idle['artist'], '')
            self.assertIsNone(idle['artwork'])
            self.assertIsNone(idle['duration'])

    def monitor_crossfade(self):
        self.add();self.sync(video='',state='unknown')
        self.ack(self.command().json['command']);self.sync()
        self.add(B)
        response=self.client.post('/party/api/ips/v1/sync',headers=self.headers,
            json=dict(videoId=A,playbackState='playing',position=172,duration=180,crossfadeCapable=True))
        command=response.json['command'];self.assertTrue(command['crossfade']);self.ack(command)
        self.now+=2
        self.sync(video='',state='paused',crossfadeActive=True)

    def test_monitor_keeps_confirmed_track_during_crossfade(self):
        self.monitor_crossfade()
        state=self.client.get('/party/monitor/state').json
        self.assertTrue(state.get('transitioning'))
        self.assertFalse(state['playing'])
        self.assertEqual(state['title'],'First')
        self.assertEqual(state['artworkFallback'],ARTWORK)
        self.assertEqual(len(state['queue']),1)  # No early playback confirmation.
        self.sync(video=B,crossfadeActive=True)
        state=self.client.get('/party/monitor/state').json
        self.assertTrue(state['playing']);self.assertFalse(state['transitioning'])
        self.assertEqual(state['title'],'Second');self.assertEqual(state['queue'],[])

    def test_monitor_transition_grace_starts_at_gap_not_last_playing(self):
        self.monitor_crossfade()
        self.now+=7  # Last playing status is 9 seconds old; the gap is 7 seconds old.
        self.sync(video='',state='paused',crossfadeActive=True)
        state=self.client.get('/party/monitor/state').json
        self.assertTrue(state['transitioning']);self.assertTrue(state['transitionPending'])
        self.assertEqual(state['title'],'First')
        self.now+=2
        self.sync(video='',state='paused',crossfadeActive=True)
        expired=self.client.get('/party/monitor/state').json
        self.assertFalse(expired['transitioning']);self.assertTrue(expired['transitionPending'])
        self.assertIsNone(expired['title'])
        self.command('pause','explicit-gap-pause')
        self.assertFalse(self.client.get('/party/monitor/state').json['transitionPending'])

    def test_monitor_crossfade_does_not_hide_pause_or_stop(self):
        self.monitor_crossfade()
        self.assertTrue(self.client.get('/party/monitor/state').json.get('transitioning'))
        for action in ['pause','stop']:
            self.assertEqual(self.command(action,'monitor-'+action).status_code,200)
            state=self.client.get('/party/monitor/state').json
            self.assertFalse(state['transitioning']);self.assertFalse(state['playing'])
            self.assertIsNone(state['title']);self.assertIsNone(state['artwork'])

    def test_monitor_crossfade_grace_is_bounded_even_with_fresh_status(self):
        self.monitor_crossfade()
        state=self.client.get('/party/monitor/state').json
        self.assertTrue(state.get('transitioning'))
        self.assertLessEqual(state['transitionUntil']-state['serverTime'],8000)
        self.now+=9
        self.sync(video='',state='paused',crossfadeActive=True)
        state=self.client.get('/party/monitor/state').json
        self.assertTrue(state['connected'])
        self.assertFalse(state['transitioning']);self.assertIsNone(state['title'])

    def test_celebration_second_line(self):
        from layout import COLORS, new_year_schedule
        from datetime import datetime
        from zoneinfo import ZoneInfo
        import sqlite3, json
        colors = {key:value[1] for key,value in COLORS.items()}
        self.assertEqual(self.post(self.client, '/party/layout', revision=1,
                         new_year_subtitle='Welkom <iedereen> {year}', **colors).status_code, 302)
        db = sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        saved = json.loads(db.execute("SELECT settings FROM events WHERE slug='party'").fetchone()[0]);db.close()
        plan = new_year_schedule(saved, datetime(2026,12,31,tzinfo=ZoneInfo('Europe/Amsterdam')))
        self.assertEqual(plan['secondaryText'], 'Welkom <iedereen> 2027')
        self.post(self.client, '/party/layout', revision=2, action='new_year_test', new_year_subtitle='Gefeliciteerd!')
        self.assertEqual(self.client.get('/party/monitor/state').json['newYear']['secondaryText'], 'Gefeliciteerd!')
        self.assertEqual(self.post(self.client, '/party/layout', revision=3, new_year_subtitle='x'*161, **colors).status_code, 400)
        self.post(self.client, '/party/layout', revision=3, action='new_year_test', new_year_subtitle='')
        self.assertEqual(self.client.get('/party/monitor/state').json['newYear']['secondaryText'], '')

    def test_monitor_background_animation_toggle(self):
        from layout import COLORS
        colors = {key: value[1] for key, value in COLORS.items()}
        self.assertFalse(self.client.get('/party/monitor/state').json['monitorAnimation'])
        self.assertEqual(self.post(self.client, '/party/layout', revision=1, monitor_animation='yes', **colors).status_code, 302)
        self.assertTrue(self.client.get('/party/monitor/state').json['monitorAnimation'])
        self.assertRegex(self.client.get('/party/monitor').data, rb'<body[^>]*class="[^"]*\bmonitor-animation\b[^"]*"')
        self.assertEqual(self.post(self.client, '/party/layout', revision=2, **colors).status_code, 302)
        self.assertFalse(self.client.get('/party/monitor/state').json['monitorAnimation'])

    def test_monitor_messages_and_waveform_timing_preserve_existing_settings(self):
        from layout import COLORS
        colors={key:value[1] for key,value in COLORS.items()}
        self.event(revision=1,offline_text='Bestaande offline tekst')
        form=self.client.get('/party/layout').get_data(as_text=True)
        self.assertIn('Bestaande offline tekst',form)
        self.assertIn('name="offline_text"',form)
        self.assertNotIn('name="offline_text"',self.client.get('/party/settings').get_data(as_text=True))
        self.assertEqual(self.post(self.client,'/party/layout',revision=2,**colors,monitor_background='color',
                                  offline_text='We zijn offline <test>',monitor_live_text='Live <test> & muziek',
                                  waveform_drift_seconds='120',waveform_color_seconds='48').status_code,302)
        self.event(revision=3)  # Editing request rules must not erase the moved text/settings.
        self.post(self.client,'/party/control',action='liveshow')
        state=self.client.get('/party/monitor/state').json
        self.assertFalse(state['online']);self.assertEqual(state['liveText'],'Live <test> & muziek')
        self.assertEqual(state['waveformTiming'],dict(driftSeconds=120,colorSeconds=48))
        self.post(self.client,'/party/control',action='offline')
        monitor=self.client.get('/party/monitor/state').json
        self.assertTrue(monitor['offline']);self.assertEqual(monitor['offlineText'],'We zijn offline <test>')
        self.assertEqual(monitor['waveformTiming'],dict(driftSeconds=120,colorSeconds=48))
        self.assertEqual(self.app.test_client().get('/party/state').json,dict(offline=True,offlineText='We zijn offline <test>',offlineHtml='We zijn offline &lt;test&gt;'))
        self.event('other')
        other=self.client.get('/other/monitor/state').json
        self.assertEqual(other['waveformTiming'],dict(driftSeconds=75,colorSeconds=24))
        self.assertEqual(other['liveText'],'Liveshow actief')

    def test_monitor_text_and_timing_validation_and_reset(self):
        from layout import COLORS
        colors={key:value[1] for key,value in COLORS.items()}
        for fields in [dict(offline_text='x'*301),dict(monitor_live_text='x'*301),
                       dict(waveform_drift_seconds='9'),dict(waveform_drift_seconds='301'),
                       dict(waveform_drift_seconds='bad'),dict(waveform_color_seconds='3'),
                       dict(waveform_color_seconds='121')]:
            with self.subTest(fields=fields):
                self.assertEqual(self.post(self.client,'/party/layout',revision=1,**colors,**fields).status_code,400)
        for revision,drift,color in [(1,10,4),(2,300,120)]:
            self.assertEqual(self.post(self.client,'/party/layout',revision=revision,**colors,
                                      waveform_drift_seconds=drift,waveform_color_seconds=color).status_code,302)
            self.assertEqual(self.client.get('/party/monitor/state').json['waveformTiming'],dict(driftSeconds=drift,colorSeconds=color))
        self.assertEqual(self.post(self.client,'/party/layout',revision=3,**colors,offline_text='',monitor_live_text='').status_code,302)
        self.post(self.client,'/party/control',action='offline')
        state=self.client.get('/party/monitor/state').json
        self.assertEqual(state['offlineText'],'Jukebox offline op dit moment')
        self.assertEqual(state['liveText'],'Liveshow actief')
        self.assertEqual(state['waveformTiming'],dict(driftSeconds=300,colorSeconds=120))

    def test_waveform_background_modes_and_invalid_update(self):
        from layout import COLORS
        colors={key:value[1] for key,value in COLORS.items()}
        colors.update(glow='#f28a36',waveform_secondary='#368cf2')
        self.assertEqual(self.client.get('/party/monitor/state').json['monitorBackground'],'static')
        for revision,mode in enumerate(('drift','color','static'),1):
            with self.subTest(mode=mode):
                self.assertEqual(self.post(self.client,'/party/layout',revision=revision,
                                          monitor_background=mode,**colors).status_code,302)
                state=self.client.get('/party/monitor/state').json
                self.assertEqual(state['monitorBackground'],mode)
                self.assertEqual(state['monitorAnimation'],mode!='static')
                self.assertEqual(state['layout']['waveform_secondary'],colors['waveform_secondary'])
                self.assertEqual(state['layout']['glow'],colors['glow'])
                page=self.client.get('/party/monitor').get_data(as_text=True)
                self.assertIn('data-monitor-background="'+mode+'"',page)
                self.assertIn('id="monitor-waveform-tile"',page)
                self.assertIn('id="monitor-waveform-colors"',page)
                self.assertIn('--ips-glow: '+colors['glow'],page)
                self.assertIn('--ips-waveform_secondary: '+colors['waveform_secondary'],page)
        self.assertEqual(self.post(self.client,'/party/layout',revision=4,
                                  monitor_background='invalid',**colors).status_code,400)
        self.assertEqual(self.client.get('/party/monitor/state').json['monitorBackground'],'static')

    def test_custom_countdown_and_experimental_effect(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from layout import COLORS, new_year_schedule
        import json, sqlite3
        colors = {key: value[1] for key, value in COLORS.items()}
        fields = dict(new_year_enabled='yes', new_year_mode='custom',
                      new_year_begins='2027-05-10T19:30', new_year_target='2027-05-10T20:00',
                      new_year_greeting='Gefeliciteerd <Nico>!', new_year_text='Nog even wachten',
                      new_year_effect='original', new_year_minutes='20')
        self.assertEqual(self.post(self.client, '/party/layout', revision=1, **colors, **fields).status_code, 302)
        db = sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        saved = json.loads(db.execute("SELECT settings FROM events WHERE slug='party'").fetchone()[0]); db.close()
        plan = new_year_schedule(saved, datetime(2027,5,10,19,45,tzinfo=ZoneInfo('Europe/Amsterdam')))
        self.assertEqual(plan['midnight'], datetime(2027,5,10,20,tzinfo=ZoneInfo('Europe/Amsterdam')).timestamp()*1000)
        self.assertEqual(plan['end']-plan['midnight'], 20*60000)
        self.assertEqual(plan['effect'], 'original')
        self.assertEqual(plan['greeting'], 'Gefeliciteerd <Nico>!')
        self.assertFalse(plan['showYear'])
        for overrides in [dict(new_year_target='2027-05-10T19:00'),dict(new_year_target='bad'),
                          dict(new_year_effect='unknown'),dict(new_year_greeting='x'*161),
                          dict(new_year_begins='2027-03-28T02:30',new_year_target='2027-03-28T04:00')]:
            self.assertEqual(self.post(self.client, '/party/layout', revision=2, **colors, **{**fields, **overrides}).status_code, 400)
        self.assertEqual(self.post(self.client, '/party/layout', revision=2, action='new_year_test').status_code, 302)
        state = self.client.get('/party/monitor/state').json['newYear']
        self.assertEqual(state['effect'], 'original')
        self.assertEqual(state['greeting'], 'Gefeliciteerd <Nico>!')
        self.assertFalse(state['showYear'])

    def test_new_year_settings_and_schedule(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from layout import COLORS, new_year_schedule
        zone = ZoneInfo('Europe/Amsterdam')
        colors = {key: value[1] for key, value in COLORS.items()}
        result = self.post(self.client, '/party/layout', revision=1, new_year_enabled='yes',
                           new_year_start='23:30', new_year_minutes='15', new_year_text='Welkom <iedereen>',
                           new_year_timezone='Europe/Amsterdam', **colors)
        self.assertEqual(result.status_code, 302)
        state = self.client.get('/party/monitor/state').json
        self.assertTrue(state['newYear']['enabled'])
        self.assertEqual(state['newYear']['text'], 'Welkom <iedereen>')
        self.assertNotIn('event-caption">Testevent', self.client.get('/party/monitor').get_data(as_text=True))
        self.assertIn('serverTime', state)
        self.post(self.client, '/party/admin/toggle-status')
        live_state = self.client.get('/party/monitor/state').json
        self.assertFalse(live_state['online'])
        self.assertTrue(live_state['newYear']['enabled'])
        self.assertEqual(live_state['newYear']['text'], 'Welkom <iedereen>')
        settings = {'layout': {'new_year': dict(enabled=True, start='23:30', minutes=15, timezone='Europe/Amsterdam')}}
        for date, phase in [('2026-12-31T23:29:59', 'before'), ('2026-12-31T23:30:00', 'countdown'),
                            ('2027-01-01T00:00:00', 'party'), ('2027-01-01T00:14:59', 'party'),
                            ('2027-01-01T00:15:00', 'after')]:
            now = datetime.fromisoformat(date).replace(tzinfo=zone)
            plan = new_year_schedule(settings, now)
            stamp = now.timestamp()*1000
            actual = 'before' if stamp < plan['start'] else 'countdown' if stamp < plan['midnight'] else 'party' if stamp < plan['end'] else 'after'
            self.assertEqual(actual, phase)
            self.assertEqual(plan['year'], 2027)
        self.assertFalse(new_year_schedule({})['enabled'])
        for data in [dict(new_year_text='x'*161), dict(new_year_start='24:00'), dict(new_year_minutes='0'), dict(new_year_minutes='121'), dict(new_year_timezone='bad/zone')]:
            self.assertEqual(self.post(self.client, '/party/layout', revision=2, **colors, **data).status_code, 400)
        self.assertNotIn('new_year_enabled', self.app.test_client().get('/party/layout').get_data(as_text=True))

    def test_event_layout_colors_qr_and_settings_preservation(self):
        from layout import COLORS
        from unittest.mock import patch
        import qrcode
        colors = {key: value[1] for key, value in COLORS.items()}
        colors['accent'] = '#ff8800'
        colors['qr_background'] = '#eeeeee'
        colors['qr_foreground'] = '#111111'
        result = self.post(self.client, '/party/layout', revision=1, monitor_qr='yes', **colors)
        self.assertEqual(result.status_code, 302)
        guest = self.app.test_client()
        state = guest.get('/party/monitor/state').json
        self.assertEqual(state['layout']['accent'], '#ff8800')
        self.assertTrue(state['monitorQr'])
        self.assertIn('--ips-accent: #ff8800', guest.get('/party/').get_data(as_text=True))
        with patch('qrcode.make', wraps=qrcode.make) as make:
            response = guest.get('/party/monitor/qr.svg?scheme=https')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content_type.startswith('image/svg+xml'))
            self.assertEqual(make.call_args.args[0], 'https://localhost/party/')
            self.assertIn('#eeeeee', response.get_data(as_text=True))
            self.assertIn('#111111', response.get_data(as_text=True))
        self.assertEqual(guest.get('/party/layout').status_code, 302)
        self.assertEqual(self.post(guest, '/party/layout', revision=2, **colors).status_code, 302)
        self.assertEqual(self.post(self.client, '/party/layout', revision=1, **colors).status_code, 409)
        self.assertEqual(self.post(self.client, '/party/layout', revision=2, **{**colors, 'text':'red;bad'}).status_code, 400)
        self.event(revision=2, request_limit=7)
        self.assertEqual(guest.get('/party/monitor/state').json['layout']['accent'], '#ff8800')
        self.assertEqual(self.post(self.client, '/party/layout', revision=3, **colors).status_code, 302)
        self.assertFalse(guest.get('/party/monitor/state').json['monitorQr'])
        self.assertEqual(guest.get('/party/monitor/qr.svg').status_code, 404)

    def test_layout_does_not_change_other_events(self):
        from layout import COLORS
        self.event('other')
        colors = {key: value[1] for key, value in COLORS.items()}
        self.post(self.client, '/party/layout', revision=1, **{**colors,'accent':'#ff0000'})
        self.assertEqual(self.client.get('/other/monitor/state').json['layout']['accent'], '#b7f36b')

    def test_monitor_uses_larger_existing_artwork_with_original_fallback(self):
        from runtime import monitor_artwork, track_artwork
        small = 'https://lh3.googleusercontent.com/cover=w60-h60-l90-rj'
        large = 'https://lh3.googleusercontent.com/cover=w600-h600-l90-rj'
        self.assertEqual(track_artwork({'thumbnails': [
            {'url': large, 'width': 600, 'height': 600},
            {'url': small, 'width': 60, 'height': 60}]}), large)
        self.assertEqual(monitor_artwork(small), 'https://lh3.googleusercontent.com/cover=w1200-h1200-l90-rj')
        self.assertEqual(monitor_artwork('https://lh3.googleusercontent.com/c=s1600'),
                         'https://lh3.googleusercontent.com/c=s1600')
        self.assertEqual(monitor_artwork('https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg'),
                         'https://i.ytimg.com/vi/abcdefghijk/maxresdefault.jpg')
        self.assertIsNone(monitor_artwork('https://example.com/image.jpg'))
        self.assertIsNone(monitor_artwork(None))

        class Covers(Music):
            def search(self, *args, **kwargs):
                tracks = super().search(*args, **kwargs)
                tracks[0]['thumbnails'] = [{'url': small}]
                return tracks

        self.app.config['MUSIC_FACTORY'] = Covers
        self.client.get('/party/search?q=test')
        self.add()
        self.sync(video='', state='unknown')
        command = self.command().json['command']
        self.ack(command)
        self.sync()
        state = self.client.get('/party/monitor/state').json
        self.assertEqual(state['artwork'], monitor_artwork(small))
        self.assertEqual(state['artworkFallback'], small)

    def test_pc_manual_pairing_removed_qr_supported(self):
        response = self.client.post('/party/api/ips/v1/pair/manual', headers=self.headers,
                                    json={'eventId': self.headers['X-IPS-Event'], 'playerId': 'pc-test'})
        self.assertEqual(response.status_code, 404)
        response = self.client.post('/party/api/ips/v1/manage/pair',
                                    headers={'X-CSRF-Token': self.csrf}, json={'serverUrl': 'https://localhost'})
        self.assertEqual(response.status_code, 200)
        page = self.client.get('/party/music').get_data(as_text=True)
        self.assertNotIn('copyPair', page)

    def test_monitor_shows_event_queue_playback_and_offline(self):
        guest = self.app.test_client()
        self.assertIn(b'/party/monitor/state', guest.get('/party/monitor').data)
        self.assertEqual(guest.get('/unknown/monitor').status_code, 404)
        self.post(self.client, '/party/fallback', playlist='PLtest', action='add')
        self.assertEqual(guest.get('/party/monitor/state').json['fallback'],
                         [dict(title='Fallback', duration=180)])
        self.add()
        self.assertEqual(guest.get('/party/monitor/state').json['queue'],
                         [dict(title='First', votes=1, duration=180)])
        self.sync(video='', state='unknown')
        command = self.command().json['command']
        self.ack(command)
        self.sync(deviceName='Private phone', deviceType='phone')
        self.now += 2
        state = guest.get('/party/monitor/state').json
        self.assertEqual((state['title'], state['position'], state['duration']), ('First', 22, 180))
        self.assertTrue(state['playing'])
        self.assertEqual(state['artwork'], ARTWORK)
        self.assertNotIn('Private phone', str(state))
        self.post(self.client, '/party/control', action='offline')
        self.assertTrue(self.client.get('/party/monitor/state').json['offline'])

    def test_english_ui_and_release_footer(self):
        from app import create_app
        english = create_app({**self.config, 'LANGUAGE': 'en'}).test_client()
        music = english.get('/party/').get_data(as_text=True)
        self.assertIn('lang="en"', music)
        self.assertIn('What would you like to hear?', music)
        self.assertIn('Interactive Playlist System', music)
        self.assertIn('Update available', music)
        self.assertIn('Loading monitor', english.get('/party/monitor').get_data(as_text=True))
        self.post(self.client, '/party/control', action='offline')
        self.assertEqual(english.get('/party/monitor/state').json['offlineText'],
                         'Jukebox is currently offline')

    def test_release_check_compares_prereleases_and_caches_result(self):
        from io import BytesIO
        from unittest.mock import patch
        releases = [{'tag_name': 'v0.2.9-alpha2'}, {'tag_name': 'v0.2.11-alpha1', 'prerelease': True},
                    {'tag_name': 'v0.2.12', 'draft': True}]
        with patch('release_info.VERSION', '0.2.10-alpha2'), patch('release_info._next_check', 0), patch('release_info._available', None), \
                patch('release_info.urlopen', return_value=BytesIO(json.dumps(releases).encode())) as fetch:
            for _ in range(2):
                self.assertEqual(self.client.get('/release-update').json['version'], 'v0.2.11-alpha1')
            fetch.assert_called_once()

    def test_confirmation_not_ack_consumes_request(self):
        self.add()
        self.sync(video='',state='unknown')
        command = self.command().json['command']
        self.assertEqual(command['videoId'], A)
        self.ack(command)
        self.assertEqual(len(self.client.get('/party/state').json['queue']), 1)
        self.sync()
        self.assertEqual(self.client.get('/party/state').json['queue'], [])
        self.assertGreater(self.client.get('/party/search?q=test').json['results'][0]['blockedUntil'], self.now*1000)

    def test_event_token_cannot_cross_events(self):
        self.event('other')
        r = self.client.post('/other/api/ips/v1/sync', headers=self.headers, json=dict(videoId=A,playbackState='playing'))
        self.assertEqual(r.status_code, 401)

    def test_offline_does_not_pause_music(self):
        self.add(); self.sync(video='',state='unknown'); c=self.command().json['command']; self.ack(c); self.sync()
        self.post(self.client, '/party/control', action='offline')
        self.assertTrue(self.client.get('/party/api/ips/v1/manage').json['auto'])
        guest=self.app.test_client()
        self.assertEqual(guest.get('/party/state').json, {'offline':True,'offlineText':'Jukebox offline op dit moment','offlineHtml':'Jukebox offline op dit moment'})
        self.assertEqual(self.add(B, guest).status_code,409)
        self.post(self.client, '/party/control', action='offline')
        self.assertFalse(guest.get('/party/state').json['offline'])

    def test_custom_offline_text_and_default(self):
        self.event(revision=1,offline_text='Even pauze <test>')
        self.post(self.client,'/party/control',action='offline')
        guest=self.app.test_client()
        self.assertEqual(guest.get('/party/state').json['offlineText'],'Even pauze <test>')
        self.assertIn('Even pauze &lt;test&gt;',guest.get('/party/').get_data(as_text=True))
        self.event(revision=2,offline_text='')
        self.assertEqual(guest.get('/party/state').json['offlineText'],'Jukebox offline op dit moment')

    def test_liveshow_pause_resume(self):
        self.add(); self.sync(video='',state='unknown'); c=self.command().json['command']; self.ack(c); self.sync()
        self.post(self.client, '/party/control', action='liveshow')
        self.assertEqual(self.sync().json['command']['action'],'pause')
        self.assertEqual(self.command('next','during-live').status_code,409)
        self.post(self.client, '/party/control', action='liveshow')
        self.assertEqual(self.sync().json['command']['action'],'resume')

    def test_quotas_are_configurable(self):
        self.event(revision=1, request_limit=1)
        self.assertEqual(self.add().status_code,200)
        self.assertEqual(self.add(B).status_code,409)

    def test_own_request_blocks_downvote(self):
        self.add()
        other=self.app.test_client(); other.get('/party/'); self.add(B,other)
        self.assertEqual(self.post(self.client,'/party/vote',video=B,direction=-1).status_code,409)

    def test_downvote_reversed_on_new_own_request(self):
        self.add()
        visitor=self.app.test_client(); visitor.get('/party/')
        self.assertEqual(self.post(visitor,'/party/vote',video=A,direction=-1).status_code,200)
        self.add(B,visitor)
        scores={x['id']:x['votes'] for x in self.client.get('/party/state').json['queue']}
        self.assertEqual(scores[A],1)

    def test_adjustment_idempotency(self):
        self.add()
        for i in range(2):
            self.assertEqual(self.post(self.client,'/party/adjust',video=A,delta=100,operation='same').status_code,200)
        self.assertEqual(self.client.get('/party/state').json['queue'][0]['votes'],101)
        self.assertEqual(self.post(self.client,'/party/adjust',video=A,delta=-100,operation='same').status_code,409)

    def test_nonpositive_expiry(self):
        self.add(); self.post(self.client,'/party/adjust',video=A,delta=-100,operation='neg')
        self.now+=1801
        self.assertEqual(self.client.get('/party/state').json['queue'],[])

    def test_pair_replacement_revokes_old_player(self):
        self.sync()
        pair=self.client.post('/party/api/ips/v1/manage/pair',base_url='https://localhost',headers={'X-CSRF-Token':self.csrf},json={})
        self.assertEqual(pair.status_code,200)
        self.assertIn('/party/ips-pair#',pair.json['pairUrl'])
        code=pair.json['pairUrl'].split('#')[1]
        claim=self.client.post('/party/api/ips/v1/pair/claim',json=dict(code=code,playerId='new-ipad'))
        self.assertEqual(claim.status_code,200)
        self.assertNotEqual(claim.json['token'],self.headers['Authorization'][7:])
        self.assertTrue(self.sync().json['revoked'])
        self.assertEqual(self.client.post('/party/api/ips/v1/pair/claim',json=dict(code=code,playerId='third')).status_code,409)

    def test_device_details_admin_only(self):
        self.sync(deviceName='Private phone',deviceType='phone')
        visitor=self.app.test_client()
        self.assertNotIn('deviceName',visitor.get('/party/state').json['player'])
        self.assertEqual(self.client.get('/party/state').json['player']['deviceName'],'Private phone')

    def test_fallback_load_and_duration(self):
        self.assertEqual(self.post(self.client,'/party/fallback',playlist='PLtest',action='add').status_code,200)
        state=self.client.get('/party/state').json
        self.assertEqual(state['fallbackCount'],1)
        self.assertEqual(state['fallbackDuration'],180)
        self.sync(video='',state='unknown')
        self.assertEqual(self.command().json['command']['videoId'],B)

    def test_refresh_artwork_for_existing_fallback_now_playing(self):
        self.post(self.client, '/party/fallback', playlist='PLtest', action='add')
        self.sync(video='', state='unknown')
        command = self.command().json['command']
        self.ack(command)
        self.sync(video=B)
        self.assertIsNone(self.client.get('/party/monitor/state').json['artwork'])

        class MusicWithArtwork(Music):
            def get_playlist(self, *args, **kwargs):
                playlist = super().get_playlist(*args, **kwargs)
                playlist['tracks'][0]['thumbnails'] = [{'url': ARTWORK}]
                return playlist

        self.app.config['MUSIC_FACTORY'] = MusicWithArtwork
        response = self.client.post('/party/admin/refresh-playlist-artwork',
                                    headers={'X-CSRF-Token': self.csrf}, json={'code': 'PLtest'})
        self.assertEqual(response.json['updated'], 1)
        self.assertEqual(self.client.get('/party/monitor/state').json['artwork'], ARTWORK)

    def load_many_fallback(self):
        class Many(Music):
            def get_playlist(self,*args,**kwargs):
                return dict(title='Mixed',tracks=[dict(videoId=v,title=v,duration_seconds=180) for v in [A,B,'zzzzzzzzzzz','yyyyyyyyyyy']])
        self.app.config['MUSIC_FACTORY']=Many
        self.post(self.client,'/party/fallback',playlist='PLmany',action='add')

    def test_shuffle_persists_on_poll_and_restart(self):
        from unittest.mock import patch
        from app import create_app
        self.load_many_fallback()
        def stored():
            db=sqlite3.connect(self.config['SQLITE_TEST_PATH'])
            try:
                from runtime_storage import RuntimeStore
                db.row_factory=sqlite3.Row
                eid=db.execute('SELECT id FROM events').fetchone()['id']
                return RuntimeStore(eid,lambda c,s,a=():c.execute(s,a),db).load()['namespace']
            finally:db.close()
        before=[x['id'] for x in stored()['fallback_tracks']]
        with patch('playback.random.shuffle',side_effect=lambda x:x.reverse()):
            self.assertEqual(self.post(self.client,'/party/admin/shuffle-playlists').status_code,200)
        expected=list(reversed(before))
        for i in range(3):self.client.get('/party/state')
        self.assertEqual([x['id'] for x in stored()['fallback_tracks']],expected)
        app=create_app({**self.config,'CLOCK':lambda:self.now})
        app.test_client().get('/party/state')
        self.assertEqual([x['id'] for x in stored()['fallback_tracks']],expected)
        self.assertEqual(self.post(self.app.test_client(),'/party/admin/shuffle-playlists').status_code,403)

    def test_shuffle_preserves_frozen_successor(self):
        self.load_many_fallback();self.sync(video='',state='unknown')
        c=self.command().json['command'];self.ack(c);self.sync(video=c['videoId'])
        self.client.post('/party/api/ips/v1/sync',headers=self.headers,json=dict(videoId=c['videoId'],playbackState='playing',position=172,duration=180))
        frozen=self.client.get('/party/state').json['next']['id']
        self.post(self.client,'/party/admin/shuffle-playlists')
        self.assertEqual(self.client.get('/party/state').json['next']['id'],frozen)
        next_command=self.command('next','next-shuffled').json['command']
        self.assertEqual(next_command['videoId'],frozen)

    def test_shuffle_preserves_issued_track_and_cursor(self):
        self.load_many_fallback();self.sync(video='',state='unknown')
        c=self.command().json['command']
        self.post(self.client,'/party/admin/shuffle-playlists')
        self.assertEqual(self.client.get('/party/api/ips/v1/command',headers=self.headers).json['command'],c)
        self.ack(c);self.sync(video=c['videoId'])
        self.assertNotEqual(self.client.get('/party/state').json['fallback'][0]['id'],c['videoId'])

    def test_song_link_explains_missing_playlist(self):
        r=self.post(self.client,'/party/fallback',playlist='https://music.youtube.com/watch?v=PekVe2nZ2xU&si=test',action='add')
        self.assertEqual(r.status_code,400)
        self.assertIn('niet naar een playlist',r.get_data(as_text=True))
        self.assertEqual(self.client.get('/party/state').json['fallbackCount'],0)

    def test_failed_mutation_rolls_back(self):
        self.add()
        self.assertEqual(self.post(self.client,'/party/adjust',video=A,delta=-200,operation='bad').status_code,400)
        self.assertEqual(self.client.get('/party/state').json['queue'][0]['votes'],1)

    def test_order_and_idempotent_commands_survive_requests(self):
        self.add();self.sync(video='',state='unknown')
        first=self.command().json['command']
        again=self.command().json
        self.assertTrue(again['duplicate'])
        self.assertEqual(first,again['command'])
        pause=self.command('pause','cmd-2').json['command']
        self.assertGreater(pause['sequence'],first['sequence'])
        self.assertEqual(pause['controlEpoch'],first['controlEpoch'])

    def test_playback_state_survives_new_app_instance(self):
        from app import create_app
        self.add(); self.sync(video='',state='unknown'); cmd=self.command().json['command']; self.ack(cmd); self.sync()
        app=create_app(self.config)
        with app.test_client() as client:
            # No authenticated admin needed for public confirmed playback.
            self.assertEqual(client.get('/party/state').json['current']['id'], A)

    def test_selection_delay_then_eligible(self):
        self.event(revision=1, selection_delay_seconds=10)
        self.add();self.sync(video='',state='unknown')
        self.assertEqual(self.command().status_code,409)
        self.now+=10
        self.assertEqual(self.command(identifier='after-delay').json['command']['videoId'],A)

    def test_frozen_successor_and_crossfade_failure(self):
        self.post(self.client,'/party/fallback',playlist='PLtest',action='add')
        self.add();self.sync(video='',state='unknown')
        c=self.command().json['command'];self.ack(c);self.sync()
        self.add(B)
        sync=self.client.post('/party/api/ips/v1/sync',headers=self.headers,
            json=dict(videoId=A,playbackState='playing',position=172,duration=180,crossfadeCapable=True))
        self.assertEqual(sync.status_code,200)
        command=sync.json['command']
        self.assertTrue(command['crossfade'])
        self.assertEqual(command['videoId'],B)
        self.assertEqual(len(self.client.get('/party/state').json['queue']),1)
        failed=self.client.post('/party/api/ips/v1/crossfade-failed',headers=self.headers,json=dict(id=command['id'],outgoingEnded=True))
        self.assertEqual(failed.status_code,200)
        ordinary=failed.json['command']
        self.assertEqual(ordinary['videoId'],B)
        self.assertFalse(ordinary.get('crossfade',False))
        self.ack(ordinary);self.sync(video=B)
        self.assertEqual(self.client.get('/party/state').json['queue'],[])

    def test_player_transport_idempotency(self):
        self.add();self.sync(video='',state='unknown')
        c=self.command().json['command'];self.ack(c);self.sync()
        for i in range(2):
            r=self.client.post('/party/api/ips/v1/transport',headers=self.headers,json=dict(action='pause',id='physical-pause',videoId=A))
            self.assertEqual(r.status_code,200)
        self.assertTrue(r.json['duplicate'])
        self.assertFalse(self.client.get('/party/api/ips/v1/manage').json['auto'])

    def test_parallel_start_only_one_command(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        self.add();self.sync(video='',state='unknown')
        cookie=self.client.get_cookie('ips_multisite_alpha').value
        barrier=Barrier(2)
        def start(number):
            c=self.app.test_client();c.set_cookie('ips_multisite_alpha',cookie)
            barrier.wait(timeout=5)
            return c.post('/party/api/ips/v1/manage/command',headers={'X-CSRF-Token':self.csrf},json=dict(action='start',id='parallel-'+str(number))).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(start,range(2)))
        self.assertEqual(sorted(statuses),[200,409])
        self.assertEqual(len(self.client.get('/party/state').json['queue']),1)

    def test_parallel_claim_only_one_player(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        pair=self.client.post('/party/api/ips/v1/manage/pair',base_url='https://localhost',headers={'X-CSRF-Token':self.csrf},json={}).json
        code=pair['pairUrl'].split('#')[1]
        barrier=Barrier(2)
        def claim(number):
            c=self.app.test_client();barrier.wait(timeout=5)
            return c.post('/party/api/ips/v1/pair/claim',json=dict(code=code,playerId='race-'+str(number))).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses=list(pool.map(claim,range(2)))
        self.assertEqual(sorted(statuses),[200,409])

    def test_http_pair_requires_https(self):
        self.assertEqual(self.client.post('/party/api/ips/v1/manage/pair',headers={'X-CSRF-Token':self.csrf},json={}).status_code,400)

    def test_https_proxy_pair_uses_configured_public_scheme(self):
        self.app.config['SESSION_COOKIE_SECURE']=True
        # Reverse proxy reaches the app over HTTP, but the public URL is HTTPS.
        r=self.client.post('/party/api/ips/v1/manage/pair',headers={'X-CSRF-Token':self.csrf},json={})
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json['pairUrl'].startswith('https://localhost/party/'))

    def test_https_browser_origin_with_http_backend(self):
        r=self.client.post('/party/api/ips/v1/manage/pair',headers={'X-CSRF-Token':self.csrf},json={'serverUrl':'https://localhost'})
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json['pairUrl'].startswith('https://localhost/party/'))
        bad=self.client.post('/party/api/ips/v1/manage/pair',headers={'X-CSRF-Token':self.csrf},json={'serverUrl':'https://other.example'})
        self.assertEqual(bad.status_code,400)

    def test_guest_root_has_no_event_names_or_links(self):
        guest=self.app.test_client()
        body=guest.get('/').get_data(as_text=True)
        self.assertNotIn('Testevent',body)
        self.assertNotIn('/party/',body)
        self.assertNotIn('Eventoverzicht',body)

    def test_v05_ui_and_fallback_adapter(self):
        body=self.client.get('/party/music').get_data(as_text=True)
        self.assertIn('Jouw avond. Onder controle.',body)
        self.assertIn('Fallback-afspeellijsten',body)
        guest=self.app.test_client()
        self.assertIn('Wat wil jij horen?',guest.get('/party/').get_data(as_text=True))
        self.assertNotIn('Fallback-afspeellijsten',guest.get('/party/').get_data(as_text=True))
        r=self.client.post('/party/admin/add-playlist',headers={'X-CSRF-Token':self.csrf},json={'code':'PLtest'})
        self.assertEqual(r.status_code,200)
        lists=self.client.get('/party/admin/get-playlists').json
        self.assertEqual(lists['total_songs'],1)
        self.assertEqual(lists['playlists'][0]['name'],'Test fallback')
        self.assertEqual(self.client.get('/party/api/modern').status_code,200)
        self.assertIn('First',self.client.get('/party/search?query=Song').get_data(as_text=True))


    def test_legacy_status_command_and_ack_contract(self):
        self.add()
        payload=dict(videoId='', playbackState='paused', position=0, duration=180,
                     hasPlayer=True, deviceType='tablet', appVersion='0.5.5')
        response=self.client.post('/party/api/ips/v1/status',headers=self.headers,json=payload)
        self.assertEqual(response.status_code,200)
        self.assertIs(response.json['accepted'],True)
        command=self.command().json['command']
        polled=self.client.get('/party/api/ips/v1/command',headers=self.headers)
        self.assertEqual(polled.status_code,200)
        self.assertEqual(polled.json['command']['id'],command['id'])
        self.assertEqual(command['action'],'load')
        self.assertEqual(command['videoId'],A)
        self.assertEqual(self.ack(command).status_code,200)
        self.assertEqual(len(self.client.get('/party/state').json['queue']),1)
        response=self.client.post('/party/api/ips/v1/status',headers=self.headers,
                                  json=dict(payload,videoId=A,playbackState='playing'))
        self.assertEqual(response.status_code,200)
        self.assertIs(response.json['accepted'],True)
        self.assertEqual(self.client.get('/party/state').json['queue'],[])

    def test_sync_boolean_contract_including_numeric_bool(self):
        for field in ('offlineFallback','localEmergency','fallbackPending','crossfadeCapable','crossfadeActive'):
            for value in (False, True, 0, 1, 0.0, 1.0):
                result=self.sync(**{field:value})
                self.assertEqual(result.status_code,200,(field,value,result.json))
                self.assertIsInstance(result.json['reconnectAccepted'],bool)
                self.assertIsInstance(result.json['activePlayer'],bool)
                self.assertIsInstance(result.json['config']['automatic'],bool)
            for value in (2, 'true', [], None):
                self.assertEqual(self.sync(**{field:value}).status_code,400,(field,value))


class CrudTests(unittest.TestCase):
    setUp = fixtures.ManagementTests.setUp
    tearDown = fixtures.ManagementTests.tearDown
    post = fixtures.ManagementTests.post
    login = fixtures.ManagementTests.login
    event = fixtures.ManagementTests.event

    def row(self,table,where='1=1'):
        db=sqlite3.connect(self.config['SQLITE_TEST_PATH']); db.row_factory=sqlite3.Row
        try:return dict(db.execute('SELECT * FROM '+table+' WHERE '+where).fetchone())
        finally:db.close()

    def test_edit_and_delete_site(self):
        site=self.row('sites')
        self.assertEqual(self.post(self.client,'/manage',action='site_edit',target=site['id'],name='New site',domains='localhost\nsecond.test').status_code,302)
        self.assertEqual(self.client.get('/',base_url='http://second.test').status_code,200)
        self.assertEqual(self.post(self.client,'/manage',action='site_delete',target=site['id'],confirm='yes').status_code,302)

    def test_site_with_event_cannot_delete(self):
        self.event()
        self.assertEqual(self.post(self.client,'/manage',action='site_delete',target=self.row('sites')['id'],confirm='yes').status_code,409)

    def test_edit_user_password_and_delete(self):
        self.post(self.client,'/manage',action='user',username='test-user',password='long-test-password')
        user=self.row('users',"username='test-user'")
        self.assertEqual(self.post(self.client,'/manage',action='user_edit',target=user['id'],username='renamed',password='a-new-password-long').status_code,302)
        client=self.app.test_client()
        self.assertEqual(self.login(client,'renamed','a-new-password-long').status_code,302)
        self.assertEqual(self.post(self.client,'/manage',action='user_delete',target=user['id'],confirm='yes').status_code,302)
        self.assertEqual(client.get('/party/settings').status_code,302)

    def test_password_minimum_eight(self):
        self.assertEqual(self.post(self.client,'/manage',action='user',username='eight',password='12345678').status_code,302)
        self.assertEqual(self.post(self.client,'/manage',action='user',username='seven',password='1234567').status_code,400)
        uid=self.row('users',"username='eight'")['id']
        self.assertEqual(self.post(self.client,'/manage',action='user_edit',target=uid,username='eight',password='abcdefgh').status_code,302)
        client=self.app.test_client()
        self.assertEqual(self.login(client,'eight','abcdefgh').status_code,302)

    def test_revoke_and_named_membership(self):
        self.event()
        self.post(self.client,'/manage',action='user',username='named-user',password='long-test-password')
        uid=self.row('users',"username='named-user'")['id'];eid=self.row('events')['id']
        self.post(self.client,'/manage',action='grant',user=uid,scope=eid,role='event')
        body=self.client.get('/manage').get_data(as_text=True)
        self.assertIn('named-user</strong>',body)
        self.assertIn('Eventbeheerder: Site A / Testevent',body)
        client=self.app.test_client();self.login(client,'named-user','long-test-password')
        self.assertEqual(client.get('/party/settings').status_code,200)
        self.post(self.client,'/manage',action='revoke',user=uid,scope=eid,role='event')
        self.assertEqual(client.get('/party/settings').status_code,403)

    def test_global_admin_delete_prohibited(self):
        self.assertEqual(self.post(self.client,'/manage',action='user_delete',target=self.row('users')['id'],confirm='yes').status_code,409)

    def test_delete_event_removes_runtime(self):
        self.event();self.client.get('/party/state')
        eid=self.row('events')['id']
        self.assertEqual(self.post(self.client,'/manage',action='event_delete',target=eid,confirm='yes').status_code,302)
        self.assertEqual(self.client.get('/party/').status_code,404)

    def test_alpha1_schema_upgrade_retains_data(self):
        from app import create_app
        self.event()
        db=sqlite3.connect(self.config['SQLITE_TEST_PATH'])
        try:
            db.execute('DROP TABLE event_runtime')
            db.execute('UPDATE schema_version SET version=1')
            db.commit()
        finally:db.close()
        app=create_app(self.config)
        self.assertEqual(self.row('schema_version')['version'],4)
        client=app.test_client();self.login(client)
        self.assertIn(b'Testevent',client.get('/party/settings').data)

    def test_site_default_redirect_and_clear(self):
        self.event()
        eid=self.row('events')['id']
        self.assertEqual(self.post(self.client,'/site/settings',default_event=eid).status_code,302)
        guest=self.app.test_client()
        self.assertEqual(guest.get('/').location,'/party/')
        self.post(self.client,'/site/settings',default_event='')
        self.assertEqual(guest.get('/').status_code,200)
        self.assertNotIn('Testevent',guest.get('/').get_data(as_text=True))

    def test_site_default_rejects_foreign_event(self):
        self.event()
        self.post(self.client,'/manage',action='site',name='Other',domain='other.test')
        self.login(self.client,host='other.test',path='/site/login')
        self.assertEqual(self.post(self.client,'/site/settings',host='other.test',default_event=self.row('events')['id']).status_code,400)

    def test_site_manager_can_choose_default_event_manager_cannot(self):
        self.event()
        self.post(self.client,'/manage',action='user',username='manager',password='12345678')
        uid=self.row('users',"username='manager'")['id'];site=self.row('sites')['id'];eid=self.row('events')['id']
        self.post(self.client,'/manage',action='grant',user=uid,scope=eid,role='event')
        client=self.app.test_client();self.login(client,'manager','12345678',path='/site/login')
        self.assertEqual(client.get('/site/settings').status_code,403)
        self.post(self.client,'/manage',action='grant',user=uid,scope=site,role='site')
        self.assertEqual(self.post(client,'/site/settings',default_event=eid).status_code,302)
        self.assertEqual(self.app.test_client().get('/').location,'/party/')

    def test_deleting_default_event_clears_redirect(self):
        self.event();eid=self.row('events')['id']
        self.post(self.client,'/site/settings',default_event=eid)
        self.post(self.client,'/manage',action='event_delete',target=eid,confirm='yes')
        self.assertEqual(self.app.test_client().get('/').status_code,200)
