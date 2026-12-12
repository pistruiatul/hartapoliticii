#!/bin/bash
# Scheduled (every 12h) host runner for Harta Politicii scrapers (invoked by hartapoliticii-crawler.timer).
# 1. Serializes with nightly mysqldump via /run/hartapoliticii/db-job.lock.
# 2. Starts the internal ingest-api sidecar on demand and tears it down on exit (0 MB idle RAM).
# 3. Runs the standalone crawler container against http://ingest-api:8000.
# 4. Calls post-crawler.sh (Smarty flush + CloudFront /* invalidation) only when rows were inserted.
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

COMPOSE_FILE="/opt/hartapoliticii/docker/compose.prod.yml"
LOCK_FILE="/run/hartapoliticii/db-job.lock"
SUMMARY_FILE="$(mktemp /tmp/hp-crawler-summary.XXXXXX.json)"

mkdir -p /data/crawler-cache
chown 10002:10002 /data/crawler-cache
chmod 0755 /data/crawler-cache

# Ensure per-container secret env files exist (including ingest-api.env & crawler.env).
if [ ! -f /run/hartapoliticii/ingest-api.env ] || [ ! -f /run/hartapoliticii/crawler.env ]; then
  /opt/hartapoliticii/infra/scripts/fetch-secrets.sh
fi

ECR_REGISTRY="${ECR_REPO_URI%/*}"
export WEB_IMAGE="${ECR_REPO_URI}:latest"
export INGEST_API_IMAGE="${INGEST_API_ECR_REPO_URI:-${ECR_REGISTRY}/hartapoliticii-ingest-api}:latest"
export CRAWLER_IMAGE="${CRAWLER_ECR_REPO_URI:-${ECR_REGISTRY}/hartapoliticii-crawler}:latest"

# Authenticate to ECR and pull latest immutable images.
aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$ECR_REGISTRY" >/dev/null

docker pull -q "$INGEST_API_IMAGE"
docker pull -q "$CRAWLER_IMAGE"

cleanup() {
  docker compose -f "$COMPOSE_FILE" --profile crawler stop ingest-api >/dev/null 2>&1 || true
  docker compose -f "$COMPOSE_FILE" --profile crawler rm -f ingest-api >/dev/null 2>&1 || true
  rm -f "$SUMMARY_FILE"
}
trap cleanup EXIT

CRAWLER_ARGS=("$@")
if [ "${#CRAWLER_ARGS[@]}" -eq 0 ]; then
  CRAWLER_ARGS=(run --all --json-summary)
fi

exec 9>"$LOCK_FILE"
flock -w 1800 9

docker compose -f "$COMPOSE_FILE" --profile crawler up -d --wait ingest-api
docker compose -f "$COMPOSE_FILE" --profile crawler run --rm crawler "${CRAWLER_ARGS[@]}" >"$SUMMARY_FILE"

cat "$SUMMARY_FILE"

INSERTED="$(tail -n 1 "$SUMMARY_FILE" | jq -r '.total_inserted // 0' 2>/dev/null || echo 0)"
DRY_RUN="$(tail -n 1 "$SUMMARY_FILE" | jq -r '.dry_run // false' 2>/dev/null || echo false)"

if [ "$DRY_RUN" != "true" ] && [ "$INSERTED" -gt 0 ]; then
  echo "Inserted ${INSERTED} rows; running post-crawler cache flush and CloudFront invalidation..."
  /opt/hartapoliticii/infra/scripts/post-crawler.sh
else
  echo "No new rows inserted (inserted=${INSERTED}, dry_run=${DRY_RUN}); skipping CloudFront invalidation."
fi
