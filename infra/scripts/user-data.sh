#!/bin/bash
# EC2 user-data bootstrap script for Amazon Linux 2023 (x86_64).
# Contains NO secrets: host configuration lives in /etc/hartapoliticii/host.env
# and runtime credentials are fetched from AWS Secrets Manager via IMDSv2.
set -euo pipefail

# 1. Create a 2 GiB swapfile to protect MariaDB during mysqldump and crawler runs.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
  chmod 0600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# 2. Wait for and mount the separate persistent EBS data volume (/dev/xvdf -> NVMe on Nitro).
DATA_DEV=""
for _ in $(seq 1 30); do
  for candidate in /dev/xvdf /dev/nvme1n1; do
    if [ -b "$candidate" ]; then
      DATA_DEV="$candidate"
      break 2
    fi
  done
  sleep 2
done

if [ -n "$DATA_DEV" ]; then
  if ! blkid "$DATA_DEV" >/dev/null 2>&1; then
    mkfs.ext4 -L hpdata "$DATA_DEV"
  fi
  mkdir -p /data
  if ! mountpoint -q /data; then
    UUID="$(blkid -s UUID -o value "$DATA_DEV")"
    grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data ext4 defaults,nofail 0 2" >> /etc/fstab
    mount -a
  fi
fi

mkdir -p /data/mysql /data/smarty-cache /data/images/people /data/images/people_medium /data/images/people_tiny
chown 33:33 /data/smarty-cache
chmod 0755 /data/smarty-cache
mkdir -p /etc/hartapoliticii/certs /run/hartapoliticii
chmod 0700 /run/hartapoliticii

# 3. Install Docker, Docker Compose plugin, git, jq, and Certbot (Route 53 DNS-01) in a host venv.
dnf update -y
dnf install -y docker git jq python3 util-linux

systemctl enable --now docker

mkdir -p /usr/local/lib/docker/cli-plugins
if [ ! -x /usr/local/lib/docker/cli-plugins/docker-compose ]; then
  COMPOSE_VERSION="v2.32.4"
  curl -fsSL "https://github.com/docker/compose/releases/download/${COMPOSE_VERSION}/docker-compose-linux-x86_64" \
    -o /usr/local/lib/docker/cli-plugins/docker-compose
  chmod +x /usr/local/lib/docker/cli-plugins/docker-compose
fi

if [ ! -x /opt/certbot/bin/certbot ]; then
  python3 -m venv /opt/certbot
  /opt/certbot/bin/pip install --upgrade pip
  /opt/certbot/bin/pip install certbot certbot-dns-route53
fi

# 4. Install systemd units for TLS renewal and nightly backups (scripts live in /opt/hartapoliticii/infra/scripts).
cat <<'EOF' > /etc/systemd/system/hartapoliticii-cert-renew.service
[Unit]
Description=Renew origin.hartapoliticii.ro TLS certificate via Route 53 DNS-01
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/hartapoliticii/infra/scripts/renew-origin-cert.sh
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-cert-renew.timer
[Unit]
Description=Run origin TLS renewal check twice daily

[Timer]
OnCalendar=*-*-* 02,14:17:00
RandomizedDelaySec=1800
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-backup.service
[Unit]
Description=Nightly compressed MariaDB backup to encrypted S3
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/hartapoliticii/infra/scripts/backup-db.sh
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-backup.timer
[Unit]
Description=Run nightly MariaDB backup at 03:15 UTC

[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-prune-cache.service
[Unit]
Description=Prune expired Smarty 2 cache files from /data/smarty-cache

[Service]
Type=oneshot
ExecStart=/opt/hartapoliticii/infra/scripts/prune-smarty-cache.sh
EOF

cat <<'EOF' > /etc/systemd/system/hartapoliticii-prune-cache.timer
[Unit]
Description=Prune expired Smarty cache files hourly

[Timer]
OnCalendar=hourly
RandomizedDelaySec=300
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now hartapoliticii-cert-renew.timer hartapoliticii-backup.timer hartapoliticii-prune-cache.timer
