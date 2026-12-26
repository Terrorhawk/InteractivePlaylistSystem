#!/usr/bin/env python3
"""Move an IPS monitor to another HTTPS server or recover a lost enrollment."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlsplit

BOOT = Path('/boot/firmware/ips-monitor')
if not BOOT.exists():
    BOOT = Path('/boot/ips-monitor')
ROOT = Path('/var/lib/ips-monitor')
CONFIG = Path('/etc/ips-monitor/config')
JOURNAL = BOOT/'registration-change.json'
DEVICE = BOOT/'device-id'
STATE = ROOT/'state.json'
SERVER = BOOT/'server-url'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.register-tmp')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.chmod(0o600)
    temporary.replace(path)
    if hasattr(os, 'sync'):
        os.sync()


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def validate_url(value):
    value = value.rstrip('/')
    parsed = urlsplit(value)
    if any(c.isspace() or ord(c) < 32 for c in value) or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Gebruik een volledige HTTPS-server-URL zonder credentials, query of fragment.')
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, data=None, secret=None):
    headers = {'Content-Type': 'application/json'}
    if secret:
        headers['Authorization'] = 'Bearer ' + secret
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers=headers, method='POST' if data is not None else 'GET')
    with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as response:
        body = response.read()
        return json.loads(body) if body else {}


def current_url():
    if SERVER.exists():
        return validate_url(SERVER.read_text().strip())
    for line in CONFIG.read_text().splitlines():
        if line.startswith('SERVER_URL='):
            return validate_url(line.split('=', 1)[1].strip().strip('"\''))
    raise ValueError('Geen huidige server ingesteld.')


def apply(change):
    # Repeating this after interruption is safe.
    write(DEVICE, change['new_id'] + '\n')
    write(STATE, json.dumps(change['new_state']))
    write(STATE.with_name(STATE.name + '.previous'), json.dumps(change['new_state']))
    write(SERVER, change['new_url'] + '\n')
    write(CONFIG, 'SERVER_URL=' + change['new_url'] + '\n')
    (ROOT/'current-url').unlink(missing_ok=True)
    change['phase'] = 'applied'
    write(JOURNAL, json.dumps(change))


def cleanup(change, remove_old):
    if remove_old and change.get('old_secret'):
        request(change['old_url'] + '/api/monitor/v1/' + change['old_id'] + '/unenroll', {}, change['old_secret'])
    # Keep no old credentials after successful completion or explicit retention.
    JOURNAL.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('status')
    move = sub.add_parser('move')
    move.add_argument('url')
    move.add_argument('--new-id', action='store_true', help='Nieuwe identiteit bij verloren koppeling')
    move.add_argument('--remove-old', action='store_true', help='Verwijder oude serverregistratie na verificatie')
    resume = sub.add_parser('resume')
    choice = resume.add_mutually_exclusive_group()
    choice.add_argument('--remove-old', action='store_true')
    choice.add_argument('--keep-old', action='store_true', help='Laat oude registratie staan en sluit herstel af')
    args = parser.parse_args()
    if args.action == 'status':
        print('Server:', current_url(), 'Gekoppeld:', bool(read_json(STATE).get('secret')),
              'Open herstelactie:', JOURNAL.exists())
        return
    if os.geteuid() != 0:
        raise SystemExit('Voer dit uit met sudo.')
    if args.action == 'move' and JOURNAL.exists():
        raise SystemExit('Er staat een herstelactie open. Gebruik eerst resume.')
    if args.action == 'resume' and not JOURNAL.exists():
        raise SystemExit('Geen herstelactie gevonden.')
    subprocess.run(['systemctl', 'stop', 'ips-monitor-agent'], check=True)
    try:
        if args.action == 'move':
            url = validate_url(args.url)
            old_url = current_url()
            old_id = DEVICE.read_text().strip()
            old_secret = read_json(STATE).get('secret', '')
            if url == old_url and not args.new_id:
                raise ValueError('De Pi gebruikt deze server al. Gebruik bij verloren koppeling --new-id.')
            if args.remove_old and not old_secret:
                raise ValueError('Oude registratie kan zonder geheim niet worden verwijderd.')
            new_id = secrets.token_hex(16) if args.new_id or args.remove_old else old_id
            result = request(url + '/api/monitor/v1/enroll',
                             {'id': new_id, 'name': socket.gethostname() + ' monitor', 'initial_password': ''})
            if result.get('id') != new_id or not result.get('secret'):
                raise ValueError('Ongeldig registratieantwoord.')
            change = dict(old_url=old_url, old_id=old_id, old_secret=old_secret, new_url=url,
                          new_id=new_id, new_state=result, phase='registered',
                          remove_old=args.remove_old)
            write(JOURNAL, json.dumps(change))
        else:
            change = read_json(JOURNAL)
            if not change.get('new_state', {}).get('secret'):
                raise ValueError('Ongeldig herstelbestand.')
        request(change['new_url'] + '/api/monitor/v1/' + change['new_id'] + '/config',
                secret=change['new_state']['secret'])
        apply(change)
        remove_old = False if getattr(args, 'keep_old', False) else args.remove_old or change.get('remove_old', False)
        cleanup(change, remove_old)
        print('Nieuwe koppeling geverifieerd en opgeslagen.')
        if remove_old and change.get('old_secret'):
            print('Oude registratie verwijderd.')
    finally:
        if not JOURNAL.exists() or read_json(JOURNAL).get('phase') == 'applied':
            subprocess.run(['systemctl', 'start', 'ips-monitor-agent'], check=True)
        else:
            print('Agent blijft gestopt tot register.py resume de wijziging heeft hersteld.')


if __name__ == '__main__':
    try:
        main()
    except urllib.error.HTTPError as error:
        print('HTTP-fout:', error.code, '- controleer de server. Een open herstelactie kan met resume worden hervat.')
        raise SystemExit(1)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print('Registratie mislukt:', type(error).__name__, '- controleer de instellingen en eventuele herstelactie.')
        raise SystemExit(1)
