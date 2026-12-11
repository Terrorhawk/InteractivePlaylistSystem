#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import urllib.request
ROOT=Path('/var/lib/ips-monitor'); URL=ROOT/'current-url'
HTML='''<!doctype html><html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;background:#10151d;color:#eef;font:24px system-ui}body{display:grid;place-items:center}#status{text-align:center;padding:24px}#status small{display:block;color:#aab4c4;font-size:16px;margin-top:12px}</style><div id="status">IPS monitor start op…<small>Wachten op netwerkverbinding</small></div><iframe id="setup" hidden></iframe><script>let target=__MONITOR_URL__;const preview=new URLSearchParams(location.search).has('preview'),status=document.querySelector('#status'),setup=document.querySelector('#setup');if(!target){setup.src='http://127.0.0.1:8766/';setup.hidden=false;status.hidden=true}else if(preview){status.innerHTML='Lokale IPS-wachtpagina<small>Monitor: '+target+'</small>'}async function check(){if(preview)return;if(!target){try{target=(await(await fetch('/url',{cache:'no-store'})).text()).trim();if(target){setup.hidden=true;status.hidden=false}}catch{}}if(!target)return;try{const r=await fetch('/ready',{cache:'no-store'});if((await r.text()).trim()==='1'){location.replace(target);return}}catch{}status.innerHTML='IPS monitor start op…<small>Monitorpagina niet bereikbaar. Opnieuw proberen…</small>'}check();setInterval(check,5000)</script></html>'''
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/url': body=(URL.read_text() if URL.exists() else '').encode(); typ='text/plain; charset=utf-8'
  elif self.path=='/ready':
   url=URL.read_text().strip() if URL.exists() else ''
   try:
    request=urllib.request.Request(url,method='HEAD',headers={'User-Agent':'IPS-Monitor-Launcher'})
    with urllib.request.urlopen(request,timeout=4) as response: ready=200<=response.status<400
   except Exception: ready=False
   body=b'1' if ready else b'0'; typ='text/plain; charset=utf-8'
  else:
   url=URL.read_text().strip() if URL.exists() else ''
   body=HTML.replace('__MONITOR_URL__',json.dumps(url)).encode(); typ='text/html; charset=utf-8'
  self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
HTTPServer(('127.0.0.1',8765),H).serve_forever()
