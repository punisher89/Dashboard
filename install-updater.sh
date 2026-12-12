#!/bin/sh
set -eu
[ "$(id -u)" = 0 ]
install -d -m 700 /etc/vless-dashboard/releases
# Recovery uses the last manually installed updater even if a new module cannot import.
install -m 600 "$(dirname "$0")/updater.py" /etc/vless-dashboard/releases/recover.py.new
mv /etc/vless-dashboard/releases/recover.py.new /etc/vless-dashboard/releases/recover.py
install -m 700 "$(dirname "$0")/updater.py" /etc/vless-dashboard/updater.py
install -m 600 "$(dirname "$0")/github_updates.py" /etc/vless-dashboard/github_updates.py
cat >/etc/systemd/system/vless-dashboard-updater.service <<EOF
[Unit]
Description=VLESS Dashboard release installer
RequiresMountsFor=/DATA/AppData/vless-to-http
[Service]
Type=oneshot
ExecStartPre=$(command -v python3) -I /etc/vless-dashboard/releases/recover.py recover
ExecStart=$(command -v python3) /etc/vless-dashboard/updater.py
EOF
cat >/etc/systemd/system/vless-dashboard-updater.timer <<EOF
[Unit]
Description=Check Dashboard update requests
[Timer]
OnBootSec=30s
OnUnitInactiveSec=15s
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now vless-dashboard-updater.timer
