"""Các bước của `build_data_version` (đề tài §6.3, Điều phối): một danh sách dùng chung cho bộ chạy cục bộ
(spark/pipeline/build_data_version.py) và state machine trên AWS (infra/rop_infra/pipeline.py).

Mỗi bước: module có hàm main(), bảng đầu ra để đếm dòng (tên trong catalog; biến môi trường đổi được tên bảng thì
ghi kèm), có thử lại khi lỗi hay không. J7 không thử lại: data contract sai thì chạy lại vẫn sai.
"""
from collections import namedtuple

Step = namedtuple("Step", "module output output_env retry")

STEPS = {
    "raw_files": Step("spark.jobs.bronze_local", "bronze.raw_files", None, True),   # tệp gốc ở landing → bronze.raw_files
    "j1": Step("spark.jobs.j1_sync", "bronze.images", None, True),
    "j1_colab": Step("spark.jobs.j1_colab", "silver.embeddings", "EMBEDDINGS_TABLE", True),  # đầu ra Colab → silver
    "j2": Step("spark.jobs.j2_labels", "silver.labels", None, True),
    "repair": Step("spark.repair.run", "silver.images_repaired", None, True),
    "j3": Step("spark.jobs.j3_qc", "silver.image_qc", None, True),
    "j4": Step("spark.jobs.j4_dedup", "silver.image_dedup", None, True),
    "j5": Step("spark.jobs.j5_preprocess", "silver.image_preprocess", None, True),
    "j6": Step("spark.jobs.j6_split", "gold.manifest", None, True),
    "j7": Step("spark.jobs.j7_contracts", "dq.results", "DQ_TABLE", False),
    "j8": Step("spark.jobs.j8_shard_tag", "gold.data_versions", None, True),
}

# Các bước trong một nhóm không phụ thuộc nhau (đề tài: J3 ∥ J4). Cả bộ chạy cục bộ lẫn engine EC2 đều chỉ có một
# máy nên chạy lần lượt (hai JVM tranh RAM); chạy song song khi mỗi bước có máy riêng (Glue, E3).
STAGES = [["raw_files"], ["j1", "j1_colab"], ["j2"], ["repair"], ["j3", "j4"], ["j5"], ["j6"], ["j7"], ["j8"]]

# Mã thoát của spark/pipeline/step.py
OK, FAILED, STOPPED = 0, 2, 3   # STOPPED: job tự dừng có chủ đích (contract sai, chặn tạo tag) → không thử lại


def ordered(start=None, until=None):
    """Danh sách bước theo thứ tự, cắt từ `start` đến hết `until` (để chạy tiếp sau khi sửa lỗi)."""
    flat = [s for stage in STAGES for s in stage]
    for name in (start, until):
        if name is not None and name not in flat:
            raise SystemExit(f"bước không có: {name}; các bước: {', '.join(flat)}")
    i = flat.index(start) if start else 0
    j = flat.index(until) + 1 if until else len(flat)
    return flat[i:j]
