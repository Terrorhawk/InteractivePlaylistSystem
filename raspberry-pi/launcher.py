#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
ROOT=Path('/var/lib/ips-monitor'); URL=ROOT/'current-url'
HTML='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;background:#10151d;color:#eef;font:24px system-ui}body{display:grid;place-items:center}</style><div id="status">Wachten op eventkoppeling…</div><iframe id="setup" hidden></iframe><script>const url=__MONITOR_URL__;if(url){location.replace(url)}else{const f=document.querySelector('#setup');f.src='http://127.0.0.1:8766/';f.hidden=false;document.querySelector('#status').hidden=true;setInterval(async()=>{try{const u=(await(await fetch('/url',{cache:'no-store'})).text()).trim();if(u)location.replace(u)}catch{}},5000)}</script>'''
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  if self.path=='/url': body=(URL.read_text() if URL.exists() else '').encode(); typ='text/plain; charset=utf-8'
  else:
   url=URL.read_text().strip() if URL.exists() else ''
   body=HTML.replace('__MONITOR_URL__',json.dumps(url)).encode(); typ='text/html; charset=utf-8'
  self.send_response(200);self.send_header('Content-Type',typ);self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
HTTPServer(('127.0.0.1',8765),H).serve_forever()
