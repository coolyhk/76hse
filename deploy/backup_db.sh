#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB_PATH="${DB_PATH:-${APP_DIR}/data/hk_property.db}"
BACKUP_DIR="${BACKUP_DIR:-${APP_DIR}/data/backups}"
RETENTION_DAYS=14
STAMP="$(date +%Y-%m-%d_%H%M%S)"
TARGET_DB="${BACKUP_DIR}/hk_property_${STAMP}.db"

mkdir -p "${BACKUP_DIR}"

if [[ ! -f "${DB_PATH}" ]]; then
  echo "Database not found: ${DB_PATH}" >&2
  exit 1
fi

python3 - "${DB_PATH}" "${TARGET_DB}" <<'PY'
import sqlite3
import sys

src_path, dst_path = sys.argv[1], sys.argv[2]
src = sqlite3.connect(src_path, timeout=30.0)
dst = sqlite3.connect(dst_path)
with dst:
    src.backup(dst)
dst.close()
src.close()
print(f"Online SQLite backup created: {dst_path}")
PY

gzip -f "${TARGET_DB}"

# Retain only the 14 most recent compressed daily backups
ls -1t "${BACKUP_DIR}"/hk_property_*.db.gz 2>/dev/null | tail -n +$((RETENTION_DAYS + 1)) | xargs -r rm -f
echo "Backup complete (retention=${RETENTION_DAYS} snapshots): ${TARGET_DB}.gz"
