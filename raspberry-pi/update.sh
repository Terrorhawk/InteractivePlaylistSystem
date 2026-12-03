#!/bin/bash
set -euo pipefail
# Compatibility entry point: use the complete installer and preserve the configured server.
source /etc/ips-monitor/config
exec /bin/bash /opt/ips-monitor-release/install.sh "$SERVER_URL"
