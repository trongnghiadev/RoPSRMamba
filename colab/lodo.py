"""Huấn luyện bỏ một nguồn (leave-one-dataset-out, đề tài §7.2): mô hình chưa từng thấy bộ dữ liệu được chấm.

Bỏ nguồn đó khỏi cả train lẫn val, chọn epoch trên val của các nguồn còn lại, rồi chấm ảnh train và val của nguồn bị bỏ. Không đọc test.
Notebook `train_lodo.ipynb` nhúng nguyên tệp này; sửa ở đây rồi chạy `python colab/make_lodo_nb.py`.
"""
import numpy as np

import oof
import train_cnn as tcnn

VERSION = 1                             # tăng khi đổi cách bỏ nguồn, để không trộn kết quả cũ với mới


def split(train, val, source):
    """(train còn lại, val còn lại, ảnh của nguồn bị bỏ). Dừng nếu có nhóm bệnh nhân nằm ở cả hai phía."""
    keep_train, keep_val = ([r for r in rows if r[1]["source"] != source] for rows in (train, val))
    held = [r for r in train + val if r[1]["source"] == source]
    if not held:
        raise ValueError(f"không có ảnh nguồn {source}")
    both = {m["split_group"] for _, m in keep_train + keep_val} & {m["split_group"] for _, m in held}
    if both:
        raise ValueError(f"{len(both)} nhóm bệnh nhân có ảnh ở cả {source} và nguồn khác")
    return keep_train, keep_val, held


def run(model, train, val, source, tag, cfg, norm, ckpt, workers=2, log=print):
    """Huấn luyện không có `source`. Trả (chỉ số, dòng dự đoán); cột `part` là held (nguồn bị bỏ) hoặc val (các nguồn còn lại, để khớp
    nhiệt độ và ngưỡng). `tag` là số của nguồn, cũng là số ghi trong checkpoint."""
    keep_train, keep_val, held = split(train, val, source)
    fold = np.array([0] * len(keep_train) + [tag] * len(held))
    st, info, out = oof.run_fold(model, keep_train + held, keep_val, fold, tag, cfg, norm, ckpt, workers, log)
    _, rows = tcnn.evaluate(model, st, keep_val, cfg, norm, workers)
    split_of = {m["image_id"]: m["split"] for _, m in held}
    preds = [{"part": "held", "split": split_of[r["image_id"]], **{k: r[k] for k in COLS}} for r in out]
    preds += [{"part": "val", "split": "val", **{k: r[k] for k in COLS}} for r in rows]
    y, z, g = ([r[k] for r in out] for k in ("rop_binary", "logit", "split_group"))
    info = {"held": source, "n_val": len(keep_val), "groups": len(set(g)), "pos_groups": len({a for a, b in zip(g, y) if b}),
            "auc_ci95": tcnn.auc_ci(y, z, g), "by_device": tcnn.by(held, z, "device"), **{k: v for k, v in info.items() if k != "fold"}}
    return info, preds


COLS = ("image_id", "split_group", "source", "device", "rop_binary", "logit")
