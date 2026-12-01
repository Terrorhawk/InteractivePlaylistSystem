#!/bin/bash
# Run only when preparing the reusable master image, before shutdown and imaging.
set -euo pipefail
if id -u pi >/dev/null 2>&1; then
  if [ "${SUDO_USER:-}" = pi ]; then
    echo 'Run this from the ips account or root, not from an active pi login.' >&2
    exit 1
  fi
  userdel --remove pi
fi
rm -rf /var/lib/ips-monitor
mkdir -p /var/lib/ips-monitor
chmod 0750 /var/lib/ips-monitor
rm -f /etc/machine-id /var/lib/dbus/machine-id
systemd-machine-id-setup
truncate -s 0 /etc/machine-id
if [ -e /var/lib/dbus/machine-id ] && [ ! -L /var/lib/dbus/machine-id ]; then truncate -s 0 /var/lib/dbus/machine-id; fi
passwd -l ips || true
history -c || true
