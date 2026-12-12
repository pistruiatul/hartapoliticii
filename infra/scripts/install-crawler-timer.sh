#!/bin/bash
# Idempotently installs and enables the 12-hour Harta Politicii crawler systemd service/timer
# and prepares /data/crawler-cache on the EC2 host. Safe to run on an existing instance without reboot.
set -euo pipefail

mkdir -p /data/crawler-cache
chown 10002:10002 /data/crawler-cache
chmod 0755 /data/crawler-cache

cat <<'EOF' > /etc/systemd/system/hartapoliticii-crawler.service
[Unit]
Description=Run scheduled Harta Politicii news and parliament scrapers via internal Ingest API
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/hartapoliticii/infra/scripts/run-crawlers.sh
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-crawler.timer
[Unit]
Description=Run Harta Politicii scrapers every 12 hours at 05:00 and 17:00 UTC

[Timer]
OnCalendar=*-*-* 05,17:00:00
RandomizedDelaySec=600
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now hartapoliticii-crawler.timer
echo "Installed and enabled hartapoliticii-crawler.timer (every 12h at 05:00 & 17:00 UTC + up to 10m jitter)."
