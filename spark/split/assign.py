"""Gán split cho nhóm ảnh (J6), thuần Python: không cần Spark, chạy trên bảng nhóm đã gom (vài nghìn dòng).

Mỗi nhóm (thành phần liên thông của ảnh cùng bệnh nhân, cùng cặp sinh đôi hoặc cùng `dup_group`) vào trọn một split.
- Nhóm có ảnh của nguồn test ngoài → `test_external` (ảnh nguồn khác trong nhóm đó bị loại ở bước gọi, không vào train).
- Nhóm còn lại chia train/val/test theo tầng (nguồn chính của nhóm × nhóm có ảnh dương tính hay không): trong mỗi tầng,
  nhóm xếp theo xxhash-like băm ổn định (sha256 của `seed:group_id`), lần lượt vào split đang thiếu nhiều nhất so với tỉ lệ
  đích tính theo số ảnh. Cùng đầu vào, cùng seed → cùng kết quả.
"""
import hashlib

SPLIT_VERSION = "sp-0.1"
FRACTIONS = {"train": 0.70, "val": 0.15, "test": 0.15}
NO_EXTERNAL = {"hvdropdb"}          # không có mã bệnh nhân: không dùng làm test ngoài (đề tài §6.11)


def order_key(seed, group_id):
    return hashlib.sha256(f"{seed}:{group_id}".encode()).hexdigest()


def assign(groups, external_source, seed, fractions=FRACTIONS):
    """groups: [{group_id, source (nguồn chính), n (số ảnh dùng được), pos (bool), has_external (bool)}]
    → {group_id: split}. Nhóm n = 0 không được gán."""
    if external_source in NO_EXTERNAL:
        raise SystemExit(f"{external_source} không có mã bệnh nhân, không dùng làm test ngoài")
    if abs(sum(fractions.values()) - 1) > 1e-9:
        raise SystemExit(f"tỉ lệ split phải cộng lại bằng 1: {fractions}")
    out, strata = {}, {}
    for g in groups:
        if g["n"] <= 0:
            continue
        if g["has_external"]:
            out[g["group_id"]] = "test_external"
        else:
            strata.setdefault((g["source"], bool(g["pos"])), []).append(g)
    names = list(fractions)
    for key in sorted(strata):
        gs = sorted(strata[key], key=lambda g: order_key(seed, g["group_id"]))
        total = sum(g["n"] for g in gs)
        got = dict.fromkeys(names, 0)
        for g in gs:
            best = max(names, key=lambda s: (fractions[s] * total - got[s], -names.index(s)))
            out[g["group_id"]] = best
            got[best] += g["n"]
    return out
