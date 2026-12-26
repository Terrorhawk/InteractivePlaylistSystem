#!/usr/bin/env python3
import json, os, secrets, subprocess, threading, time, platform, socket, re, shutil, logging, ipaddress
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
import urllib.request, urllib.error
import restore_state

ROOT=Path('/var/lib/ips-monitor')
STATE=ROOT/'state.json'; SERVER=''; ID=''
BOOT=Path('/boot/firmware') if Path('/boot/firmware/ips-monitor').exists() else Path('/boot')
DEVICE_ID=BOOT/'ips-monitor'/'device-id'
PASSWORD_HASH=BOOT/'ips-monitor'/'ips-password.hash'
SETUP_CODE=f'{secrets.randbelow(1_000_000):06d}'
NETWORK_STARTUP_GRACE=30

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')

def machine_id():
 value=DEVICE_ID.read_text().strip() if DEVICE_ID.exists() else ''
 if not re.fullmatch(r'[0-9a-f]{32}',value):
  previous=restore_state.read_monitor_state(STATE).get('id','')
  value=previous if isinstance(previous,str) and re.fullmatch(r'[a-f0-9]{32,64}',previous) else secrets.token_hex(16)
  restore_state.durable_write(DEVICE_ID,value+'\n')
 return value

def persist_ips_password_hash():
 try:
  line=next(row for row in Path('/etc/shadow').read_text().splitlines() if row.startswith('ips:'))
  value=line.split(':',2)[1]
  if value and value not in ('!','*'):
   PASSWORD_HASH.parent.mkdir(parents=True,exist_ok=True)
   temporary=PASSWORD_HASH.with_suffix('.tmp'); temporary.write_text(value+'\n'); temporary.chmod(0o600); temporary.replace(PASSWORD_HASH)
 except Exception as error:logging.warning('Could not persist the ips password hash: %s',type(error).__name__)
def ensure_user():
 if os.geteuid()!=0:return
 if subprocess.run(['id','ips'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
  subprocess.run(['useradd','-m','-s','/bin/bash','-G','sudo','ips'],check=True)
 if not ROOT.joinpath('ssh-password').exists() and not load().get('secret'):
  words=('pizza','auto','doos','weer','fiets','appel','maan','stoel','water','koffie','groen','zon','boek','raam','brood','kat')
  password='-'.join(secrets.choice(words) for _ in range(4))
  subprocess.run(['chpasswd'],input='ips:'+password,text=True,check=True)
  persist_ips_password_hash()
  ROOT.joinpath('ssh-password').write_text(password); ROOT.joinpath('ssh-password').chmod(0o600)
 subprocess.run(['usermod','-aG','sudo','ips'],check=False)
def load():
 return restore_state.read_monitor_state(STATE)
def save(v):
 restore_state.save_monitor_state(STATE,v)
def enroll():
 # Persist the client-generated secret before contacting the server. A retry
 # after a lost response can authenticate against the same registration.
 pending=ROOT/'enrollment-pending.json'
 pw=ROOT/'ssh-password'
 initial_password=pw.read_text().strip() if pw.exists() else ''
 payload={'id':ID,'name':subprocess.getoutput('hostname')+' monitor','initial_password':initial_password}
 if SERVER.startswith('https://'):
  try:record=json.loads(pending.read_text())
  except (OSError,ValueError):record={}
  if not record:
   record={'id':ID,'server':SERVER,'secret':secrets.token_urlsafe(32)}
   restore_state.durable_write(pending,json.dumps(record))
  if record.get('id')!=ID or record.get('server')!=SERVER or not record.get('secret'):
   raise ValueError('Pending enrollment belongs to another device or server')
  payload['enrollment_secret']=record['secret']
 result=http_json(SERVER+'/api/monitor/v1/enroll',{},'POST',payload)
 if result.get('id')!=ID or not result.get('secret'):
  raise ValueError('Invalid enrollment response')
 save(result)
 if pending.exists():
  pending.unlink()
  if hasattr(os,'sync'):os.sync()
 if pw.exists():pw.unlink()
 return result

def connected():
 try:return subprocess.run(['ip','route','get','1.1.1.1'],capture_output=True,text=True,timeout=3).returncode==0
 except Exception:return False

def command(args, timeout=30):
 try:return subprocess.run(args,capture_output=True,text=True,timeout=timeout).stdout.strip()
 except Exception:return ''

def network_link_active():
 try:
  result=subprocess.run(['nmcli','-t','--escape','no','-f','TYPE,STATE','device','status'],capture_output=True,text=True,timeout=3)
  for row in result.stdout.splitlines():
   fields=row.split(':',1)
   if len(fields)!=2 or fields[0] not in ('wifi','ethernet'):continue
   if fields[1].strip().lower().startswith(('connecting','connected')):return True
 except Exception:pass
 return False
def external_network_active():
 try:
  rows=command(['nmcli','-t','--escape','no','-f','NAME,TYPE,DEVICE','connection','show','--active']).splitlines()
  return any(len(row.split(':',2))==3 and row.split(':',2)[1] in ('802-11-wireless','802-3-ethernet') and row.split(':',2)[0] not in ('Hotspot',) and not row.split(':',2)[0].startswith('IPS-Setup-') for row in rows)
 except Exception:return False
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
 return {'hostname':socket.gethostname(),'model':model or platform.machine(),'serial':serial,'mac':mac,'ip':ip,'network':command(['nmcli','-t','-f','NAME,TYPE,DEVICE','connection','show','--active']).replace('\n',', '),'interface':iface,'os':os_release.get('PRETTY_NAME','Linux'),'os_version':os_release.get('VERSION_ID',''),'monitor_version':monitor_version,'arch':platform.machine(),'ram':memory,'updates':updates,'wifi_profiles_revision':load().get('wifi_profiles_revision','')}

def sync_wifi_profiles(config, state):
 revision=config.get('wifi_profiles_revision','')
 profiles=config.get('wifi_profiles')
 if not revision or not isinstance(profiles,list):return
 revisions=dict(state.get('wifi_profile_revisions',{}))
 try:
  existing=set(command(['nmcli','-t','--escape','no','-g','NAME','connection','show']).splitlines())
  active=set(command(['nmcli','-t','--escape','no','-g','NAME','connection','show','--active']).splitlines())
  if state.get('wifi_profiles_revision')==revision and all(revisions.get(str(p.get('id')))==str(p.get('revision')) and 'ips-wifi-'+str(p.get('id')) in existing for p in profiles):return
  wanted=set(); pending=False
  for profile in profiles:
   profile_id=str(profile.get('id',''))
   ssid=profile.get('ssid',''); password=profile.get('password',''); profile_revision=str(profile.get('revision',''))
   if not re.fullmatch(r'[a-f0-9-]{36}',profile_id) or not ssid or len(ssid.encode('utf-8'))>32 or not profile_revision:raise ValueError('Invalid Wi-Fi profile')
   if password and not (8<=len(password.encode('utf-8'))<=63 or (len(password)==64 and re.fullmatch(r'[a-fA-F0-9]{64}',password))):raise ValueError('Invalid Wi-Fi credential')
   name='ips-wifi-'+profile_id; wanted.add(name)
   if revisions.get(profile_id)==profile_revision and name in existing:continue
   if name in active:
    pending=True; continue
   if name in existing:
    subprocess.run(['nmcli','connection','delete',name],check=True,capture_output=True,text=True,timeout=20)
   args=['nmcli','connection','add','type','wifi','ifname','*','con-name',name,'ssid',ssid,
         'connection.autoconnect','yes','connection.autoconnect-priority','-10',
         '802-11-wireless.hidden','yes' if profile.get('hidden') else 'no']
   if password:args.extend(['wifi-sec.key-mgmt','wpa-psk','wifi-sec.psk',password])
   subprocess.run(args,check=True,capture_output=True,text=True,timeout=30)
   existing.add(name); revisions[profile_id]=profile_revision
  for name in existing:
   match=re.fullmatch(r'ips-wifi-([a-f0-9-]{36})',name)
   if match and name not in wanted:
    if name in active:
     pending=True; continue
    subprocess.run(['nmcli','connection','delete',name],check=True,capture_output=True,text=True,timeout=20)
    revisions.pop(match.group(1),None)
  state['wifi_profile_revisions']=revisions
  if not pending:state['wifi_profiles_revision']=revision
  save(state)
 except Exception:
  # Never include nmcli arguments: they can contain the Wi-Fi passphrase.
  logging.warning('Could not synchronize centrally managed Wi-Fi profiles.')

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

def report_progress(state):
 path=ROOT/'action-progress.json'
 if path.exists():
  value=json.loads(path.read_text())
  if value.get('state')=='running' and re.fullmatch(r'[a-zA-Z0-9-]{1,64}',value.get('id','')):
   transaction_path=BOOT/'ips-monitor'/'update-transaction.json'
   transaction={}
   try:transaction=json.loads(transaction_path.read_text())
   except Exception:pass
   unit='ips-monitor-job-'+value['id']+'.service'
   if transaction.get('id')!=value['id'] and subprocess.run(['systemctl','is-active','--quiet',unit],check=False,timeout=10).returncode:
    value.update(state='failed',message='Opdracht onderbroken; proces draait niet meer.')
    path.write_text(json.dumps(value));path.chmod(0o600)
  try:http_json(SERVER+'/api/monitor/v1/'+ID+'/command-result',state,'POST',value)
  except urllib.error.HTTPError as error:
   if error.code!=409:raise

def run_command(job):
 job_id=job.get('id','')
 if not re.fullmatch(r'[a-zA-Z0-9-]{1,64}',job_id):
  raise ValueError('Command ID required; update server first')
 job_file=ROOT/('job-'+job_id+'.json')
 if job_file.exists():return
 try:
  if job['type']=='software_update':
   update_dir=ROOT/'software-update'
   shutil.rmtree(update_dir,ignore_errors=True)
   update_dir.mkdir(mode=0o700)
   for filename in ('agent.py','launcher.py','jobs.py','setup.html','install.sh','overlay_update.py','restore_state.py',
                    'ips-display.plymouth','ips-display.script',
                    'ips-plymouth-1280x720.png','ips-plymouth-cover.png',
                    'ips-plymouth-track.png','ips-plymouth-fill.png'):
    with urllib.request.urlopen(SERVER+'/api/monitor/v1/software/'+filename,timeout=30) as response:
     (update_dir/filename).write_bytes(response.read())
   with urllib.request.urlopen(SERVER+'/api/monitor/v1/software/version',timeout=30) as response:
    package_version=json.loads(response.read()).get('version','unknown')
   (update_dir/'VERSION').write_text(package_version+'\n')
   job['installer']=str(update_dir/'install.sh')
  job_file.write_text(json.dumps(job));job_file.chmod(0o600)
  subprocess.run(['systemd-run','--unit=ips-monitor-job-'+job_id,'--collect',
                  '--setenv=SERVER_URL='+SERVER,'/usr/bin/python3','/opt/ips-monitor/jobs.py',str(job_file)],
                 check=True,capture_output=True,text=True,timeout=15)
 except Exception:
  value=dict(id=job_id,state='failed',message='Opdracht starten of downloaden mislukt.')
  progress_file=ROOT/'action-progress.json'
  progress_file.write_text(json.dumps(value));progress_file.chmod(0o600)


def start_ap():
 ssid='IPS-Setup-'+ID[-4:]
 try:
  devices=command(['nmcli','-t','--escape','no','-f','DEVICE,TYPE,STATE','device','status']).splitlines()
  wifi=next((line.split(':',2)[0] for line in devices if len(line.split(':',2))==3 and line.split(':',2)[1]=='wifi' and not line.startswith('p2p-')),None)
  if not wifi:raise RuntimeError('NetworkManager reports no Wi-Fi interface')
  logging.info('Starting setup hotspot %s on %s',ssid,wifi)
  # Prevent saved client profiles from immediately reclaiming wlan0 while the
  # setup AP is running. The profile used by the user is re-enabled below.
  profiles=command(['nmcli','-t','--escape','no','-g','NAME,TYPE','connection','show']).splitlines()
  for row in profiles:
   fields=row.split(':',1)
   if len(fields)==2 and fields[1]=='802-11-wireless' and fields[0] not in ('Hotspot',ssid):
    subprocess.run(['nmcli','connection','modify',fields[0],'connection.autoconnect','no'],check=False,capture_output=True,text=True,timeout=10)
  subprocess.run(['nmcli','connection','delete','Hotspot'],check=False,capture_output=True,text=True,timeout=10)
  subprocess.run(['nmcli','connection','delete',ssid],check=False,capture_output=True,text=True,timeout=10)
  result=subprocess.run(['nmcli','connection','add','type','wifi','ifname',wifi,'con-name',ssid,'ssid',ssid,
                        '802-11-wireless.mode','ap','802-11-wireless.band','bg','connection.autoconnect','no',
                        'ipv4.method','shared','ipv4.addresses','192.168.4.1/24','ipv6.method','ignore'],
                       check=True,capture_output=True,text=True,timeout=20)
  logging.info('Created setup AP profile: %s',result.stdout.strip())
  subprocess.run(['nmcli','connection','up',ssid,'ifname',wifi],check=True,capture_output=True,text=True,timeout=40)
  connection=ssid
  active=command(['nmcli','-t','--escape','no','-f','NAME,DEVICE','connection','show','--active'])
  if not any(row.endswith(':'+wifi) and row.split(':',1)[0]==connection for row in active.splitlines()):
   raise RuntimeError('NetworkManager did not activate the setup hotspot')
  enable_portal_redirect(wifi)
  logging.info('Setup hotspot %s is active at http://192.168.4.1:8766',ssid)
  return True
 except Exception as error:
  detail=getattr(error,'stderr','') or str(error)
  logging.error('Could not start Wi-Fi setup hotspot: %s',detail.strip())
  return False

def enable_portal_redirect(iface):
 try:
  subprocess.run(['nft','add','table','ip','ips_portal'],check=False,capture_output=True,text=True,timeout=5)
  subprocess.run(['nft','add','chain','ip','ips_portal','prerouting','{','type','nat','hook','prerouting','priority','dstnat',';','policy','accept',';','}'],check=False,capture_output=True,text=True,timeout=5)
  subprocess.run(['nft','flush','chain','ip','ips_portal','prerouting'],check=True,capture_output=True,text=True,timeout=5)
  subprocess.run(['nft','add','rule','ip','ips_portal','prerouting','iifname',iface,'tcp','dport','80','redirect','to',':8766'],check=True,capture_output=True,text=True,timeout=5)
  logging.info('Captive portal HTTP redirect enabled on %s',iface)
 except Exception as error:logging.error('Could not enable captive portal HTTP redirect on %s: %s',iface,error)

def disable_portal_redirect():
 try:
  existing=subprocess.run(['nft','list','table','ip','ips_portal'],capture_output=True,text=True,timeout=5)
  if existing.returncode==0:
   subprocess.run(['nft','delete','table','ip','ips_portal'],check=True,capture_output=True,text=True,timeout=5)
   logging.info('Captive portal HTTP redirect disabled after network connection')
 except Exception as error:logging.error('Could not disable captive portal HTTP redirect: %s',error)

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
 startup_deadline=time.monotonic()+NETWORK_STARTUP_GRACE
 last_browser_check=0; last_browser_url=''
 state=load()
 if state.get('url'):
  url_file=ROOT/'current-url'
  try:existing_url=url_file.read_text().strip()
  except OSError:existing_url=''
  if existing_url!=state['url']:restore_state.durable_write(url_file,state['url']+'\n')
 if state.pop('wifi_setup',None) is not None:save(state)
 while True:
  state=load()
  if connected():
   if external_network_active():disable_portal_redirect()
   if state.pop('wifi_setup',None) is not None:save(state)
   try:
    if not state.get('secret'):
     state=enroll()
    config=http_json(SERVER+'/api/monitor/v1/'+ID+'/config',state)
    sync_wifi_profiles(config,state)
    try:restore_state.snapshot_profiles()
    except Exception as error:logging.warning('Could not persist NetworkManager profiles: %s',type(error).__name__)
    result=http_json(SERVER+'/api/monitor/v1/'+ID+'/heartbeat',state,'POST',metadata())
    report_progress(state)
    if result.get('command'):
     run_command(result['command'])
    new_url=(config.get('event') or {}).get('url')
    if new_url and new_url != state.get('url'):
     state['url']=new_url; save(state)
    if new_url:
     url_file=ROOT/'current-url'
     try:old_url=url_file.read_text().strip()
     except OSError:old_url=''
     if old_url!=new_url:restore_state.durable_write(url_file,new_url+'\n')
    if new_url and (new_url!=last_browser_url or time.time()-last_browser_check>=60):
     last_browser_url=new_url; last_browser_check=time.time()
     navigate_browser(new_url)
   except urllib.error.HTTPError as error:
    logging.warning('IPS server request failed (HTTP %s); retrying.',error.code)
   except Exception as error:
    logging.warning('IPS synchronization failed (%s); retrying.',type(error).__name__)
  elif time.monotonic()>=startup_deadline and not external_network_active():
   ap_active=any(row.split(':',1)[0].startswith(('Hotspot','IPS-Setup-')) for row in command(['nmcli','-t','--escape','no','-f','NAME,DEVICE','connection','show','--active']).splitlines())
   if not ap_active:
    state['wifi_setup']=bool(start_ap()); save(state)
  time.sleep(15)

class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/status': body=json.dumps({'connected':connected(),'network_link':external_network_active(),'hotspot_active':any(row.split(':',1)[0].startswith(('Hotspot','IPS-Setup-')) for row in command(['nmcli','-t','--escape','no','-f','NAME,DEVICE','connection','show','--active']).splitlines()),'id':ID,'hotspot_ssid':'IPS-Setup-'+ID[-4:],'setup_url':'http://192.168.4.1'}).encode(); typ='application/json'
  elif self.path=='/setup-code':
   if not ipaddress.ip_address(self.client_address[0]).is_loopback:
    self.send_error(403); return
   body=json.dumps({'code':SETUP_CODE}).encode(); typ='application/json'
  elif self.path=='/networks':
   rows=command(['nmcli','-t','--escape','no','-f','SSID','device','wifi','list']).splitlines()
   body=json.dumps(sorted(set(x for x in rows if x))).encode(); typ='application/json'
  else: body=Path('/opt/ips-monitor/setup.html').read_bytes(); typ='text/html; charset=utf-8'
  self.send_response(200); self.send_header('Content-Type',typ); self.end_headers(); self.wfile.write(body)
 def do_POST(self):
  global SETUP_CODE
  fields=parse_qs(self.rfile.read(int(self.headers.get('Content-Length','0'))).decode())
  if not secrets.compare_digest(fields.get('setup_code',[''])[0],SETUP_CODE):
   self.send_error(403,'Setupcode onjuist; neem de code over van het Pi-scherm.'); return
  ssid=fields.get('ssid',[''])[0]; password=fields.get('password',[''])[0]
  if not ssid or len(ssid)>32 or len(password)>128: self.send_error(400); return
  try:
   logging.info('Wi-Fi setup connection requested for SSID %s',ssid)
   subprocess.run(['nmcli','device','wifi','connect',ssid,'password',password],check=True,timeout=40,capture_output=True)
   active=command(['nmcli','-g','GENERAL.CONNECTION','device','show','wlan0'])
   if active and active!='--':subprocess.run(['nmcli','connection','modify',active,'connection.autoconnect','yes'],check=False,capture_output=True,timeout=10)
   subprocess.run(['nmcli','connection','delete','Hotspot'],check=False,capture_output=True)
   subprocess.run(['nmcli','connection','delete','IPS-Setup-'+ID[-4:]],check=False,capture_output=True)
   restore_state.snapshot_profiles()
   disable_portal_redirect()
   SETUP_CODE=f'{secrets.randbelow(1_000_000):06d}'
   logging.info('Wi-Fi connection to %s succeeded; setup hotspot profile removed',ssid)
   self.send_response(200); self.end_headers(); self.wfile.write('Wifi opgeslagen en verbinding gestart. Je kunt dit venster sluiten.'.encode())
  except Exception as error:
   logging.warning('Wi-Fi setup connection failed for SSID %s: %s',ssid,error)
   self.send_error(400,'Wi-Fi aanmelden mislukt')
 def log_message(self,*a):pass
def main():
 global SERVER, ID
 ROOT.mkdir(parents=True,exist_ok=True)
 SERVER=os.environ['SERVER_URL'].rstrip('/')
 ID=machine_id()
 ensure_user()
 threading.Thread(target=poll,daemon=True).start()
 HTTPServer(('0.0.0.0',8766),Handler).serve_forever()

if __name__=='__main__':
 main()
