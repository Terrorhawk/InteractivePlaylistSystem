#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import urllib.request, urllib.error
ROOT=Path('/var/lib/ips-monitor'); URL=ROOT/'current-url'
UPDATE_STATE=(Path('/boot/firmware') if Path('/boot/firmware/ips-monitor').exists() else Path('/boot'))/'ips-monitor'/'update-display.json'
HTML='''<!doctype html><html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;background:#10151d;color:#eef;font:24px system-ui}body{display:grid;place-items:center}#status{text-align:center;padding:24px}#status small{display:block;color:#aab4c4;font-size:16px;margin-top:12px}#update{width:min(900px,90vw);text-align:center;padding:48px;background:#1b2430;border:1px solid #344253;border-radius:22px;box-shadow:0 20px 70px #0006}#update h1{font-size:clamp(34px,5vw,58px);color:#70e1c0;margin:0 0 18px}#update p{font-size:clamp(20px,2.4vw,30px);line-height:1.45;margin:12px 0}#update .hint{font-size:18px;color:#bac7d5}.bar{height:8px;margin:30px auto 0;max-width:620px;background:#344253;border-radius:8px;overflow:hidden}.bar span{display:block;width:35%;height:100%;background:#70e1c0;border-radius:8px;animation:move 2s ease-in-out infinite alternate}@keyframes move{from{transform:translateX(0)}to{transform:translateX(185%)}}</style><div id="status">IPS monitor start op…<small>Netwerkstatus controleren…</small></div><main id="update" hidden><h1 id="update-title">IPS wordt bijgewerkt</h1><p id="update-message">De monitor kan tijdens de update meerdere keren opnieuw starten.</p><p class="hint">Laat de Pi aangesloten op de stroom.</p><div class="bar"><span></span></div></main><iframe id="setup" hidden></iframe><script>let target=__MONITOR_URL__;const params=new URLSearchParams(location.search),preview=params.has('preview'),forceSetup=params.has('setup'),status=document.querySelector('#status'),setup=document.querySelector('#setup'),update=document.querySelector('#update'),updateTitle=document.querySelector('#update-title'),updateMessage=document.querySelector('#update-message');let showingSetup=false;if(forceSetup){setup.src='http://127.0.0.1:8766/';setup.hidden=false;status.hidden=true;showingSetup=true}async function check(){if(preview||forceSetup)return;try{const u=await(await fetch('/update',{cache:'no-store'})).json();if(u.active){update.hidden=false;status.hidden=true;setup.hidden=true;updateTitle.textContent=u.state==='failed'?'Update vereist aandacht':(u.type==='os_update'?'Raspberry Pi OS wordt bijgewerkt':'IPS wordt bijgewerkt');updateMessage.textContent=u.message||'De monitor kan tijdens de update meerdere keren opnieuw starten.';return}update.hidden=true}catch{}try{const n=await(await fetch('/network',{cache:'no-store'})).json();if(!n.network_link){if(!showingSetup){setup.src='http://127.0.0.1:8766/';setup.hidden=false;status.hidden=true;showingSetup=true}return}if(showingSetup){setup.hidden=true;status.hidden=false;showingSetup=false}}catch{}if(!target){try{target=(await(await fetch('/url',{cache:'no-store'})).text()).trim()}catch{}}if(!target)return;try{const r=await fetch('/ready',{cache:'no-store'});if((await r.text()).trim()==='1'){location.replace(target);return}}catch{}status.innerHTML='IPS monitor start op…<small>Monitorpagina niet bereikbaar. Opnieuw proberen…</small>'}if(!target&&!forceSetup){setup.src='http://127.0.0.1:8766/';setup.hidden=false;status.hidden=true;showingSetup=true}check();setInterval(check,3000)</script></html>'''
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/url': body=(URL.read_text() if URL.exists() else '').encode(); typ='text/plain; charset=utf-8'
  elif self.path=='/network':
   try:
    with urllib.request.urlopen('http://127.0.0.1:8766/status',timeout=2) as response: body=response.read()
   except Exception: body=b'{"network_link":false}'
   typ='application/json'
  elif self.path=='/ready':
   url=URL.read_text().strip() if URL.exists() else ''
   try:
    request=urllib.request.Request(url,method='HEAD',headers={'User-Agent':'IPS-Monitor-Launcher'})
    with urllib.request.urlopen(request,timeout=4) as response: ready=200<=response.status<400
   except Exception: ready=False
   body=b'1' if ready else b'0'; typ='text/plain; charset=utf-8'
  elif self.path=='/update':
   try: body=UPDATE_STATE.read_bytes()
   except OSError: body=b'{"active":false}'
   typ='application/json'
  else:
   url=URL.read_text().strip() if URL.exists() else ''
   body=HTML.replace('__MONITOR_URL__',json.dumps(url)).encode(); typ='text/html; charset=utf-8'
  self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
HTTPServer(('127.0.0.1',8765),H).serve_forever()
