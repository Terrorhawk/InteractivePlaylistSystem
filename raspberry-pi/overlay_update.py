#!/usr/bin/env python3
"""Manage the two-reboot OverlayFS update transaction."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

BOOT = Path('/boot/firmware') if Path('/boot/firmware/cmdline.txt').exists() else Path('/boot')
ROOT = Path('/var/lib/ips-monitor')
PERSIST = BOOT / 'ips-monitor'
TRANSACTION = PERSIST / 'update-transaction.json'
DISPLAY = PERSIST / 'update-display.json'


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    subprocess.run(['sync'], check=False, timeout=30)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def cmdline_path():
    path = BOOT / 'cmdline.txt'
    if not path.is_file():
        raise RuntimeError(f'Kernel command line file not found: {path}')
    return path


def overlay_configured():
    return any(token.startswith('overlayroot=tmpfs') for token in cmdline_path().read_text().split())


def overlay_active():
    result = subprocess.run(['findmnt', '-n', '-o', 'FSTYPE', '/'], capture_output=True,
                            text=True, timeout=10, check=False)
    return result.returncode == 0 and result.stdout.strip() == 'overlay'


def set_overlay(enabled):
    mount = str(BOOT)
    options = subprocess.run(['findmnt', '-n', '-o', 'OPTIONS', '--target', mount],
                             capture_output=True, text=True, timeout=10, check=True).stdout.strip().split(',')
    if 'ro' in options:
        subprocess.run(['mount', '-o', 'remount,rw', mount], check=True, timeout=20)
    path = cmdline_path()
    tokens = path.read_text(encoding='utf-8').split()
    tokens = [token for token in tokens if not token.startswith('overlayroot=')]
    if enabled:
        tokens.insert(0, 'overlayroot=tmpfs')
    temporary = path.with_name(path.name + '.ips-tmp')
    with temporary.open('w', encoding='utf-8', newline='') as stream:
        stream.write(' '.join(tokens) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    subprocess.run(['sync'], check=False, timeout=30)


def display(job, phase, message, active=True, state='running'):
    atomic_json(DISPLAY, {
        'active': active,
        'state': state,
        'type': job.get('type', 'software_update'),
        'id': job.get('id', ''),
        'phase': phase,
        'message': message,
        'updated_at': int(time.time()),
    })


def fail(transaction, message):
    transaction['phase'] = 'failed'
    transaction['error'] = message
    atomic_json(TRANSACTION, transaction)
    display(transaction, 'failed', message, active=True, state='failed')
    return 1


def reboot(job_id):
    subprocess.run([
        'systemd-run', '--unit=ips-monitor-reboot-' + job_id,
        '--on-active=15s', '--collect', '/sbin/shutdown', '-r', 'now'
    ], check=True, timeout=15)


def begin(job, job_file):
    if TRANSACTION.exists():
        raise RuntimeError('Another persistent update transaction already exists')
    transaction = {
        'id': job['id'], 'type': job['type'], 'job_file': str(Path(job_file).resolve()),
        'phase': 'apply', 'attempts': 0,
    }
    atomic_json(TRANSACTION, transaction)
    display(job, 'restart-1', 'De Pi start opnieuw op om de update veilig uit te voeren. Dit is fase 1 van 2.',
            active=True)
    set_overlay(False)
    reboot(job['id'])


def prepare_overlay_reboot(job):
    transaction = read_json(TRANSACTION)
    if transaction.get('id') != job.get('id'):
        raise RuntimeError('Update transaction does not match the running job')
    transaction['phase'] = 'verify'
    atomic_json(TRANSACTION, transaction)
    display(job, 'restart-2', 'De installatie is klaar. De Pi start opnieuw op met de RAM-overlay actief (fase 2 van 2).',
            active=True)
    set_overlay(True)
    reboot(job['id'])


def prepare_plain_reboot(job):
    transaction = {
        'id': job['id'], 'type': job['type'], 'job_file': str((ROOT / ('job-' + job['id'] + '.json')).resolve()),
        'phase': 'verify-writable', 'attempts': 0,
    }
    atomic_json(TRANSACTION, transaction)
    display(job, 'restart', 'De OS-update is klaar. De Pi start opnieuw op om de update af te ronden.', active=True)
    reboot(job['id'])


def wait_for_route(timeout=300):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = subprocess.run(['ip', 'route', 'get', '1.1.1.1'], capture_output=True,
                                text=True, timeout=5, check=False)
        if result.returncode == 0:
            return True
        time.sleep(3)
    return False


def run_jobs(mode, job_file):
    command = ['/usr/bin/python3', '/opt/ips-monitor/jobs.py', mode, job_file]
    environment = dict(os.environ, IPS_OVERLAY_TRANSACTION='1')
    try:
        for line in Path('/etc/ips-monitor/config').read_text().splitlines():
            key, separator, value = line.partition('=')
            if separator and key == 'SERVER_URL':
                environment['SERVER_URL'] = value.strip().strip('"\'')
                break
    except OSError:
        pass
    return subprocess.run(command, check=False, timeout=7200, env=environment).returncode


def resume():
    transaction = read_json(TRANSACTION)
    if not transaction or transaction.get('phase') == 'failed':
        return 0
    phase = transaction.get('phase')
    if phase == 'apply':
        if overlay_configured():
            if transaction.get('attempts', 0) >= 1:
                return fail(transaction, 'De Pi startte opnieuw op maar de overlay staat nog aan. Update afgebroken; overlay blijft uitgeschakeld.')
            transaction['attempts'] = transaction.get('attempts', 0) + 1
            atomic_json(TRANSACTION, transaction)
            set_overlay(False)
            reboot(transaction['id'])
            return 0
        if not wait_for_route():
            return fail(transaction, 'Geen netwerkroute beschikbaar om de update uit te voeren. Root blijft schrijfbaar voor herstel.')
        result = run_jobs('--overlay-apply', transaction['job_file'])
        if result:
            return fail(transaction, 'De update is mislukt. Root blijft schrijfbaar voor herstel.')
        return 0
    if phase == 'verify':
        if not overlay_active():
            if not overlay_configured() and transaction.get('attempts', 0) < 1:
                transaction['attempts'] = transaction.get('attempts', 0) + 1
                atomic_json(TRANSACTION, transaction)
                set_overlay(True)
                reboot(transaction['id'])
                return 0
            return fail(transaction, 'De update is geïnstalleerd, maar de RAM-overlay startte niet. Root blijft schrijfbaar voor herstel.')
        if transaction.get('id') == 'bootstrap' or transaction.get('type') == 'bootstrap':
            TRANSACTION.unlink(missing_ok=True)
            DISPLAY.unlink(missing_ok=True)
            return 0
        result = run_jobs('--overlay-complete', transaction['job_file'])
        if result:
            return fail(transaction, 'De update is geïnstalleerd, maar de afronding is mislukt.')
        return 0
    if phase == 'verify-writable':
        if overlay_configured() or overlay_active():
            return fail(transaction, 'De OS-update is klaar maar het verwachte schrijfbare herstelpad klopt niet.')
        result = run_jobs('--overlay-complete', transaction['job_file'])
        if result:
            return fail(transaction, 'De OS-update is afgerond, maar de status kon niet worden bijgewerkt.')
        return 0
    return fail(transaction, 'Onbekende fase in de update-transactie.')


def enable_initial():
    if overlay_configured():
        return 0
    transaction = {'id': 'bootstrap', 'type': 'software_update', 'phase': 'verify', 'attempts': 0}
    atomic_json(TRANSACTION, transaction)
    display(transaction, 'restart-1', 'IPS is klaar. De Pi start opnieuw op om de RAM-overlay in te schakelen.',
            active=True)
    set_overlay(True)
    reboot('bootstrap')
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == 'resume':
        raise SystemExit(resume())
    if len(sys.argv) == 2 and sys.argv[1] == 'enable-initial':
        raise SystemExit(enable_initial())
    if len(sys.argv) == 3 and sys.argv[1] == 'begin':
        job = read_json(Path(sys.argv[2]))
        begin(job, sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == 'finish':
        job = read_json(Path(sys.argv[2]))
        prepare_overlay_reboot(job)
    else:
        raise SystemExit('Usage: overlay_update.py resume|enable-initial|begin JOB|finish JOB')
