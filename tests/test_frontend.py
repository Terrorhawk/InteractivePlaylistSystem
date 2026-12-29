"""Rendered scripts must remain valid JavaScript after Jinja extraction."""
from html.parser import HTMLParser
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import test_runtime as fixtures

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node')


class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == 'script' and not dict(attrs).get('src'):
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.current is not None:
            self.parts.append(''.join(self.current))
            self.current = None


@unittest.skipUnless(NODE, 'Node.js is required for JavaScript checks')
class FrontendTests(unittest.TestCase):
    def test_visitor_queue_and_monitor_share_track_metadata(self):
        class Music(fixtures.Music):
            def search(self, *args, **kwargs):
                return [dict(videoId=fixtures.A, title='Requested song',
                             artists=[dict(name='Request artist')], duration='4:07')]

            def get_playlist(self, *args, **kwargs):
                return dict(title='Playlist', tracks=[dict(
                    videoId=fixtures.B, title='Fallback song',
                    artists=[dict(name='Fallback artist')], duration_seconds=184)])

        fixture = fixtures.RuntimeTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.app.config['MUSIC_FACTORY'] = Music
        fixture.post(fixture.client, '/party/fallback', playlist='PLtest', action='add')
        visitor = fixture.app.test_client()
        visitor.get('/party/search?q=requested')
        self.assertEqual(fixture.add(client=visitor).status_code, 200)
        state = visitor.get('/party/api/modern').json
        monitor = visitor.get('/party/monitor/state').json
        for key, title, artist, duration in (
            ('queue', 'Requested song', 'Request artist', 247),
            ('fallback', 'Fallback song', 'Fallback artist', 184),
        ):
            for response in (state, monitor):
                track = response[key][0]
                self.assertEqual(track.get('displayTitle', track['title']), title)
                self.assertEqual(track['artist'], artist)
                self.assertEqual(track['duration'], duration)

        scripts = Scripts()
        scripts.feed(visitor.get('/party/').get_data(as_text=True))
        source = next(part for part in scripts.parts if 'function appendTrackDetails' in part)
        source = source.split('async function post', 1)[0]
        checks = """
const assert = require('node:assert/strict');
const document = {createElement: () => ({})};
function render(track) {
  const children = [];
  appendTrackDetails({append(node) { children.push(node.textContent); }}, track);
  return children;
}
assert.deepEqual(render(state.queue[0]), ['Requested song', 'Request artist · 4:07']);
assert.deepEqual(render(state.fallback[0]), ['Fallback song', 'Fallback artist · 3:04']);
assert.deepEqual(render({title: 'Unknown details'}), ['Unknown details']);
"""
        result = subprocess.run([NODE], input=(source+'\nconst state = '+json.dumps(state)+';\n'+checks).encode('utf-8'), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8'))

    def test_rendered_scripts_in_both_languages(self):
        fixture = fixtures.RuntimeTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        from app import create_app
        for language in ('nl', 'en'):
            app = create_app(dict(fixture.config, LANGUAGE=language, MUSIC_FACTORY=fixtures.Music))
            client = app.test_client()
            fixture.login(client)
            for path in ('/manage/login', '/manage?tab=screens', '/party/settings', '/party/layout', '/party/messages', '/party/music', '/party/monitor'):
                with self.subTest(language=language, path=path):
                    response = (app.test_client() if path == '/manage/login' else client).get(path)
                    self.assertEqual(response.status_code, 200)
                    scripts = Scripts()
                    scripts.feed(response.get_data(as_text=True))
                    for source in scripts.parts:
                        result = subprocess.run([NODE, '--check'], input=source.encode('utf-8'), capture_output=True)
                        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8'))

    def test_pi_install_command_uses_current_server_and_quotes_arguments(self):
        source = (ROOT / 'templates/screen_install_help.js').read_text(encoding='utf-8').split('\n(()=>{', 1)[0]
        checks = r'''
const assert = require('node:assert/strict');
for (const origin of ['https://vote.example.test','http://192.168.0.17:8044']) {
 const result=screenInstallCommand(origin+'/');
 assert.equal(result.origin,origin);
 assert.ok(result.command.includes("'"+origin+"/api/monitor/v1/software/install.sh'"));
 assert.ok(result.command.includes('work_dir="$(mktemp -d)" &&'));
 assert.ok(result.command.includes('curl -fsSL -o "$work_dir/install.sh" -- '));
 assert.ok(result.command.endsWith("sudo bash \"$work_dir/install.sh\" '"+origin+"'"));
}
for (const value of ['javascript:alert(1)','https://user:pass@example.test','https://example.test/manage','https://example.test/?x=1','https://example.test/#bad','file:///tmp/test']) {
 assert.throws(()=>screenInstallCommand(value));
}
assert.ok(screenInstallCommand("https://pi'host.test").command.includes(String.fromCharCode(39,92,39,39)));
'''
        result = subprocess.run([NODE], input=(source+checks).encode('utf-8'), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8'))

    def test_monitor_clock_uses_monotonic_time_and_fastest_sample(self):
        source = (ROOT / 'templates/monitor_clock.js').read_text(encoding='utf-8')
        checks = '''
const assert = require('node:assert/strict');
let monotonic=0, wall=10000;
const clock=createMonitorClock(()=>monotonic,()=>wall);
assert.equal(clock.now(),10000);
assert.equal(clock.synchronized,false);
assert.equal(clock.sample(20000,0,20),true);
assert.equal(clock.now(),19990);
wall=900000; monotonic=100;
assert.equal(clock.now(),20090);
clock.sample(20200,100,300); // Slower measurement must not replace the first.
assert.equal(clock.now(),20090);
clock.sample(20103,100,104); // Faster measurement improves the offset.
assert.equal(clock.now(),20101);
assert.equal(clock.synchronized,true);
for(const args of [[NaN,0,1],[0,2,1],[0,0,2001]]) assert.equal(clock.sample(...args),false);
assert.equal(clock.now(),20101);
'''
        result = subprocess.run([NODE], input=(source+checks).encode('utf-8'), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8'))

    def test_monitor_renders_crossfade_and_expires_cached_transition(self):
        fixture=fixtures.RuntimeTests();fixture.setUp();self.addCleanup(fixture.tearDown)
        scripts=Scripts();scripts.feed(fixture.client.get('/party/monitor').get_data(as_text=True))
        source=next(source for source in scripts.parts if 'const monitorClock =' in source)
        checks=r"""
const assert=require('node:assert/strict'),vm=require('node:vm');
class Element {
 constructor(){this.dataset={};this.children=[];this.style={values:{},setProperty(key,value){this.values[key]=value}};this.classList={values:new Set(),toggle(key,on){if(on)this.values.add(key);else this.values.delete(key)},add(key){this.values.add(key)},remove(key){this.values.delete(key)},contains(key){return this.values.has(key)}};}
 replaceChildren(...children){this.children=children} append(...children){this.children.push(...children)}
 addEventListener(){} removeAttribute(){} getAttribute(){return null} contains(child){return this.children.includes(child)}
}
const elements={},element=id=>elements[id]??(elements[id]=new Element());
const sandbox={now:4000,document:{body:element('body'),documentElement:element('html'),getElementById:element,createElement:()=>new Element(),addEventListener(){}},
 performance:{now:()=>4000},location:{protocol:'https:'},celebration(){},localStorage:{getItem:()=>null,setItem(){}},
 requestAnimationFrame(){},setTimeout(){},clearTimeout(){},setInterval(){},AbortController,fetch:()=>new Promise(()=>{})};
sandbox.createMonitorClock=()=>({now:()=>sandbox.now,synchronized:true});vm.createContext(sandbox);
vm.runInContext(SOURCE,sandbox);
assert.equal(element('body').classList.contains('monitor-waveform-paused'),true);
vm.runInContext(`state={online:true,connected:true,playing:false,transitioning:true,transitionUntil:8000,title:'First',artist:'Artist',artwork:'cover',
 monitorQr:true,layout:{qr_foreground:'#000000',qr_background:'#ffffff'},queue:[],fallback:[],position:174,duration:180,serverTime:4000};render()`,sandbox);
assert.equal(element('title').textContent,'First');assert.equal(element('artist').hidden,false);
assert.equal(element('artwork').children.length,1);assert.equal(element('idle-status').hidden,true);
assert.equal(element('player-label').textContent,'Nummerovergang');
vm.runInContext(`state.announcement={start:3000,end:5000,live:true,offline:false,message:{id:'notice',title:'No smoking',html:'<b>Inside</b>',image:'',background:'#101418',text:'#ffffff',accent:'#00ff00'}};render()`,sandbox);
assert.equal(element('announcement').hidden,false);assert.equal(element('announcement-title').textContent,'No smoking');
vm.runInContext('renderAnnouncement(state.announcement,4000,true,state)',sandbox);assert.equal(element('announcement').hidden,true);
vm.runInContext('renderAnnouncement(state.announcement,5000,false,state)',sandbox);assert.equal(element('announcement').hidden,true);
vm.runInContext('state.offline=true;render()',sandbox);assert.equal(element('announcement').hidden,true);
vm.runInContext('state.offline=false;state.announcement=null;render()',sandbox);

assert.equal(element('body').classList.contains('monitor-waveform-paused'),false);
for(const mode of ['static','drift','color']){
 vm.runInContext('state.monitorBackground='+JSON.stringify(mode)+';render()',sandbox);
 assert.equal(element('body').dataset.monitorBackground,mode);
 for(const status of ['paused','stopped']) {
  vm.runInContext('state.playbackState='+JSON.stringify(status)+';render()',sandbox);
  assert.equal(element('body').classList.contains('monitor-waveform-paused'),true);
  vm.runInContext("state.playbackState='playing';state.playing=true;render()",sandbox);
  assert.equal(element('body').classList.contains('monitor-waveform-paused'),false);
 }
 vm.runInContext("state.playing=false;state.playbackState='unknown';render()",sandbox);
 assert.equal(element('body').classList.contains('monitor-waveform-paused'),false); // Recognized crossover stays active.

 vm.runInContext("state.layout.glow='#f28a36';state.layout.waveform_secondary='#368cf2';render()",sandbox);
 assert.equal(element('html').style.values['--ips-glow'],'#f28a36');
 assert.equal(element('html').style.values['--ips-waveform_secondary'],'#368cf2');
}

vm.runInContext("state.waveformTiming={driftSeconds:120,colorSeconds:48};state.liveText='Live <test> & muziek';state.online=false;render()",sandbox);
assert.equal(element('html').style.values['--ips-waveform-drift-duration'],'120s');
assert.equal(element('html').style.values['--ips-waveform-color-duration'],'48s');
assert.equal(element('title').textContent,'Live <test> & muziek');
vm.runInContext("state.online=true;state.waveformTiming={driftSeconds:'bad',colorSeconds:0};render()",sandbox);
assert.equal(element('html').style.values['--ips-waveform-drift-duration'],'75s');
assert.equal(element('html').style.values['--ips-waveform-color-duration'],'24s');
sandbox.now=8001;vm.runInContext('render()',sandbox);
assert.equal(element('body').classList.contains('monitor-waveform-paused'),true);
assert.equal(element('title').textContent,'Muziekstatus bijwerken…');assert.equal(element('artist').hidden,true);
assert.equal(element('artwork').children.length,0);assert.equal(element('idle-status').hidden,true);
vm.runInContext("state.transitioning=false;state.transitionPending=true;render()",sandbox);
assert.equal(element('title').textContent,'Muziekstatus bijwerken…');
vm.runInContext("state.transitionPending=false;state.playbackState='paused';render()",sandbox);
assert.equal(element('title').textContent,'Momenteel speelt er niks');assert.equal(element('idle-status').hidden,false);
vm.runInContext("state.playing=true;state.playbackState='playing';state.title='Second';state.artist='Next artist';render()",sandbox);
assert.equal(element('title').textContent,'Second');assert.equal(element('artist').textContent,'Next artist');
""".replace('SOURCE',json.dumps(source))
        result=subprocess.run([NODE],input=checks.encode('utf-8'),capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8'))
