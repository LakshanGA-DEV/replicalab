#!/usr/bin/env bash
# Backs up a PostgreSQL installation, restores it into an empty database and folder, and compares both.
# SOURCE_URL and TARGET_URL are SQLAlchemy URLs. TARGET must be an empty database.
# SOURCE_STORAGE is the storage folder that belongs to SOURCE_URL.
set -euo pipefail
: "${SOURCE_URL:?}" "${TARGET_URL:?}" "${SOURCE_STORAGE:?}"
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cd "$root/backend"
use() { export REPLICALAB_DATABASE_URL="$1" REPLICALAB_STORAGE_DIR="$2" REPLICALAB_RUNTIME_DIR="$work/runtime"; }
start=$(date +%s)
use "$SOURCE_URL" "$SOURCE_STORAGE"
uv run replicalab backup "$work/backups"
folder=$(find "$work/backups" -mindepth 1 -maxdepth 1 | sort | tail -1)
middle=$(date +%s)
use "$TARGET_URL" "$work/storage"
uv run replicalab restore "$folder"      # compares the row counts with the backup manifest
uv run replicalab verify                 # recalculates every file checksum and every audit chain
echo "Restore drill passed: backup $((middle - start)) s, restore and check $(($(date +%s) - middle)) s"
