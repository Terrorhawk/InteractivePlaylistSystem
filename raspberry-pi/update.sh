#!/bin/bash
set -euo pipefail
# Replace monitor agent from the checked-out release bundle.
install -m 0755 /opt/ips-monitor-release/agent.py /opt/ips-monitor/agent.py
install -m 0755 /opt/ips-monitor-release/launcher.py /opt/ips-monitor/launcher.py
systemctl restart ips-monitor-agent.service ips-monitor-launcher.service
