#!/usr/bin/env python3
"""Restore persistent device settings before NetworkManager starts."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

BOOT = Path('/boot/firmware') if Path('/boot/firmware/ips-monitor').exists() else Path('/boot')
STATE = BOOT/'ips-monitor'
CONNECTIONS = Path('/etc/NetworkManager/system-connections')
LEGACY = STATE/'network-connections'
SAVED = STATE/'nm-profiles-v2'
DISPLAY_RUNTIME = Path('/run/ips-display-mode')


def durable_write(path, data):
    """Replace a file only after flushing its contents and persist the rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o600)
        os.replace(name, path)
        try:
            directory = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            pass
        # The boot partition is FAT and has no journal. Flush its metadata too.
        if hasattr(os, 'sync'):
            os.sync()
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_monitor_state(path):
    import json
    def read(candidate):
        try:
            value = json.loads(candidate.read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}
    primary = read(path)
    backup = read(path.with_name(path.name + '.previous'))
    if primary.get('secret'):
        return primary
    if backup.get('secret'):
        return backup
    return primary


def save_monitor_state(path, value):
    import json
    data = json.dumps(value, sort_keys=True)
    previous = read_monitor_state(path)
    if previous == value and path.exists():
        # A damaged primary may have been recovered from the backup.
        try:
            if json.loads(path.read_text(encoding='utf-8')) == value:
                return
        except (OSError, ValueError):
            pass
    backup = path.with_name(path.name + '.previous')
    if previous.get('secret'):
        durable_write(backup, json.dumps(previous, sort_keys=True))
    durable_write(path, data)
    if value.get('secret') and not read_monitor_state(backup).get('secret'):
        durable_write(backup, data)


def restore_monitor_state():
    path = STATE/'state'/'state.json'
    value = read_monitor_state(path)
    if value.get('secret'):
        import json
        try:
            import json as json_module
            primary = json_module.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            primary = {}
        if primary != value:
            durable_write(path, json.dumps(value, sort_keys=True))
        backup = path.with_name(path.name + '.previous')
        if not read_monitor_state(backup).get('secret'):
            durable_write(backup, json.dumps(value, sort_keys=True))


def profiles(directory):
    if not directory.is_dir():
        return []
    return [p for p in directory.iterdir() if p.name.endswith('.nmconnection') and p.is_file() and not p.is_symlink()]


def copy_profile(source, directory):
    target = directory/source.name
    if target.exists() and target.read_bytes() == source.read_bytes():
        return
    fd, name = tempfile.mkstemp(prefix='.ips-', dir=directory)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(source.read_bytes())
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, 0o600)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def real_directory():
    if CONNECTIONS.is_symlink():
        CONNECTIONS.unlink()
    CONNECTIONS.mkdir(parents=True, exist_ok=True)
    CONNECTIONS.chmod(0o700)


def snapshot_profiles():
    # A missing or linked directory must never erase the persistent copy.
    if CONNECTIONS.is_symlink() or not CONNECTIONS.is_dir():
        raise RuntimeError('NetworkManager directory is not a real directory')
    SAVED.mkdir(parents=True, exist_ok=True)
    current = profiles(CONNECTIONS)
    names = {p.name for p in current}
    for path in current:
        copy_profile(path, SAVED)
    for path in profiles(SAVED):
        if path.name not in names:
            path.unlink()
    # Boot filesystems may not support Unix permissions; fstab protects the mount.


def migrate_profiles():
    # Preserve both the old boot store and profiles created by the temporary fix.
    legacy = profiles(LEGACY)
    real_directory()
    if not SAVED.exists():
        for path in legacy:
            if not (CONNECTIONS/path.name).exists():
                copy_profile(path, CONNECTIONS)
    # Existing real profiles take precedence during the first migration.
    snapshot_profiles()


def restore_profiles():
    if not SAVED.exists():
        migrate_profiles()
        return
    real_directory()
    saved = profiles(SAVED)
    names = {p.name for p in saved}
    for path in saved:
        copy_profile(path, CONNECTIONS)
    for path in profiles(CONNECTIONS):
        if path.name not in names:
            path.unlink()


def restore_display_mode():
    source = STATE/'display-mode'
    try:
        mode = source.read_text().strip() if source.is_file() else 'auto'
    except OSError:
        mode = 'auto'
    if mode not in ('720p60', '1080p60', 'auto'):
        mode = 'auto'
    # Openbox runs as ips; the boot partition is accessible only to root.
    target = DISPLAY_RUNTIME
    target.write_text(mode + '\n')
    target.chmod(0o644)


def restore_server_url():
    path = STATE/'server-url'
    if not path.is_file():
        return
    from urllib.parse import urlsplit
    url = path.read_text().strip()
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or any(c.isspace() for c in url):
        raise ValueError('Invalid persistent server URL')
    config = Path('/etc/ips-monitor/config')
    config.parent.mkdir(parents=True, exist_ok=True)
    temporary = config.with_name('config.tmp')
    temporary.write_text('SERVER_URL=' + url + '\n')
    temporary.chmod(0o600)
    temporary.replace(config)


def restore_hostname():
    path = STATE/'hostname'
    if path.is_file():
        name = path.read_text().strip()
        if name:
            subprocess.run(['hostnamectl', 'set-hostname', name], check=True, timeout=30)


def restore_ips_password():
    path = STATE/'ips-password.hash'
    if path.is_file():
        password_hash = path.read_text().strip()
        if password_hash and ':' not in password_hash and '\n' not in password_hash:
            subprocess.run(['usermod', '-p', password_hash, 'ips'], check=True, timeout=30)


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'migrate':
        migrate_profiles()
        restore_monitor_state()
    elif len(sys.argv) > 1 and sys.argv[1] == 'display-mode':
        restore_display_mode()
    elif len(sys.argv) > 1 and sys.argv[1] == 'snapshot':
        snapshot_profiles()
    else:
        restore_profiles()
        restore_monitor_state()
        restore_display_mode()
        restore_server_url()
        restore_hostname()
        restore_ips_password()
