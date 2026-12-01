#!/usr/bin/env python3
import hashlib, json, os, secrets, subprocess, threading, time, platform, socket, re, shutil
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
import urllib.request, urllib.error

ROOT=Path('/var/lib/ips-monitor'); ROOT.mkdir(parents=True,exist_ok=True)
STATE=ROOT/'state.json'; SERVER=os.environ['SERVER_URL'].rstrip('/')
SETUP_PASS=os.environ.get('SETUP_PASSWORD','ips-screen-setup')

def machine_id():
 p=Path('/etc/machine-id')
 value=p.read_text().strip() if p.exists() else ''
 if len(value)<32:
  value=secrets.token_hex(16); p.write_text(value+'\n')
 return value
ID=machine_id()
def ensure_user():
 if os.geteuid()!=0:return
 if subprocess.run(['id','ips'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
  subprocess.run(['useradd','-m','-s','/bin/bash','-G','sudo','ips'],check=True)
 if not ROOT.joinpath('ssh-password').exists():
  words=('pizza','auto','doos','weer','fiets','appel','maan','stoel','water','koffie','groen','zon','boek','raam','brood','kat')
  password='-'.join(secrets.choice(words) for _ in range(4))
  subprocess.run(['chpasswd'],input='ips:'+password,text=True,check=True)
  ROOT.joinpath('ssh-password').write_text(password); ROOT.joinpath('ssh-password').chmod(0o600)
 subprocess.run(['usermod','-aG','sudo','ips'],check=False)
ensure_user()
def load():
 try:return json.loads(STATE.read_text())
 except Exception:return {}
def save(v):
 tmp=STATE.with_suffix('.tmp'); tmp.write_text(json.dumps(v)); tmp.chmod(0o600); tmp.replace(STATE)
def connected():
 try:return subprocess.run(['ip','route','get','1.1.1.1'],capture_output=True,text=True,timeout=3).returncode==0
 except Exception:return False

def command(args, timeout=30):
 try:return subprocess.run(args,capture_output=True,text=True,timeout=timeout).stdout.strip()
 except Exception:return ''
def metadata():
 iface=command(['sh','-c','ip route get 1.1.1.1 | sed -n "s/.* dev \\([^ ]*\\).*/\\1/p"'])
 ip=command(['sh','-c',f"ip -4 -o addr show {iface} 2>/dev/null | awk '{{print $4}}' | cut -d/ -f1 | head -1"]) if iface else ''
 mac=command(['cat',f'/sys/class/net/{iface}/address']) if iface else ''
 serial=command(['sh','-c',"tr -d '\\0' </proc/device-tree/serial-number 2>/dev/null"])
 model=command(['sh','-c',"tr -d '\\0' </proc/device-tree/model 2>/dev/null"])
 os_release={}
 try:
  for line in Path('/etc/os-release').read_text().splitlines():
   if '=' in line:
    k,v=line.split('=',1); os_release[k]=v.strip('"')
 except Exception:pass
 updates=pending_updates()
 memory=command(['sh','-c',"awk '/MemTotal/ {printf \"%.1f GB\", $2/1024/1024}' /proc/meminfo"])
 try: monitor_version=Path('/opt/ips-monitor/VERSION').read_text().strip()
 except Exception: monitor_version='unknown'
 return {'hostname':socket.gethostname(),'model':model or platform.machine(),'serial':serial,'mac':mac,'ip':ip,'network':command(['nmcli','-t','-f','NAME,TYPE,DEVICE','connection','show','--active']).replace('\n',', '),'interface':iface,'os':os_release.get('PRETTY_NAME','Linux'),'os_version':os_release.get('VERSION_ID',''),'monitor_version':monitor_version,'arch':platform.machine(),'ram':memory,'updates':updates}

def pending_updates():
 cache=ROOT/'os-updates.json'; now=time.time()
 try:
  saved=json.loads(cache.read_text())
  if now-saved.get('checked',0)<21600:return str(saved.get('count','unknown'))
 except Exception:pass
 output=command(['sh','-c','apt-get -s upgrade 2>/dev/null | awk "/^Inst /{n++} END{print n+0}"'],120)
 count=output if output.isdigit() else 'unknown'
 try:cache.write_text(json.dumps({'checked':now,'count':count}))
 except Exception:pass
 return count

def run_command(job):
 kind=job.get('type')
 if kind=='reboot': subprocess.Popen(['shutdown','-r','+1']); return
 if kind=='os_update':
  subprocess.run(['apt-get','update'],check=False,timeout=600)
  result=subprocess.run(['apt-get','-y','full-upgrade'],check=False,timeout=7200)
  if result.returncode==0: subprocess.Popen(['shutdown','-r','+1'])
 elif kind=='hostname':
  value=job.get('value','')
  if re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}',value): subprocess.run(['hostnamectl','set-hostname',value],check=False)
 elif kind=='password':
  value=job.get('value','')
  if value: subprocess.run(['chpasswd'],input='ips:'+value,text=True,check=False)
 elif kind=='software_update':
  update_dir=ROOT/'software-update'
  try:
   shutil.rmtree(update_dir,ignore_errors=True)
   update_dir.mkdir(mode=0o700)
   for filename in ('agent.py','launcher.py','setup.html','install.sh'):
    with urllib.request.urlopen(SERVER+'/api/monitor/v1/software/'+filename,timeout=30) as response:
     (update_dir/filename).write_bytes(response.read())
   with urllib.request.urlopen(SERVER+'/api/monitor/v1/software/version',timeout=30) as response:
    package_version=json.loads(response.read()).get('version','unknown')
   (update_dir/'VERSION').write_text(package_version+'\n')
   runner=update_dir/'run-update.sh'
   runner.write_text('#!/bin/bash\nset -euo pipefail\nsleep 10\nexec /bin/bash "$(dirname "$0")/install.sh" "$1"\n')
   runner.chmod(0o700)
   unit='ips-monitor-software-update-'+secrets.token_hex(4)
   subprocess.run(['systemd-run','--unit='+unit,'--collect','/bin/bash',str(runner),SERVER],
                  check=True,capture_output=True,text=True,timeout=15)
  except Exception:
   shutil.rmtree(update_dir,ignore_errors=True)

def start_ap():
 ssid='IPS-Setup-'+ID[-4:]
 try:
  subprocess.run(['nmcli','device','wifi','hotspot','ifname','wlan0','ssid',ssid,'password',SETUP_PASS],check=True,timeout=15)
  subprocess.run(['nmcli','connection','modify','Hotspot','ipv4.addresses','192.168.4.1/24','ipv4.method','shared'],check=False)
  subprocess.Popen(['dnsmasq','--no-daemon','--interface=wlan0','--bind-interfaces','--dhcp-range=192.168.4.10,192.168.4.100,12h','--address=/#/192.168.4.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 except Exception: pass

def http_json(url, state, method='GET', payload=None):
 data=json.dumps(payload).encode() if payload is not None else None
 headers={'Content-Type':'application/json'}
 if state.get('secret'):headers['Authorization']='Bearer '+state['secret']
 req=urllib.request.Request(url,data=data,headers=headers,method=method)
 with urllib.request.urlopen(req,timeout=8) as r:return json.loads(r.read())

def navigate_browser(url):
 try:
  with urllib.request.urlopen('http://127.0.0.1:9222/json/list',timeout=2) as r: tabs=json.loads(r.read())
  pages=[t for t in tabs if t.get('type')=='page']
  target=urlsplit(url)
  def same_page(candidate):
   current=urlsplit(candidate or '')
   # Reverse proxies may redirect HTTP to HTTPS; that is still the assigned monitor page.
   return (current.netloc.lower(),current.path.rstrip('/') or '/',current.query)==(target.netloc.lower(),target.path.rstrip('/') or '/',target.query)
  if any(same_page(t.get('url')) for t in pages):return True
  # Chromium can report an empty URL while a newly opened tab is still navigating.
  # Avoid opening another tab during that brief window.
  if any(not t.get('url') for t in pages):return False
  req=urllib.request.Request('http://127.0.0.1:9222/json/new?'+quote(url,safe=':/?=&'),method='PUT')
  with urllib.request.urlopen(req,timeout=3) as r: new=json.loads(r.read())
  for tab in pages:
   if tab.get('id')!=new.get('id'):
    try:urllib.request.urlopen('http://127.0.0.1:9222/json/close/'+tab['id'],timeout=2).read()
    except Exception:pass
  return True
 except Exception:return False
def poll():
 while True:
  state=load()
  if connected():
   try:
    if not state.get('secret'):
     pw=ROOT/'ssh-password'
     initial_password=pw.read_text().strip() if pw.exists() else ''
     state=http_json(SERVER+'/api/monitor/v1/enroll',state,'POST',{'id':ID,'name':subprocess.getoutput('hostname')+' monitor','initial_password':initial_password})
     if pw.exists():
      pw.unlink()
     save(state)
    config=http_json(SERVER+'/api/monitor/v1/'+ID+'/config',state)
    result=http_json(SERVER+'/api/monitor/v1/'+ID+'/heartbeat',state,'POST',metadata())
    if result.get('command'):
     run_command(result['command'])
     http_json(SERVER+'/api/monitor/v1/'+ID+'/command-result',state,'POST',{'ok':True})
    new_url=(config.get('event') or {}).get('url')
    if new_url and new_url != state.get('url'):
     state['url']=new_url; save(state)
    if new_url:Path('/var/lib/ips-monitor/current-url').write_text(new_url+'\n')
    if new_url and (new_url != state.get('browser_url') or time.time()-state.get('browser_checked',0)>=60):
     state['browser_url']=new_url
     state['browser_checked']=time.time()
     save(state)
     navigate_browser(new_url)
   except Exception: pass
  elif not state.get('wifi_setup'):
   threading.Thread(target=start_ap,daemon=True).start(); state['wifi_setup']=True; save(state)
  time.sleep(15)

class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/status': body=json.dumps({'connected':connected(),'id':ID}).encode(); typ='application/json'
  elif self.path=='/networks':
   rows=command(['nmcli','-t','--escape','no','-f','SSID','device','wifi','list']).splitlines()
   body=json.dumps(sorted(set(x for x in rows if x))).encode(); typ='application/json'
  else: body=Path('/opt/ips-monitor/setup.html').read_bytes(); typ='text/html; charset=utf-8'
  self.send_response(200); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(body)
 def do_POST(self):
  fields=parse_qs(self.rfile.read(int(self.headers.get('Content-Length','0'))).decode())
  ssid=fields.get('ssid',[''])[0]; password=fields.get('password',[''])[0]
  if not ssid or len(ssid)>32 or len(password)>128: self.send_error(400); return
  try:
   subprocess.run(['nmcli','device','wifi','connect',ssid,'password',password],check=True,timeout=40,capture_output=True)
   subprocess.run(['nmcli','connection','delete','Hotspot'],check=False,capture_output=True)
   self.send_response(200); self.end_headers(); self.wfile.write('Verbonden. Je kunt dit venster sluiten.'.encode())
  except Exception:self.send_error(400,'Wi-Fi aanmelden mislukt')
 def log_message(self,*a):pass
threading.Thread(target=poll,daemon=True).start()
HTTPServer(('0.0.0.0',8766),Handler).serve_forever()
