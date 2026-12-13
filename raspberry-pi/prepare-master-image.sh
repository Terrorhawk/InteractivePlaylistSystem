#!/bin/bash
# Run only when preparing the reusable master image, before shutdown and imaging.
set -euo pipefail
if findmnt -n -o FSTYPE / | grep -qx overlay; then
  echo 'Disable the RAM overlay and reboot before preparing the master image; run this script again afterward.' >&2
  exit 1
fi
BOOT_MOUNT=/boot/firmware
[[ -d "$BOOT_MOUNT" ]] || BOOT_MOUNT=/boot
PERSIST_ROOT="$BOOT_MOUNT/ips-monitor"
if id -u pi >/dev/null 2>&1; then
  if [ "${SUDO_USER:-}" = pi ]; then
    echo 'Run this from the ips account or root, not from an active pi login.' >&2
    exit 1
  fi
  userdel --remove pi
fi
if [[ -L /var/lib/ips-monitor ]]; then
  rm /var/lib/ips-monitor
else
  rm -rf /var/lib/ips-monitor
fi
rm -rf "$PERSIST_ROOT"
install -d -o root -g root -m 0700 "$PERSIST_ROOT/state" "$PERSIST_ROOT/network-connections"
ln -s "$PERSIST_ROOT/state" /var/lib/ips-monitor
rm -f /etc/machine-id /var/lib/dbus/machine-id
systemd-machine-id-setup
truncate -s 0 /etc/machine-id
if [ -e /var/lib/dbus/machine-id ] && [ ! -L /var/lib/dbus/machine-id ]; then truncate -s 0 /var/lib/dbus/machine-id; fi
passwd -l ips || true
history -c || true
