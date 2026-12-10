#!/usr/bin/env bash
# Install the OpsMind agent as an unprivileged systemd service (Linux).
# Usage: sudo ./agent/install.sh <backend_url> <enrollment_key>
set -euo pipefail
BACKEND_URL="${1:?backend url}"; KEY="${2:?enrollment key}"
PREFIX=/opt/opsmind-agent
id opsmind >/dev/null 2>&1 || useradd --system --home "$PREFIX" --shell /usr/sbin/nologin opsmind
mkdir -p "$PREFIX"; cp -r "$(dirname "$0")" "$PREFIX/agent"
python3 -m venv "$PREFIX/venv" && "$PREFIX/venv/bin/pip" install -q psutil==6.1.0 httpx==0.28.1
install -d -o opsmind -m 700 /var/lib/opsmind-agent
cat > /etc/opsmind-agent.env <<ENV
OPSMIND_AGENT_BACKEND_URL=$BACKEND_URL
OPSMIND_AGENT_ENROLLMENT_KEY=$KEY
OPSMIND_AGENT_STATE_DIR=/var/lib/opsmind-agent
ENV
chmod 600 /etc/opsmind-agent.env
cat > /etc/systemd/system/opsmind-agent.service <<UNIT
[Unit]
Description=OpsMind monitoring agent
After=network-online.target
[Service]
User=opsmind
EnvironmentFile=/etc/opsmind-agent.env
WorkingDirectory=$PREFIX
ExecStart=$PREFIX/venv/bin/python -m agent.main
Restart=on-failure
RestartSec=5
# least privilege
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/opsmind-agent
CPUQuota=10%
MemoryMax=128M
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload && systemctl enable --now opsmind-agent
echo "opsmind-agent installed and started"
