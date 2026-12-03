#!/bin/bash
# Idempotently creates/updates least-privilege MariaDB users (hp_web read-only, hp_crawler RW)
# using credentials from AWS Secrets Manager. Safe to re-run after DB imports or password rotation.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

COMPOSE_FILE="/opt/hartapoliticii/docker/compose.prod.yml"

get_secret() {
  aws secretsmanager get-secret-value \
    --region "$AWS_REGION" \
    --secret-id "$1" \
    --query SecretString \
    --output text
}

DB_ROOT_PASS="$(get_secret "$DB_ROOT_SECRET_ARN")"
DB_WEB_PASS="$(get_secret "$DB_WEB_SECRET_ARN")"
DB_CRAWLER_PASS="$(get_secret "$DB_CRAWLER_SECRET_ARN")"

docker compose -f "$COMPOSE_FILE" exec -T \
  -e MYSQL_PWD="$DB_ROOT_PASS" \
  db mysql -u root <<SQL
CREATE DATABASE IF NOT EXISTS hartapoliticii CHARACTER SET utf8 COLLATE utf8_general_ci;

CREATE USER IF NOT EXISTS 'hp_web'@'%' IDENTIFIED BY '${DB_WEB_PASS}';
ALTER USER 'hp_web'@'%' IDENTIFIED BY '${DB_WEB_PASS}';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'hp_web'@'%';
GRANT SELECT ON hartapoliticii.* TO 'hp_web'@'%';

CREATE USER IF NOT EXISTS 'hp_crawler'@'%' IDENTIFIED BY '${DB_CRAWLER_PASS}';
ALTER USER 'hp_crawler'@'%' IDENTIFIED BY '${DB_CRAWLER_PASS}';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'hp_crawler'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, LOCK TABLES, CREATE TEMPORARY TABLES
  ON hartapoliticii.* TO 'hp_crawler'@'%';

FLUSH PRIVILEGES;
SQL

echo "MariaDB users hp_web (SELECT-only) and hp_crawler (RW) are configured."
