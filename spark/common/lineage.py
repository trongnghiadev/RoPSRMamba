"""Dòng dõi: commit mã nguồn của lần chạy (ghi vào `gold.data_versions`, `ops.pipeline_runs`)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def code_commit(root=ROOT):
    """Commit HEAD đọc thẳng từ .git (container không có lệnh git); None nếu không đọc được.
    ROP_CODE_COMMIT (bộ chạy build_data_version đặt một lần cho cả chuỗi) được ưu tiên."""
    if os.environ.get("ROP_CODE_COMMIT"):
        return os.environ["ROP_CODE_COMMIT"]
    try:
        head = open(os.path.join(root, ".git", "HEAD")).read().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            p = os.path.join(root, ".git", ref)
            if os.path.exists(p):
                return open(p).read().strip()
            for line in open(os.path.join(root, ".git", "packed-refs")):
                parts = line.split()
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
            return None
        return head
    except OSError:
        return None
