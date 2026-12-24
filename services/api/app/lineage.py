"""Truy vết một dự đoán: dự đoán → mô hình → `data_version` → ảnh gốc (đề tài §6.6, O4).

Chỉ đọc MongoDB; `data_versions` và `models.train_code_sha256` do spark/jobs/lineage_write_back.py đưa từ Iceberg về. Mắt xích
thiếu hoặc không khớp được nêu trong `problems`, không đoán thay. Không trả đường dẫn tệp gốc: tên tệp của vài bộ chứa mã bệnh
nhân, tuổi thai và cân nặng; `image.sha256` đủ để tìm lại tệp trong `landing/`."""


def pick(doc, *keys):
    return {k: (doc or {}).get(k) for k in keys}


def trace(db, img, pred):
    model = db.models.find_one({"_id": pred["model_version"]})
    dv = db.data_versions.find_one({"_id": pred.get("data_version")})
    problems = []
    if pred.get("simulated", True):
        problems.append("simulated_prediction")
    if model is None:
        problems.append("model_not_found")
    else:
        for field, name in (("onnx_sha256", "model_file_mismatch"), ("data_version", "data_version_mismatch"),
                            ("preprocess_version", "preprocess_version_mismatch")):
            if pred.get(field) is None or pred[field] != model.get(field):
                problems.append(name)
        if not model.get("train_code_sha256"):
            problems.append("training_code_unknown")
    if not pred.get("silver_sha256"):
        problems.append("input_checksum_unknown")
    if dv is None:
        problems.append("data_version_not_found")
    else:
        if model is not None and model.get("preprocess_version") != dv.get("preprocess_version"):
            problems.append("training_preprocess_mismatch")
        problems += [name for field, name in (("checksum", "data_checksum_unknown"), ("code_commit", "data_code_unknown")) if not dv.get(field)]
    # chỉ kết luận khi ảnh có split và cùng cách chia; ảnh bị loại khỏi split vẫn có thể trùng với một ảnh huấn luyện
    known = dv is not None and img.get("split") is not None and img.get("split_version") == dv["split_version"]
    data = None
    if dv is not None:
        data = {"id": dv["_id"], **pick(dv, "checksum", "contract_run_id", "split_version", "preprocess_version", "external_source",
                                        "counts", "code_commit", "created_at"),
                "manifest_snapshot": str(dv["manifest_snapshot"])}               # số 64 bit: JavaScript làm tròn nếu trả dạng số
    return {
        "complete": not problems, "problems": problems,
        "prediction": {"id": pred["_id"], **pick(pred, "job_id", "pred", "probs", "threshold", "calibrated", "onnx_sha256", "data_version",
                                                  "preprocess_version", "silver_sha256", "created_at", "updated_at")},
        "model": model and {"id": model["_id"], **pick(model, "status", "onnx_sha256", "data_version", "preprocess_version",
                                                        "train_code_sha256", "metrics", "created_at")},
        "data_version": data,
        "image": {"sha256": img["_id"], **pick(img, "source", "ingested_at", "split", "split_version"),
                  "current_label_mapping_version": ((img.get("labels") or {}).get("unified") or {}).get("mapping_version"),
                  "in_training_set": img.get("split") == "train" if known else None},
    }
