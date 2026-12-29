#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_ARCHIVE="${1:-${APP_DIR}/hk-property-pulse-qnap-migration.tar.gz}"
STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "${STAGE_DIR}"' EXIT

echo "[1/3] Checkpointing SQLite WAL and creating consistent online backup..."
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^hk-property-pulse-backend$'; then
  docker exec hk-property-pulse-backend python3 -c "
import sqlite3
conn = sqlite3.connect('/app/data/hk_property.db', timeout=30.0)
print('WAL checkpoint:', conn.execute('PRAGMA wal_checkpoint(TRUNCATE);').fetchall())
print('Integrity:', conn.execute('PRAGMA integrity_check;').fetchall())
conn.close()
"
fi

mkdir -p "${STAGE_DIR}/hk-property-pulse/data"
python3 - "${APP_DIR}/data/hk_property.db" "${STAGE_DIR}/hk-property-pulse/data/hk_property.db" <<'PY'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1], timeout=30.0)
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
print("Verified backup integrity:", dst.execute("PRAGMA integrity_check;").fetchall())
dst.close()
src.close()
PY

echo "[2/3] Copying application code & Docker/Caddy configs..."
tar -C "${APP_DIR}" \
  --exclude='backend/.venv' \
  --exclude='frontend/node_modules' \
  --exclude='frontend/.next' \
  --exclude='**/__pycache__' \
  --exclude='**/*.pyc' \
  --exclude='.git' \
  --exclude='*.tar.gz' \
  --exclude='data' \
  --exclude='reports' \
  -cf - . | tar -C "${STAGE_DIR}/hk-property-pulse" -xf -

echo "[3/3] Packing ${OUT_ARCHIVE}..."
tar -C "${STAGE_DIR}" -czf "${OUT_ARCHIVE}" hk-property-pulse
ls -lh "${OUT_ARCHIVE}"
echo "Done! Transfer ${OUT_ARCHIVE} to your QNAP NAS and follow MIGRATE_TO_QNAP.md."
