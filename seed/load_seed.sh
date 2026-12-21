#!/usr/bin/env bash
# Nạp dump mẫu vào MongoDB (bản bash của load_seed.ps1, dùng trong container).
#   bash seed/load_seed.sh [URI] [--drop]
set -euo pipefail
URI="${1:-mongodb://localhost:27017/?directConnection=true}"
DROP=false
[[ "${2:-}" == "--drop" ]] && DROP=true
SEED="$(cd "$(dirname "$0")" && pwd)"

mongosh "$URI" --quiet --eval "var SEED_DIR='$SEED', DROP=$DROP" --file "$SEED/mongo-init.js"

# Danh mục trước, dữ liệu phụ thuộc sau
for c in datasets permissions roles organizations users support_grants audit_logs cases images models jobs predictions sync_state privacy_ledger image_vectors; do
  mongoimport --uri "$URI" --db rop_ops --collection "$c" --file "$SEED/rop_ops/$c.ndjson" \
    --mode upsert --upsertFields _id --quiet
done
mongosh "$URI" --quiet --eval "const d=db.getSiblingDB('rop_ops'); d.getCollectionNames().sort().forEach(c=>print(c.padEnd(15), d.getCollection(c).countDocuments()))"
