#!/usr/bin/env python3
"""Durable monitor command worker, run by systemd independently of the agent."""
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request

ROOT = Path('/var/lib/ips-monitor')
PROGRESS = ROOT / 'action-progress.json'

def progress(job, state, message):
    value = dict(id=job['id'], state=state, message=message)
    temp = PROGRESS.with_suffix('.tmp')
    temp.write_text(json.dumps(value))
    temp.chmod(0o600)
    temp.replace(PROGRESS)
    # The agent also retries this report from disk, including after a restart.
    try:
        auth = json.loads((ROOT/'state.json').read_text())
        request = urllib.request.Request(os.environ['SERVER_URL'].rstrip('/')+'/api/monitor/v1/'+auth['id']+'/command-result',
                    data=json.dumps(value).encode(), headers={'Content-Type':'application/json','Authorization':'Bearer '+auth['secret']}, method='POST')
        with urllib.request.urlopen(request, timeout=8) as response:
            response.read()
    except Exception:
        pass

def run(job, execute=subprocess.run):
    kind = job['type']
    progress(job, 'running', 'Opdracht wordt uitgevoerd.')
    try:
        if kind == 'os_update':
            progress(job, 'running', 'Pakketlijst bijwerken.')
            execute(['apt-get','update'], check=True, timeout=600)
            progress(job, 'running', 'OS-upgrade bezig. Dit kan enige tijd duren.')
            execute(['apt-get','-y','full-upgrade'], check=True, timeout=7200)
            (ROOT/'os-updates.json').unlink(missing_ok=True)
            execute(['systemd-run','--unit=ips-monitor-reboot-'+job['id'],'--on-active=15s','--collect','/sbin/shutdown','-r','now'], check=True, timeout=15)
            message = 'OS-upgrade klaar; herstart ingepland over 15 seconden.'
        elif kind == 'software_update':
            progress(job, 'running', 'Monitorsoftware installeren.')
            execute(['/bin/bash', str(job['installer']), os.environ['SERVER_URL']], check=True, timeout=7200)
            message = 'Monitorsoftware bijgewerkt.'
        elif kind == 'reboot':
            execute(['systemd-run','--unit=ips-monitor-reboot-'+job['id'],'--on-active=15s','--collect','/sbin/shutdown','-r','now'], check=True, timeout=15)
            message = 'Herstart ingepland over 15 seconden.'
        elif kind == 'shutdown':
            execute(['systemd-run','--unit=ips-monitor-shutdown-'+job['id'],'--on-active=15s','--collect','/sbin/shutdown','-h','now'], check=True, timeout=15)
            message = 'Uitschakelen ingepland over 15 seconden.'
        elif kind == 'hostname':
            execute(['hostnamectl','set-hostname',job['value']], check=True, timeout=30)
            message = 'Hostname gewijzigd.'
        elif kind == 'password':
            execute(['chpasswd'], input='ips:'+job['value']+'\n', text=True, check=True, timeout=30)
            message = 'Wachtwoord gewijzigd.'
        else:
            raise ValueError('Unknown command')
        progress(job, 'succeeded', message)
    except Exception as error:
        # Never send subprocess arguments, which can include credentials.
        progress(job, 'failed', 'Uitvoering mislukt ('+type(error).__name__+'). Bekijk het systeemlog op de Pi.')

if __name__ == '__main__':
    path = Path(sys.argv[1])
    job = json.loads(path.read_text())
    try:
        run(job)
    finally:
        path.write_text(json.dumps({'id':job['id'], 'type':job['type']}))
        path.chmod(0o600)
