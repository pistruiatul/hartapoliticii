#!/bin/bash
# Obtains or renews the Let's Encrypt certificate for origin.<domain> via Route 53 DNS-01
# on the EC2 host (works cleanly with IMDSv2 HopLimit = 1) and reloads Caddy.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

CERT_DIR="/etc/hartapoliticii/certs"
mkdir -p "$CERT_DIR"

/opt/certbot/bin/certbot certonly \
  --dns-route53 \
  --non-interactive \
  --agree-tos \
  --register-unsafely-without-email \
  --keep-until-expiring \
  -d "$ORIGIN_DOMAIN"

LIVE_DIR="/etc/letsencrypt/live/${ORIGIN_DOMAIN}"
install -m 0644 "${LIVE_DIR}/fullchain.pem" "${CERT_DIR}/origin.crt"
install -m 0600 "${LIVE_DIR}/privkey.pem" "${CERT_DIR}/origin.key"

if [ -f /opt/hartapoliticii/docker/compose.prod.yml ] && \
   docker compose -f /opt/hartapoliticii/docker/compose.prod.yml ps --status running caddy | grep -q caddy; then
  # Caddy runs with `admin off`, so restart the container to pick up renewed certs.
  docker compose -f /opt/hartapoliticii/docker/compose.prod.yml restart caddy
fi
