"""In token giả lập cho một người dùng mô phỏng (prototype không có đăng nhập):
    docker compose -f docker/compose.yaml exec api python -m services.api.mint_token usr_bs_rop_vl"""
import os
import sys

from pymongo import MongoClient

from services.api.app import auth

uid = sys.argv[1]
db = MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true"))[os.environ.get("MONGO_DB", "rop_ops")]
u = db.users.find_one({"_id": uid}, {"perm_version": 1})
if not u:
    sys.exit(f"không có người dùng {uid}")
print(auth.mint(uid, u["perm_version"]))
