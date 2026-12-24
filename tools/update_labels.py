"""Cập nhật `images.labels.unified` trên MongoDB theo seed vừa dựng lại, khi đổi `mapping_version`.

Nạp lại cả seed (`load_seed --drop`) sẽ xóa `split`, `dup_group`, mô hình đã ghi vào MongoDB; nạp upsert thì ghi đè cả
document. Script này chỉ đổi `labels.unified` và `updated_at` (để J1 nhận ra). Lọc theo nhãn cũ đọc được: document đổi
trong lúc chạy thì bỏ qua và báo số lượng. Chạy lại lần hai không ghi gì. Không chạy J1 xen giữa: J1 có thể dời watermark
qua `updated_at` của lô chưa ghi xong và bỏ sót ảnh đó.
Thứ tự: sửa label_map.yaml và build_seed.py → build_seed.py → update_labels.py → build_data_version (từ J1).
    python tools/update_labels.py [--dry-run]
"""
import collections
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = os.path.join(ROOT, "seed", "rop_ops", "images.ndjson")


def read_seed(path=SEED):
    with open(path, encoding="utf-8") as f:
        return {d["_id"]: d["labels"]["unified"] for d in map(json.loads, f)}


def plan(new, old):
    """new, old: {_id: labels.unified} → [(_id, cũ, mới)] cho ảnh đổi nhãn; ảnh trong seed mà MongoDB không có là lỗi.
    Ảnh chỉ có trên MongoDB (nạp sau, không từ seed) thì giữ nguyên."""
    missing = set(new) - set(old)
    if missing:
        raise SystemExit(f"{len(missing)} ảnh của seed không có trên MongoDB: nạp seed trước")
    return sorted(((i, old[i], new[i]) for i in new if new[i] != old[i]), key=lambda x: x[0])


def changed_fields(changes):
    """Đếm (trường, cũ, mới) để người chạy xem trước nhãn nào sẽ đổi."""
    c = collections.Counter()
    for _, o, n in changes:
        c.update((k, (o or {}).get(k), n[k]) for k in n if (o or {}).get(k) != n[k])
    return c


def apply(images, changes, clock, batch=500):
    from pymongo import UpdateOne
    done = 0
    for k in range(0, len(changes), batch):
        now = clock()                       # giờ của từng lô, để J1 chạy sau không bỏ sót lô ghi muộn
        ops = [UpdateOne({"_id": i, "labels.unified": o}, {"$set": {"labels.unified": n, "updated_at": now}})
               for i, o, n in changes[k:k + batch]]
        done += images.bulk_write(ops, ordered=False).modified_count
    return done


def main():
    from pymongo import MongoClient
    with MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")) as cl:
        images = cl[os.environ.get("MONGO_DB", "rop_ops")].images
        old = {d["_id"]: (d.get("labels") or {}).get("unified") for d in images.find({}, {"labels.unified": 1})}
        changes = plan(read_seed(), old)
        for (field, o, n), count in sorted(changed_fields(changes).items(), key=str):
            print(f"  {field}: {o!r} -> {n!r}: {count} ảnh")
        if "--dry-run" in sys.argv:
            print(f"chạy thử: {len(changes)} ảnh sẽ đổi")
            return
        done = apply(images, changes, lambda: datetime.now(timezone.utc)) if changes else 0
    print(f"labels.unified: đã ghi {done} ảnh, bỏ qua vì đổi trong lúc chạy {len(changes) - done}")


if __name__ == "__main__":
    main()
