#!/bin/bash
# Hourly cleanup for Smarty 2 disk cache files stored on the persistent EBS /data volume.
# Smarty 2 never evicts expired keys on its own; max configured cache_lifetime in the app is
# 86400s (24h), so anything older than 25h (1500m) or any 0-byte file older than 5m is safe to remove.
set -euo pipefail

CACHE_DIR="/data/smarty-cache"

if [ ! -d "$CACHE_DIR" ]; then
  exit 0
fi

find "$CACHE_DIR" -mindepth 1 -type f \( -mmin +1500 -o \( -size 0 -mmin +5 \) \) -delete
