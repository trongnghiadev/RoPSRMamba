"""Đường dẫn tệp trên máy ứng với key ở landing/source=<nguồn>/ (prototype: data/raw/<nguồn>/extracted)."""
import os


def local_path(raw, source, source_path):
    """Bản giải nén Ostrava lồng thư mục images_stack_without_captions hai lần."""
    base = os.path.join(raw, source, "extracted")
    if source == "ostrava" and source_path.startswith("images_stack_without_captions/"):
        source_path = "images_stack_without_captions/" + source_path
    return os.path.join(base, source_path)
