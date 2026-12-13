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
BOOT = Path('/boot/firmware') if Path('/boot/firmware/ips-monitor').exists() else Path('/boot')

def persist_ips_password_hash():
    line = next(row for row in Path('/etc/shadow').read_text().splitlines() if row.startswith('ips:'))
    value = line.split(':', 2)[1]
    if value and value not in ('!', '*'):
        target = BOOT/'ips-monitor'/'ips-password.hash'
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix('.tmp')
        temporary.write_text(value+'\n')
        temporary.chmod(0o600)
        temporary.replace(target)

def progress(job, state, message):
    value = dict(id=job['id'], state=state, message=message)
    temp = PROGRESS.with_suffix('.tmp')
    temp.write_text(json.dumps(value))
    temp.chmod(0o600)
    temp.replace(PROGRESS)
    if job.get('type') in ('os_update', 'software_update'):
        try:
            import overlay_update
            current = overlay_update.read_json(overlay_update.DISPLAY)
            if state == 'failed':
                overlay_update.display(job, 'failed', message, active=True, state='failed')
            elif state == 'running' or not current.get('active'):
                overlay_update.display(job, 'updating', message, active=True, state=state)
        except Exception:
            pass
    # The agent also retries this report from disk, including after a restart.
    try:
        auth = json.loads((ROOT/'state.json').read_text())
        request = urllib.request.Request(os.environ['SERVER_URL'].rstrip('/')+'/api/monitor/v1/'+auth['id']+'/command-result',
                    data=json.dumps(value).encode(), headers={'Content-Type':'application/json','Authorization':'Bearer '+auth['secret']}, method='POST')
        with urllib.request.urlopen(request, timeout=8) as response:
            response.read()
    except Exception:
        pass

def run(job, execute=subprocess.run, overlay_transaction=False):
    kind = job['type']
    progress(job, 'running', 'Opdracht wordt uitgevoerd.')
    try:
        if kind == 'os_update':
            progress(job, 'running', 'Pakketlijst bijwerken.')
            execute(['apt-get','update'], check=True, timeout=600)
            progress(job, 'running', 'OS-upgrade bezig. Dit kan enige tijd duren.')
            execute(['apt-get','-y','full-upgrade'], check=True, timeout=7200)
            (ROOT/'os-updates.json').unlink(missing_ok=True)
            if overlay_transaction:
                import overlay_update
                overlay_update.prepare_overlay_reboot(job)
                progress(job, 'running', 'De OS-update is geïnstalleerd. Fase 2 van 2: de RAM-overlay wordt ingeschakeld en de Pi herstart.')
                return 'deferred'
            import overlay_update
            overlay_update.prepare_plain_reboot(job)
            progress(job, 'running', 'OS-update klaar. De Pi start opnieuw op om de update af te ronden.')
            return 'deferred'
        elif kind == 'software_update':
            progress(job, 'running', 'Monitorsoftware installeren.')
            execute(['/bin/bash', str(job['installer']), os.environ['SERVER_URL']], check=True, timeout=7200)
            if overlay_transaction:
                import overlay_update
                overlay_update.prepare_overlay_reboot(job)
                progress(job, 'running', 'De IPS-agent is geïnstalleerd. Fase 2 van 2: de RAM-overlay wordt ingeschakeld en de Pi herstart.')
                return 'deferred'
            message = 'Monitorsoftware bijgewerkt.'
        elif kind == 'reboot':
            execute(['systemd-run','--unit=ips-monitor-reboot-'+job['id'],'--on-active=15s','--collect','/sbin/shutdown','-r','now'], check=True, timeout=15)
            message = 'Herstart ingepland over 15 seconden.'
        elif kind == 'shutdown':
            execute(['systemd-run','--unit=ips-monitor-shutdown-'+job['id'],'--on-active=15s','--collect','/sbin/shutdown','-h','now'], check=True, timeout=15)
            message = 'Uitschakelen ingepland over 15 seconden.'
        elif kind == 'hostname':
            execute(['hostnamectl','set-hostname',job['value']], check=True, timeout=30)
            if execute is subprocess.run:
                target = BOOT/'ips-monitor'/'hostname'
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix('.tmp')
                temporary.write_text(job['value']+'\n')
                temporary.replace(target)
            message = 'Hostname gewijzigd.'
        elif kind == 'password':
            execute(['chpasswd'], input='ips:'+job['value']+'\n', text=True, check=True, timeout=30)
            if execute is subprocess.run:
                persist_ips_password_hash()
            message = 'Wachtwoord gewijzigd.'
        else:
            raise ValueError('Unknown command')
        progress(job, 'succeeded', message)
        return 'complete'
    except Exception as error:
        # Never send subprocess arguments, which can include credentials.
        progress(job, 'failed', 'Uitvoering mislukt ('+type(error).__name__+'). Bekijk het systeemlog op de Pi.')
        return 'failed'


def finish(job_file):
    path = Path(job_file)
    job = json.loads(path.read_text())
    message = 'OS-update afgerond; RAM-overlay is actief.' if job['type'] == 'os_update' else 'IPS-agent bijgewerkt; RAM-overlay is actief.'
    progress(job, 'succeeded', message)
    import overlay_update
    overlay_update.TRANSACTION.unlink(missing_ok=True)
    overlay_update.DISPLAY.unlink(missing_ok=True)
    path.write_text(json.dumps({'id': job['id'], 'type': job['type']}))
    path.chmod(0o600)


def run_from_cli(argv):
    if len(argv) == 3 and argv[1] == '--overlay-apply':
        result = run(json.loads(Path(argv[2]).read_text()), overlay_transaction=True)
        return 0 if result == 'deferred' else 1
    if len(argv) == 3 and argv[1] == '--overlay-complete':
        finish(argv[2])
        return 0
    path = Path(argv[1])
    job = json.loads(path.read_text())
    if job['type'] in ('os_update', 'software_update'):
        import overlay_update
        if overlay_update.overlay_configured():
            progress(job, 'running', 'Update voorbereid. Fase 1 van 2: de Pi herstart tijdelijk zonder RAM-overlay.')
            overlay_update.begin(job, path)
            return 0
    result = run(job)
    if result == 'deferred':
        return 0
    if result == 'failed':
        return 1
    path.write_text(json.dumps({'id': job['id'], 'type': job['type']}))
    path.chmod(0o600)
    return 0

if __name__ == '__main__':
    raise SystemExit(run_from_cli(sys.argv))
