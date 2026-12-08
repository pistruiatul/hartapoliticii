#!/bin/bash
# Host helper to run after a crawler job finishes:
# 1. Syncs updated politician photo directories to the S3 media bucket.
# 2. Triggers a CloudFront /* cache invalidation (1 path out of 1,000 free/month).
set -euo pipefail

# shellcheck source=/dev/null
source /etc/hartapoliticii/host.env

for dir in people people_medium people_tiny; do
  if [ -d "/data/images/${dir}" ]; then
    aws s3 sync "/data/images/${dir}" "s3://${MEDIA_BUCKET}/images/${dir}" \
      --region "$AWS_REGION" \
      --only-show-errors
  fi
done

DIST_ID="$(aws ssm get-parameter \
  --region "$AWS_REGION" \
  --name /hartapoliticii/cloudfront-distribution-id \
  --query Parameter.Value \
  --output text)"

if [ -d /data/smarty-cache ]; then
  find /data/smarty-cache -mindepth 1 -type f -delete
fi

aws cloudfront create-invalidation \
  --distribution-id "$DIST_ID" \
  --paths "/*"

echo "Synced people photos to s3://${MEDIA_BUCKET}/images/ and invalidated CloudFront ${DIST_ID}."
