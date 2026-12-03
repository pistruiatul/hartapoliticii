#!/bin/bash
# Nightly compressed MariaDB backup uploaded to the encrypted, Object-Locked S3 backups bucket.
# Serialized via flock with crawler jobs because legacy MyISAM tables do not support --single-transaction.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

LOCK_FILE="/run/hartapoliticii/db-job.lock"
COMPOSE_FILE="/opt/hartapoliticii/docker/compose.prod.yml"
TIMESTAMP="$(date -u +%Y%m%d-%H%M%S)"
TMP_DUMP="/tmp/hartapoliticii-${TIMESTAMP}.sql.gz"

cleanup() {
  rm -f "$TMP_DUMP"
}
trap cleanup EXIT

exec 9>"$LOCK_FILE"
flock -w 1800 9

DB_ROOT_PASS="$(aws secretsmanager get-secret-value \
  --region "$AWS_REGION" \
  --secret-id "$DB_ROOT_SECRET_ARN" \
  --query SecretString \
  --output text)"

docker compose -f "$COMPOSE_FILE" exec -T \
  -e MYSQL_PWD="$DB_ROOT_PASS" \
  db mysqldump -u root --routines --triggers --events --lock-all-tables hartapoliticii \
  | gzip -9 > "$TMP_DUMP"

aws s3 cp "$TMP_DUMP" "s3://${BACKUPS_BUCKET}/mariadb/hartapoliticii-${TIMESTAMP}.sql.gz" \
  --region "$AWS_REGION" \
  --only-show-errors

echo "Backup uploaded: s3://${BACKUPS_BUCKET}/mariadb/hartapoliticii-${TIMESTAMP}.sql.gz"
