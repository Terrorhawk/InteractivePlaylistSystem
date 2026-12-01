#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json, threading, time, urllib.request
ROOT=Path('/var/lib/ips-monitor'); URL=ROOT/'current-url'; STATE=ROOT/'state.json'
HTML='''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>html,body,iframe{margin:0;width:100%;height:100%;border:0;background:#10151d;color:#eef;font:24px system-ui}body{display:grid;place-items:center}</style><div id="status">Wachten op eventkoppeling…</div><iframe id="screen" hidden></iframe><script>let active='';async function tick(){try{const r=await fetch('/url',{cache:'no-store'});const u=(await r.text()).trim();if(u&&u!==active){active=u;const f=document.querySelector('#screen');f.src=u;f.hidden=false;document.querySelector('#status').hidden=true}else if(!u){const s=document.querySelector('#screen');if(!s.src){s.src='http://127.0.0.1:8766/';s.hidden=false;document.querySelector('#status').hidden=true}}}catch{}setTimeout(tick,5000)}tick()</script>'''
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  body=(URL.read_text() if self.path=='/url' and URL.exists() else HTML).encode()
  self.send_response(200);self.send_header('Content-Type','text/plain; charset=utf-8' if self.path=='/url' else 'text/html');self.end_headers();self.wfile.write(body)
 def log_message(self,*a):pass
HTTPServer(('127.0.0.1',8765),H).serve_forever()
