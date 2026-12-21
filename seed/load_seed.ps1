# Nạp dump mẫu vào MongoDB (local hoặc Atlas M0).
# Cần: mongosh và MongoDB Database Tools (mongoimport) trong PATH.
# Ví dụ:
#   .\seed\load_seed.ps1                                    # mongodb://localhost:27017
#   .\seed\load_seed.ps1 -Uri $env:MONGO_URI -Drop           # Atlas: đặt URI trong biến môi trường, không ghi vào tệp
param(
  [string]$Uri = "mongodb://localhost:27017",
  [switch]$Drop
)
$ErrorActionPreference = "Stop"
$seed = Split-Path -Parent $MyInvocation.MyCommand.Path
$dir = Join-Path $seed "rop_ops"
$dropJs = if ($Drop) { "true" } else { "false" }
$seedJs = $seed -replace '\\', '/'

mongosh $Uri --quiet --eval "var SEED_DIR='$seedJs', DROP=$dropJs" --file (Join-Path $seed "mongo-init.js")
if ($LASTEXITCODE -ne 0) { throw "mongo-init.js failed" }

# Thứ tự: danh mục trước, dữ liệu phụ thuộc sau
$order = "datasets","permissions","roles","organizations","users","support_grants","audit_logs","cases","images","models","jobs","predictions","sync_state","privacy_ledger","image_vectors"
foreach ($c in $order) {
  $f = Join-Path $dir "$c.ndjson"
  mongoimport --uri $Uri --db rop_ops --collection $c --file $f --mode upsert --upsertFields _id
  if ($LASTEXITCODE -ne 0) { throw "mongoimport $c failed" }
}
mongosh $Uri --quiet --eval "const d=db.getSiblingDB('rop_ops'); d.getCollectionNames().sort().forEach(c=>print(c.padEnd(14), d.getCollection(c).countDocuments()))"
