#!/usr/bin/env python3
"""Restore the small set of device settings that must survive a RAM overlay."""
from pathlib import Path
import subprocess

BOOT = Path('/boot/firmware') if Path('/boot/firmware/ips-monitor').exists() else Path('/boot')
STATE = BOOT/'ips-monitor'


def restore_hostname():
    path = STATE/'hostname'
    if not path.is_file():
        return
    name = path.read_text().strip()
    if name:
        subprocess.run(['hostnamectl', 'set-hostname', name], check=True, timeout=30)


def restore_ips_password():
    path = STATE/'ips-password.hash'
    if not path.is_file():
        return
    password_hash = path.read_text().strip()
    if password_hash and ':' not in password_hash and '\n' not in password_hash:
        subprocess.run(['usermod', '-p', password_hash, 'ips'], check=True, timeout=30)


if __name__ == '__main__':
    restore_hostname()
    restore_ips_password()
