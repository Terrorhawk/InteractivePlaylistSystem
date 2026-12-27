#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
SERVER_URL="${1:?Usage: sudo ./install.sh https://ips-host.example}"
SERVER_URL="${SERVER_URL%/}"
if [[ "$SERVER_URL" != https://* && "$SERVER_URL" != http://* ]]; then
  echo 'Use a full http(s) URL' >&2
  exit 2
fi

# A standalone copy downloaded with curl has no sibling files. Fetch the
# installer payload from the same server release before changing the system.
for payload in agent.py launcher.py jobs.py setup.html overlay_update.py restore_state.py register.py ips-help display-mode.sh ips-display.plymouth ips-display.script \
  ips-plymouth-1280x720.png ips-plymouth-cover.png ips-plymouth-track.png ips-plymouth-fill.png; do
  if [[ ! -s "$SCRIPT_DIR/$payload" ]]; then
    curl -fsSL "$SERVER_URL/api/monitor/v1/software/$payload" -o "$SCRIPT_DIR/$payload"
  fi
done
if [[ ! -s "$SCRIPT_DIR/VERSION" ]]; then
  version_json="$(curl -fsSL "$SERVER_URL/api/monitor/v1/software/version")"
  version="$(printf '%s\n' "$version_json" | sed -n 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
  if [[ -z "$version" ]]; then
    echo 'Could not read the monitor software version from the server.' >&2
    exit 1
  fi
  printf '%s\n' "$version" >"$SCRIPT_DIR/VERSION"
fi

# Do not let unattended package timers compete with the installer or kiosk.
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer 2>/dev/null || true

apt-get update
apt-get install -y --no-install-recommends \
  chromium dnsmasq network-manager nftables openbox overlayroot plymouth plymouth-themes python3 raspi-config systemd-timesyncd unclutter-xfixes \
  x11-xserver-utils xinit xserver-xorg xserver-xorg-input-libinput \
  xserver-xorg-video-fbdev

# Swap files on the overlay's read-only lower filesystem cannot be activated.
# Use compressed RAM swap so low-memory Pi models keep headroom without SD writes.
install -d -m 0755 /etc/rpi/swap.conf.d
cat >/etc/rpi/swap.conf.d/80-ips-zram.conf <<'EOF'
[Main]
Mechanism=zram

[Zram]
RamMultiplier=0.5
MaxSizeMiB=512
EOF

# Keep the writable boot partition for device state and update staging. Protect
# its files from non-root Linux users while retaining normal firmware access.
BOOT_MOUNT=/boot/firmware
[[ -d "$BOOT_MOUNT" ]] || BOOT_MOUNT=/boot
PERSIST_ROOT="$BOOT_MOUNT/ips-monitor"
python3 - "$BOOT_MOUNT" <<'PYFSTAB'
from pathlib import Path
import sys
mountpoint = sys.argv[1]
path = Path('/etc/fstab')
lines = path.read_text().splitlines()
updated = []
for line in lines:
    fields = line.split()
    if len(fields) >= 4 and fields[1] == mountpoint and not fields[0].startswith('#'):
        options = [x for x in fields[3].split(',') if x and x != 'ro']
        for option in ('fmask=0177', 'dmask=0077'):
            if option not in options:
                options.append(option)
        fields[3] = ','.join(options)
        line = '\t'.join(fields)
    updated.append(line)
path.write_text('\n'.join(updated) + '\n')
PYFSTAB
mount -o remount,rw,fmask=0177,dmask=0077 "$BOOT_MOUNT"
install -d -o root -g root -m 0700 "$PERSIST_ROOT/state" "$PERSIST_ROOT/network-connections"

# State written under /var/lib must survive the tmpfs root overlay. Copy the
# existing state first, including any in-flight update package, then replace
# the path with a symlink to the writable boot partition.
if [[ -L /var/lib/ips-monitor ]]; then
  current_state="$(readlink -f /var/lib/ips-monitor)"
  if [[ "$current_state" != "$PERSIST_ROOT/state" ]]; then
    cp -R --no-preserve=all /var/lib/ips-monitor/. "$PERSIST_ROOT/state/"
    rm /var/lib/ips-monitor
    ln -s "$PERSIST_ROOT/state" /var/lib/ips-monitor
  fi
elif [[ -d /var/lib/ips-monitor ]]; then
  cp -R --no-preserve=all /var/lib/ips-monitor/. "$PERSIST_ROOT/state/"
  rm -rf /var/lib/ips-monitor
  ln -s "$PERSIST_ROOT/state" /var/lib/ips-monitor
else
  ln -s "$PERSIST_ROOT/state" /var/lib/ips-monitor
fi

# Migrate the old symlink after installing restore_state.py below. NetworkManager
# requires a real keyfile directory; the boot partition holds a separate copy.

# The working Pi 2 setup uses FKMS with X11/fbdev. Keep all other boot options intact.
BOOT_CONFIG=/boot/firmware/config.txt
[[ -f "$BOOT_CONFIG" ]] || BOOT_CONFIG=/boot/config.txt
if grep -q '^dtoverlay=vc4-kms-v3d$' "$BOOT_CONFIG"; then
  sed -i 's/^dtoverlay=vc4-kms-v3d$/dtoverlay=vc4-fkms-v3d/' "$BOOT_CONFIG"
elif ! grep -q '^dtoverlay=vc4-fkms-v3d$' "$BOOT_CONFIG"; then
  if grep -q '^\[all\]$' "$BOOT_CONFIG"; then
    sed -i '/^\[all\]$/a dtoverlay=vc4-fkms-v3d' "$BOOT_CONFIG"
  else
    printf '\ndtoverlay=vc4-fkms-v3d\n' >>"$BOOT_CONFIG"
  fi
fi

# No camera is used by the signage player. Raspberry Pi OS otherwise probes
# camera hardware during boot. Add an [all] override so it wins over earlier sections.
sed -i '/^camera_auto_detect=/d' "$BOOT_CONFIG"
printf '\n[all]\ncamera_auto_detect=0\ndisable_splash=1\n' >>"$BOOT_CONFIG"

# Keep boot text visible indefinitely too; X11 blanking is disabled in Openbox autostart.
CMDLINE=/boot/firmware/cmdline.txt
[[ -f "$CMDLINE" ]] || CMDLINE=/boot/cmdline.txt
if grep -q 'consoleblank=' "$CMDLINE"; then
  sed -i 's/consoleblank=[^ ]*/consoleblank=0/' "$CMDLINE"
else
  sed -i '1 s/$/ consoleblank=0/' "$CMDLINE"
fi
# The kiosk has no UART login console. Keep tty1 available for local recovery.
sed -i -E 's/(^|[[:space:]])console=(serial0|ttyAMA0|ttyS0),[^[:space:]]+/\1/g; s/[[:space:]]+/ /g; s/^ //; s/ $//' "$CMDLINE"
for boot_arg in quiet splash plymouth.ignore-serial-consoles vt.global_cursor_default=0; do
  if ! grep -qw -- "$boot_arg" "$CMDLINE"; then
    sed -i "1 s/\$/ $boot_arg/" "$CMDLINE"
  fi
done

# Raspberry Pi OS can generate a permissive Netplan file for NetworkManager.
# Tighten permissions to avoid repeated slow regeneration while NM starts.
for netplan_dir in /etc/netplan /lib/netplan; do
  if [[ -d "$netplan_dir" ]]; then
    find "$netplan_dir" -type f \( -name '*.yaml' -o -name '*.yml' \) -exec chmod 0600 {} +
  fi
done

systemctl enable --now NetworkManager

# Captive portal DNS for shared-mode setup hotspots. The hotspot itself uses
# 192.168.4.1, and the agent redirects HTTP probes to its local setup page.
install -d -m 0755 /etc/NetworkManager/dnsmasq-shared.d
cat >/etc/NetworkManager/dnsmasq-shared.d/ips-captive-portal.conf <<'EOF'
address=/#/192.168.4.1
EOF

# Keep the clock accurate for event countdowns. timesyncd retries when network
# access becomes available and polls again regularly while the Pi is online.
install -d -m 0755 /etc/systemd/timesyncd.conf.d
cat >/etc/systemd/timesyncd.conf.d/ips.conf <<'EOF'
[Time]
NTP=0.pool.ntp.org 1.pool.ntp.org
FallbackNTP=2.pool.ntp.org 3.pool.ntp.org
EOF
timedatectl set-ntp true
systemctl enable --now systemd-timesyncd.service

install -d -m 0750 /opt/ips-monitor /etc/ips-monitor
if ! id ips >/dev/null 2>&1; then useradd -m -s /bin/bash -G sudo ips; fi
usermod -aG sudo ips
install -d -o ips -g ips -m 0750 /home/ips/.config/openbox

# Older agents did not download jobs.py. Bootstrap it during their first upgrade.
if [[ ! -f "$SCRIPT_DIR/jobs.py" ]]; then
  python3 - "$SERVER_URL" "$SCRIPT_DIR/jobs.py" <<'PYJOB'
import sys, urllib.request
with urllib.request.urlopen(sys.argv[1]+'/api/monitor/v1/software/jobs.py', timeout=30) as response:
    data = response.read()
with open(sys.argv[2], 'wb') as output:
    output.write(data)
PYJOB
fi
install -m 0755 "$SCRIPT_DIR/agent.py" "$SCRIPT_DIR/launcher.py" "$SCRIPT_DIR/jobs.py" \
  "$SCRIPT_DIR/overlay_update.py" "$SCRIPT_DIR/restore_state.py" "$SCRIPT_DIR/register.py" /opt/ips-monitor/
install -m 0644 "$SCRIPT_DIR/setup.html" /opt/ips-monitor/setup.html
install -m 0644 "$SCRIPT_DIR/VERSION" /opt/ips-monitor/VERSION
install -m 0755 "$SCRIPT_DIR/ips-help" /usr/local/bin/ips-help
install -m 0755 "$SCRIPT_DIR/display-mode.sh" /usr/local/bin/ips-display-mode
if [[ ! -e "$PERSIST_ROOT/display-mode" ]]; then
  printf '%s\n' 720p60 >"$PERSIST_ROOT/display-mode"
fi
/usr/bin/python3 /opt/ips-monitor/restore_state.py display-mode
install -d -m 0755 /usr/local/share/ips-monitor
install -m 0644 "$SCRIPT_DIR/VERSION" /usr/local/share/ips-monitor/VERSION
cat >/usr/local/bin/ips-register <<'EOF'
#!/bin/sh
exec sudo /usr/bin/python3 /opt/ips-monitor/register.py "$@"
EOF
chmod 0755 /usr/local/bin/ips-register
cat >/etc/profile.d/ips-help.sh <<'EOF'
# Show help only for interactive SSH sessions.
case $- in
  *i*) if [ -n "${SSH_TTY:-}" ] && [ -t 1 ] && command -v ips-help >/dev/null 2>&1; then
         ips-help
       fi ;;
esac
EOF
chmod 0644 /etc/profile.d/ips-help.sh
/usr/bin/python3 /opt/ips-monitor/restore_state.py migrate

# Use the supplied artwork as a Plymouth background. The script theme maps its
# progress sprite to Plymouth's real boot-progress callback from systemd.
PLYMOUTH_THEME=/usr/share/plymouth/themes/ips-display
install -d -m 0755 "$PLYMOUTH_THEME"
install -m 0644 "$SCRIPT_DIR/ips-display.plymouth" "$SCRIPT_DIR/ips-display.script" \
  "$SCRIPT_DIR/ips-plymouth-1280x720.png" "$SCRIPT_DIR/ips-plymouth-cover.png" \
  "$SCRIPT_DIR/ips-plymouth-track.png" "$SCRIPT_DIR/ips-plymouth-fill.png" "$PLYMOUTH_THEME/"
plymouth-set-default-theme ips-display
update-initramfs -u -k "$(uname -r)"

install -d -m 0755 /etc/chromium/policies/managed
cat >/etc/chromium/policies/managed/ips-kiosk.json <<'EOF'
{
  "TranslateEnabled": false,
  "DefaultNotificationsSetting": 2
}
EOF

cat >/etc/ips-monitor/config <<EOF
SERVER_URL=$SERVER_URL
EOF
chmod 0600 /etc/ips-monitor/config
printf '%s\n' "$SERVER_URL" >"$PERSIST_ROOT/server-url"

cat >/usr/local/bin/ips-chromium <<'EOF'
#!/bin/sh
exec chromium "$@"
EOF
chmod 0755 /usr/local/bin/ips-chromium

cat >/etc/systemd/system/ips-monitor-agent.service <<'EOF'
[Unit]
Description=IPS Raspberry Pi monitor enrollment and Wi-Fi setup
After=NetworkManager.service ips-device-state.service ips-overlay-update.service network-online.target
Wants=network-online.target
[Service]
Type=simple
EnvironmentFile=/etc/ips-monitor/config
ExecStart=/usr/bin/python3 /opt/ips-monitor/agent.py
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/ips-monitor-launcher.service <<'EOF'
[Unit]
Description=IPS local monitor URL launcher
After=network.target
[Service]
ExecStart=/usr/bin/python3 /opt/ips-monitor/launcher.py
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/ips-device-state.service <<'EOF'
[Unit]
Description=Restore IPS persistent device settings
After=local-fs.target
Before=NetworkManager.service ssh.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/ips-monitor/restore_state.py
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
EOF

cat >/etc/systemd/system/ips-overlay-update.service <<'EOF'
[Unit]
Description=Apply staged IPS and Raspberry Pi OS updates
After=local-fs.target NetworkManager.service ips-device-state.service
Wants=NetworkManager.service
Before=ips-monitor-agent.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/ips-monitor/overlay_update.py resume
TimeoutStartSec=2h
[Install]
WantedBy=multi-user.target
EOF

# X11 is started directly with startx; raspi-config W1 is a LightDM session selector.
# No desktop environment or display manager is needed for this Openbox-only kiosk.
cat >/home/ips/.xinitrc <<'EOF'
#!/bin/sh
exec /usr/bin/openbox-session
EOF
cat >/home/ips/.bash_profile <<'EOF'
if [ -t 0 ] && [ -z "${DISPLAY:-}" ] && [ "$(tty)" = /dev/tty1 ]; then
  exec startx
fi
EOF

cat >/home/ips/.config/openbox/autostart <<'EOF'
/usr/local/bin/ips-display-mode
xset s off
xset s noblank
xset -dpms
xsetroot -solid '#10151d'
unclutter --timeout 3 --jitter 3 --fork
(
  sleep 2
  while true; do
    /usr/local/bin/ips-chromium --kiosk --hide-scrollbars --noerrdialogs --disable-infobars --no-first-run \
      --disable-translate --disable-notifications --disable-session-crashed-bubble \
      --disable-dev-shm-usage \
      --remote-debugging-port=9222 --remote-debugging-address=127.0.0.1 \
      http://127.0.0.1:8765/ >>/home/ips/kiosk.log 2>&1
    rc=$?
    echo "Chromium exited with status $rc; restarting in 3 seconds" >>/home/ips/kiosk.log
    sleep 3
  done
) &
EOF

chown -R ips:ips /home/ips/.config /home/ips/.xinitrc /home/ips/.bash_profile
chmod 0755 /home/ips/.xinitrc /home/ips/.bash_profile /home/ips/.config/openbox/autostart

# Console auto-login starts the user's .bash_profile, which starts X11/Openbox on tty1.
install -d /etc/systemd/system/getty@tty1.service.d
cat >/etc/systemd/system/getty@tty1.service.d/override.conf <<'EOF'
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin ips --noreset --noclear %I linux
EOF

# Remove the display manager used during earlier kiosk experiments and its greeter.
systemctl disable --now lightdm.service 2>/dev/null || true
apt-get purge -y lightdm lightdm-gtk-greeter
systemctl disable --now ips-monitor-kiosk.service 2>/dev/null || true
rm -f /etc/systemd/system/ips-monitor-kiosk.service \
  /usr/local/bin/ips-kiosk-session /usr/share/xsessions/ips-kiosk.desktop \
  /etc/lightdm/lightdm.conf.d/50-ips-kiosk.conf
rm -rf /etc/lightdm /var/lib/lightdm-data

# Debloat services that are not used by a single-screen kiosk. Keep Avahi for hostname.local.
systemctl disable --now bluetooth.service 2>/dev/null || true
systemctl disable --now dnsmasq.service 2>/dev/null || true

# This appliance does not use cloud-init for configuration. Network enrollment,
# Wi-Fi setup, and remote management are handled by the IPS agent instead.
for unit in cloud-init-local.service cloud-init-main.service cloud-init-network.service \
  cloud-config.service cloud-final.service cloud-init-hotplugd.socket; do
  systemctl disable --now "$unit" 2>/dev/null || true
done

# No serial console, removable-drive automounting, or boot-time wait for the
# network is needed. NetworkManager and the IPS agent handle reconnects.
systemctl mask --now serial-getty@ttyAMA0.service serial-getty@ttyS0.service \
  serial-getty@serial0.service 2>/dev/null || true
systemctl disable --now NetworkManager-wait-online.service 2>/dev/null || true
systemctl disable --now udisks2.service 2>/dev/null || true
systemctl disable --now upower.service 2>/dev/null || true

# Package refresh timers cause periodic background apt runs. OS upgrades are
# initiated from the IPS admin workflow, so leave apt available but stop timers.
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer \
  apt-daily.service apt-daily-upgrade.service 2>/dev/null || true

for package in cloud-init udisks2 upower; do
  if dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q 'install ok installed'; then
    apt-get purge -y "$package"
  fi
done

apt-mark manual chromium dnsmasq network-manager openbox overlayroot plymouth plymouth-themes python3 raspi-config unclutter-xfixes \
  x11-xserver-utils xinit xserver-xorg xserver-xorg-input-libinput \
  xserver-xorg-video-fbdev
apt-get autoremove --purge -y

systemctl daemon-reload
systemctl enable ips-device-state.service ips-overlay-update.service
if [ "${IPS_OVERLAY_TRANSACTION:-0}" != 1 ]; then
  systemctl enable --now ips-monitor-agent.service ips-monitor-launcher.service
  systemctl restart ips-monitor-agent.service ips-monitor-launcher.service
else
  # The update manager is ordered before the agent; don't wait on it from inside
  # its own transaction while enabling services.
  systemctl enable ips-monitor-agent.service ips-monitor-launcher.service
fi
systemctl set-default multi-user.target
systemctl enable getty@tty1.service
systemctl restart getty@tty1.service

# Initial installation migrates state first, then enables root overlay and reboots.
# Transactional software updates are already running in the writable update phase.
if [ "${IPS_OVERLAY_TRANSACTION:-0}" != 1 ]; then
  python3 /opt/ips-monitor/overlay_update.py enable-initial
fi

echo 'Openbox/X11 kiosk is configured for tty1 auto-login; reboot to apply boot video settings.'
