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
    elif len(sys.argv) > 1 and sys.argv[1] == 'snapshot':
        snapshot_profiles()
    else:
        restore_profiles()
        restore_hostname()
        restore_ips_password()
