#!/bin/bash
set -euo pipefail
SERVER_URL="${1:?Usage: sudo ./install.sh https://ips-host.example}"
SERVER_URL="${SERVER_URL%/}"
if [[ "$SERVER_URL" != https://* && "$SERVER_URL" != http://* ]]; then echo 'Use a full http(s) URL'; exit 2; fi
apt-get update
apt-get install -y python3 network-manager dnsmasq chromium-browser lightdm xserver-xorg xinit || apt-get install -y python3 network-manager dnsmasq chromium lightdm xserver-xorg xinit
systemctl enable --now NetworkManager
install -d -m 0750 /opt/ips-monitor /etc/ips-monitor /var/lib/ips-monitor
if ! id ips >/dev/null 2>&1; then useradd -m -s /bin/bash -G sudo ips; fi
install -d -o ips -g ips /home/ips/.config
install -d /etc/lightdm/lightdm.conf.d
cat >/etc/lightdm/lightdm.conf.d/50-ips-kiosk.conf <<'EOF'
[Seat:*]
autologin-user=ips
autologin-user-timeout=0
EOF
install -m 0755 agent.py launcher.py /opt/ips-monitor/
install -m 0644 setup.html /opt/ips-monitor/setup.html
cat >/usr/local/bin/ips-chromium <<'EOF'
#!/bin/sh
if command -v chromium-browser >/dev/null 2>&1; then exec chromium-browser "$@"; fi
exec chromium "$@"
EOF
chmod 0755 /usr/local/bin/ips-chromium
cat >/etc/ips-monitor/config <<EOF
SERVER_URL=$SERVER_URL
EOF
cat >/etc/systemd/system/ips-monitor-agent.service <<'EOF'
[Unit]
Description=IPS Raspberry Pi monitor enrollment and Wi-Fi setup
After=NetworkManager.service network-online.target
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
[Install]
WantedBy=multi-user.target
EOF
cat >/etc/systemd/system/ips-monitor-kiosk.service <<'EOF'
[Unit]
Description=IPS event monitor kiosk
After=graphical.target ips-monitor-launcher.service
[Service]
User=ips
Environment=DISPLAY=:0
ExecStart=/usr/local/bin/ips-chromium --kiosk --noerrdialogs --disable-infobars --no-first-run http://127.0.0.1:8765/
Restart=always
RestartSec=5
[Install]
WantedBy=graphical.target
EOF
systemctl daemon-reload
systemctl enable --now ips-monitor-agent.service ips-monitor-launcher.service
systemctl enable ips-monitor-kiosk.service
echo 'Reboot to start the monitor kiosk.'

