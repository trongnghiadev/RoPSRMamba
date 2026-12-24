"""Cập nhật nhãn, lý do loại và cờ QC của `images` trên MongoDB theo seed vừa dựng lại, khi đổi ánh xạ nhãn hay lý do loại.

Nạp lại cả seed (`load_seed --drop`) sẽ xóa `split`, `dup_group`, mô hình đã ghi vào MongoDB; nạp upsert thì ghi đè cả
document. Script này chỉ đổi các trường trong FIELDS và `updated_at` (để J1 nhận ra). Lọc theo giá trị cũ đọc được: document đổi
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
DATASETS = os.path.join(ROOT, "seed", "rop_ops", "datasets.ndjson")
FIELDS = ("labels.raw", "labels.unified", "exclude_reason", "qc.flags")


def pick(doc):
    """{đường dẫn: giá trị} của các trường được phép đổi, kèm `status` để so (không ghi)."""
    out = {}
    for path in (*FIELDS, "status"):
        v = doc
        for k in path.split("."):
            v = (v or {}).get(k)
        out[path] = v
    return out


def read_seed(path=SEED):
    with open(path, encoding="utf-8") as f:
        return {d["_id"]: pick(d) for d in map(json.loads, f)}


def plan(new, old):
    """new, old: {_id: pick(document)} → [(_id, cũ, mới)] cho ảnh có thay đổi; ảnh trong seed mà MongoDB không có là lỗi.
    Ảnh chỉ có trên MongoDB (nạp sau, không từ seed) thì giữ nguyên."""
    missing = set(new) - set(old)
    if missing:
        raise SystemExit(f"{len(missing)} ảnh của seed không có trên MongoDB: nạp seed trước")
    moved = [i for i in new if new[i]["status"] != old[i]["status"]]
    if moved:
        raise SystemExit(f"{len(moved)} ảnh có `status` khác seed: loại hay nhận lại ảnh phải làm riêng, script này không đổi `status`")
    return sorted(((i, old[i], new[i]) for i in new if new[i] != old[i]), key=lambda x: x[0])


def changed_fields(changes):
    """Đếm (trường, cũ, mới) để người chạy xem trước điều gì sẽ đổi. Trường là object thì đếm từng khóa con."""
    c = collections.Counter()
    for _, old, new in changes:
        for path in FIELDS:
            o, n = old[path], new[path]
            if isinstance(n, dict):
                c.update((f"{path}.{k}", repr((o or {}).get(k)), repr(n.get(k))) for k in {*n, *(o or {})} if (o or {}).get(k) != n.get(k))
            elif o != n:
                c[path, repr(o), repr(n)] += 1
    return c


def apply(images, changes, clock, batch=500):
    from pymongo import UpdateOne
    done = 0
    for k in range(0, len(changes), batch):
        now = clock()                       # giờ của từng lô, để J1 chạy sau không bỏ sót lô ghi muộn
        ops = [UpdateOne({"_id": i, **o}, {"$set": {**{f: n[f] for f in FIELDS if n[f] != o[f]}, "updated_at": now}})
               for i, o, n in changes[k:k + batch]]
        done += images.bulk_write(ops, ordered=False).modified_count
    return done


def sync_datasets(datasets, now, dry_run, path=DATASETS):
    """Mô tả bảng mã nhãn (`label_scheme`) ở danh mục nguồn; các trường khác giữ nguyên."""
    with open(path, encoding="utf-8") as f:
        docs = [json.loads(line) for line in f]
    for d in docs:
        q = {"_id": d["_id"], "label_scheme": {"$ne": d["label_scheme"]}}
        if datasets.count_documents(q):
            print(f"  datasets {d['_id']}: label_scheme -> {d['label_scheme']}")
            if not dry_run:
                datasets.update_one(q, {"$set": {"label_scheme": d["label_scheme"], "updated_at": now}})


def main():
    from pymongo import MongoClient
    with MongoClient(os.environ.get("MONGO_URI", "mongodb://localhost:27017/?directConnection=true")) as cl:
        images = cl[os.environ.get("MONGO_DB", "rop_ops")].images
        old = {d["_id"]: pick(d) for d in images.find({}, dict.fromkeys((*FIELDS, "status"), 1))}
        changes = plan(read_seed(), old)
        for (field, o, n), count in sorted(changed_fields(changes).items(), key=str):
            print(f"  {field}: {o} -> {n}: {count} ảnh")
        sync_datasets(cl[os.environ.get("MONGO_DB", "rop_ops")].datasets, datetime.now(timezone.utc), "--dry-run" in sys.argv)
        if "--dry-run" in sys.argv:
            print(f"chạy thử: {len(changes)} ảnh sẽ đổi")
            return
        done = apply(images, changes, lambda: datetime.now(timezone.utc)) if changes else 0
    print(f"đã ghi {done} ảnh, bỏ qua vì đổi trong lúc chạy {len(changes) - done}")


if __name__ == "__main__":
    main()
