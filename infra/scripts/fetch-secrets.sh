#!/bin/bash
# Fetches runtime credentials from AWS Secrets Manager via EC2 IMDSv2 and writes
# strictly scoped, root-only (0600) per-container env files in /run/hartapoliticii/.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

umask 077
mkdir -p /run/hartapoliticii
chmod 0700 /run/hartapoliticii

get_secret() {
  aws secretsmanager get-secret-value \
    --region "$AWS_REGION" \
    --secret-id "$1" \
    --query SecretString \
    --output text
}

ORIGIN_SECRET="$(get_secret "$ORIGIN_SECRET_ARN")"
DB_ROOT_PASS="$(get_secret "$DB_ROOT_SECRET_ARN")"
DB_WEB_PASS="$(get_secret "$DB_WEB_SECRET_ARN")"
DB_CRAWLER_PASS="$(get_secret "$DB_CRAWLER_SECRET_ARN")"

# Generate WordPress keys/salts once on the encrypted /data volume (WP logins are disabled).
if [ ! -f /data/wp-salts.env ]; then
  {
    for key in \
      WP_AUTH_KEY WP_SECURE_AUTH_KEY WP_LOGGED_IN_KEY WP_NONCE_KEY \
      WP_AUTH_SALT WP_SECURE_AUTH_SALT WP_LOGGED_IN_SALT WP_NONCE_SALT; do
      printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
    done
  } > /data/wp-salts.env
  chmod 0600 /data/wp-salts.env
fi

# Generate Ingest API bearer token once on the encrypted /data volume ($0/mo, internal-only).
if [ ! -f /data/ingest-api-token.env ]; then
  printf 'INGEST_API_TOKEN=%s\n' "$(openssl rand -hex 32)" > /data/ingest-api-token.env
  chmod 0600 /data/ingest-api-token.env
fi

# 1. Caddy only receives X-Origin-Secret.
cat <<EOF > /run/hartapoliticii/caddy.env
ORIGIN_SECRET=${ORIGIN_SECRET}
EOF

# 2. Web container only receives read-only hp_web creds + WordPress salts.
{
  cat <<EOF
DB_HOST=db
DB_USER=hp_web
DB_PASS=${DB_WEB_PASS}
DB_NAME=hartapoliticii
EOF
  cat /data/wp-salts.env
} > /run/hartapoliticii/web.env

# 3. MariaDB container only receives root password and DB name.
cat <<EOF > /run/hartapoliticii/db.env
MARIADB_ROOT_PASSWORD=${DB_ROOT_PASS}
MARIADB_DATABASE=hartapoliticii
EOF

# 4. Ingest API container (app_internal only) is the sole holder of RW hp_crawler creds.
{
  cat <<EOF
DB_HOST=db
DB_USER=hp_crawler
DB_PASS=${DB_CRAWLER_PASS}
DB_NAME=hartapoliticii
EOF
  cat /data/ingest-api-token.env
} > /run/hartapoliticii/ingest-api.env

# 5. Crawler container (internet egress) receives ONLY the internal API URL, bearer token,
#    and optional TypeSafe AI JEV key (zero DB creds).
TYPESAFE_API_KEY="$(aws ssm get-parameter \
  --region "$AWS_REGION" \
  --name /hartapoliticii/typesafe-api-key \
  --with-decryption \
  --query Parameter.Value \
  --output text 2>/dev/null || true)"
{
  cat <<EOF
INGEST_API_URL=http://ingest-api:8000
SCRAPER_CACHE_DIR=/data/crawler-cache
SCRAPER_IMAGES_DIR=/data/images
EOF
  if [ -n "$TYPESAFE_API_KEY" ]; then
    printf 'TYPESAFE_API_KEY=%s\n' "$TYPESAFE_API_KEY"
  fi
  cat /data/ingest-api-token.env
} > /run/hartapoliticii/crawler.env

chmod 0600 /run/hartapoliticii/*.env
echo "Updated per-container runtime env files in /run/hartapoliticii/."
