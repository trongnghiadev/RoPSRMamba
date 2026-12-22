"""Gán split cho nhóm ảnh (J6), thuần Python: không cần Spark, chạy trên bảng nhóm đã gom (vài nghìn dòng).

Mỗi nhóm (thành phần liên thông của ảnh cùng bệnh nhân, cùng cặp sinh đôi hoặc cùng `dup_group`) vào trọn một split.
- Nhóm có ảnh của nguồn test ngoài → `test_external` (ảnh nguồn khác trong nhóm đó bị loại ở bước gọi, không vào train).
- Nhóm còn lại chia train/val/test trong từng nguồn (tầng = nguồn chính của nhóm). Nhóm xếp từ lớn đến nhỏ (số ảnh), hòa
  thì theo băm ổn định sha256 của `seed:group_id`; mỗi nhóm vào split làm tổng bình phương độ lệch so với tỉ lệ đích nhỏ
  nhất, tính trên cả số ảnh lẫn số ảnh dương tính. Nhờ vậy tỉ lệ dương tính các split gần nhau dù có nhóm rất lớn
  (Ostrava có bệnh nhân 576 ảnh). Đổi lại, seed chỉ phá thế hòa: seed khác cho phân chia gần như giống nhau.
Cùng đầu vào, cùng seed → cùng kết quả, không phụ thuộc thứ tự đầu vào.
"""
import hashlib

SPLIT_VERSION = "sp-0.1"
FRACTIONS = {"train": 0.70, "val": 0.15, "test": 0.15}
NO_EXTERNAL = {"hvdropdb"}          # không có mã bệnh nhân: không dùng làm test ngoài (đề tài §6.11)


def order_key(seed, group_id):
    return hashlib.sha256(f"{seed}:{group_id}".encode()).hexdigest()


def _cost(got_n, got_p, tot_n, tot_p, fractions):
    c = sum((got_n[s] / tot_n - f) ** 2 for s, f in fractions.items())
    if tot_p:
        c += sum((got_p[s] / tot_p - f) ** 2 for s, f in fractions.items())
    return c


def assign(groups, external_source, seed, fractions=FRACTIONS):
    """groups: [{group_id, source (nguồn chính), n (số ảnh dùng được), p (số ảnh dương tính), has_external (bool)}]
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
            strata.setdefault(g["source"], []).append(g)
    names = list(fractions)
    for key in sorted(strata):
        gs = sorted(strata[key], key=lambda g: (-g["n"], order_key(seed, g["group_id"])))
        tot_n, tot_p = sum(g["n"] for g in gs), sum(g["p"] for g in gs)
        got_n, got_p = dict.fromkeys(names, 0), dict.fromkeys(names, 0)

        def cost_if(s, g):
            n, p = dict(got_n), dict(got_p)
            n[s] += g["n"]
            p[s] += g["p"]
            return _cost(n, p, tot_n, tot_p, fractions)

        for g in gs:
            best = min(names, key=lambda s: (cost_if(s, g), names.index(s)))
            out[g["group_id"]] = best
            got_n[best] += g["n"]
            got_p[best] += g["p"]
    return out
